"""Ephemeral workspaces: deleted when the session is over, never while it waits."""

import os
import shutil
import subprocess
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from aeops.api.main import reconcile_sessions, sweep_workspaces
from aeops.app import build_registry
from aeops.cli import drive
from aeops.core.engine import build_engine
from aeops.plugins.github import tools
from aeops.plugins.registry import PluginRegistry
from aeops.plugins.workspace import cleanup_session
from tests.helpers import FakePlugin

DEMO = Path(__file__).resolve().parents[1] / "fixtures" / "demo_repo"


def start(api, h, repo, msg="there is a bug in my code"):
    r = api.c.post("/api/sessions", json={"message": msg, "target": {"repo": str(repo)}}, headers=h)
    return r.json()["thread_id"]


def decide(api, h, tid, decision="approve"):
    card = api.c.get(f"/api/sessions/{tid}", headers=h).json()["pending_interrupt"]
    body = {"action_id": card["action_id"], "kind": "execute", "decision": decision}
    return api.c.post(f"/api/sessions/{tid}/decisions", json=body, headers=h)


def test_workspace_is_kept_while_waiting_and_deleted_when_done_and_patch_applies(
    make_api, demo_repo
):
    api = make_api(build_registry({"github"}))
    h = api.login("alice", "pw")
    tid = start(api, h, demo_repo, "fix the bug in my code")
    ws = api.tmp / "artifacts" / tid / "workspace"
    assert ws.is_dir()  # waiting for approval: the paused run needs it
    assert sweep_workspaces(api.st) == 0 and reconcile_sessions(api.st) == 0 and ws.is_dir()
    decide(api, h, tid)
    assert not ws.exists()
    patch = api.tmp / "artifacts" / tid / "fix.patch"
    ok = subprocess.run(
        ["git", "apply", "--check", str(patch)], cwd=demo_repo, capture_output=True, text=True
    )
    assert ok.returncode == 0, ok.stderr  # the patch is a usable deliverable on the original repo


def test_rejected_session_is_cleaned_too(make_api, demo_repo):
    api = make_api(build_registry({"github"}))
    h = api.login("alice", "pw")
    tid = start(api, h, demo_repo, "fix the bug in my code")
    decide(api, h, tid, "reject")
    assert not (api.tmp / "artifacts" / tid / "workspace").exists()


def test_failed_session_is_cleaned_too(make_api):
    class Boom(FakePlugin):
        def diagnose(self, ctx, state):
            (ctx.artifact_dir() / "workspace").mkdir()
            raise RuntimeError("tool crashed")

    reg = PluginRegistry()
    reg.register(Boom())
    api2 = make_api(reg)
    h2 = api2.login("alice", "pw")
    tid2 = api2.c.post("/api/sessions", json={"message": "my widget is broken"}, headers=h2).json()[
        "thread_id"
    ]
    assert api2.st.sessions.get(tid2).status == "failed"
    assert not (api2.tmp / "artifacts" / tid2 / "workspace").exists()


def test_startup_sweep_removes_leftovers_of_finished_sessions_only(make_api):
    api = make_api(PluginRegistry())
    uid = api.st.users.by_username("alice").id
    for tid, status in (("t-done", "done"), ("t-wait", "waiting_approval"), ("t-exp", "expired")):
        api.st.sessions.create(tid, uid)
        api.st.sessions.set_status(tid, status)
        (api.tmp / "artifacts" / tid / "workspace-ci").mkdir(parents=True)
        (api.tmp / "artifacts" / tid / "fix.patch").write_text("keep me")
    assert sweep_workspaces(api.st) == 2
    assert not (api.tmp / "artifacts" / "t-done" / "workspace-ci").exists()
    assert not (api.tmp / "artifacts" / "t-exp" / "workspace-ci").exists()
    assert (api.tmp / "artifacts" / "t-wait" / "workspace-ci").exists()  # never while waiting
    assert (api.tmp / "artifacts" / "t-done" / "fix.patch").read_text() == "keep me"


def test_cleanup_refuses_paths_outside_the_artifacts_directory(tmp_path):
    art = tmp_path / "art"
    (art / "t1" / "workspace").mkdir(parents=True)
    outside = tmp_path / "victim"
    (outside / "workspace").mkdir(parents=True)
    assert cleanup_session(art, "../victim") == 0 and (outside / "workspace").exists()
    link = art / "t2"
    link.mkdir()
    os.symlink(outside / "workspace", link / "workspace")  # a symlinked workspace dir
    assert cleanup_session(art, "t2") == 0 and (outside / "workspace").exists()
    assert cleanup_session(art, "t1") == 1 and cleanup_session(art, "t1") == 0  # idempotent


def test_workspace_copy_leaves_out_symlinks_secrets_and_junk(tmp_path):
    secret = tmp_path / "outside_secret.txt"
    secret.write_text("TOP-SECRET-CANARY")
    repo = tmp_path / "repo"
    shutil.copytree(DEMO, repo, ignore=shutil.ignore_patterns("__pycache__"))
    os.symlink(secret, repo / "innocent_link.txt")
    os.symlink(tmp_path, repo / "dir_link")
    os.symlink(repo / "nowhere", repo / "dangling")
    (repo / ".env").write_text("JWT_SECRET=canary-env")
    (repo / ".env.production").write_text("X=canary")
    (repo / "server.pem").write_text("-----BEGIN PRIVATE KEY-----")
    (repo / "id_rsa").write_text("canary-key")
    (repo / "credentials.py").write_text("USER = 1\n")  # source code, not a secret file
    (repo / "credentials.json").write_text("{}")
    (repo / "node_modules").mkdir()
    (repo / "node_modules" / "big.js").write_text("x")
    ws = tools.make_workspace(repo, tmp_path / "ws")
    names = {p.name for p in ws.rglob("*")}
    assert {"stats.py", "test_stats.py", "conftest.py", "credentials.py"} <= names
    assert "credentials.json" not in names
    assert not names & {
        "innocent_link.txt",
        "dir_link",
        "dangling",
        ".env",
        ".env.production",
        "server.pem",
        "id_rsa",
        "node_modules",
        "big.js",
    }
    assert "TOP-SECRET-CANARY" not in "".join(
        p.read_text() for p in ws.rglob("*") if p.is_file() and not p.is_symlink()
    )


def test_cli_run_cleans_up_when_finished(tmp_path, demo_repo):
    from aeops.llm.client import LLMClient
    from aeops.plugins.context import Runtime

    rt = Runtime(
        registry=build_registry({"github"}), artifacts_dir=tmp_path / "art", llm=LLMClient()
    )
    graph = build_engine(rt, InMemorySaver())
    answers = iter(["fix it", "y"])
    drive(
        graph,
        "c9",
        {
            "thread_id": "c9",
            "user_id": 1,
            "user_input": "there is a bug in my code",
            "target": {"repo": str(demo_repo)},
            "plugin_context": {},
            "replies": [],
        },
        ask=lambda _: next(answers),
        say=lambda _: None,
        cleanup=lambda t: cleanup_session(rt.artifacts_dir, t),
    )
    assert (
        not (tmp_path / "art" / "c9" / "workspace").exists()
        and (tmp_path / "art" / "c9" / "fix.patch").exists()
    )
