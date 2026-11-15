"""deliver=branch: fix lands as a commit on a new branch, checkout untouched, revert deletes it."""

import shutil
import subprocess
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from aeops.app import build_registry
from aeops.core.engine import build_engine
from aeops.llm.client import LLMClient
from aeops.plugins.context import Runtime
from aeops.plugins.ledger import InMemoryAudit

DEMO = Path(__file__).resolve().parents[1] / "fixtures" / "demo_repo"
YES = {"decision": "approve", "decided_by": 1}


def git(repo, *a):
    return subprocess.run(
        ["git", "-C", str(repo), *a], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def env(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(DEMO, repo, ignore=shutil.ignore_patterns("__pycache__"))
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init")
    rt = Runtime(
        registry=build_registry({"github"}),
        audit=InMemoryAudit(),
        artifacts_dir=tmp_path / "art",
        llm=LLMClient(),
    )
    graph = build_engine(rt, InMemorySaver())
    cfg = {"configurable": {"thread_id": "abcdef123456"}}

    def start(**target):
        return graph.invoke(
            {
                "thread_id": "abcdef123456",
                "user_id": 1,
                "user_input": "fix the bug in my code",
                "target": {"repo": str(repo), **target},
                "plugin_context": {},
                "replies": [],
            },
            cfg,
        )

    return repo, rt, graph, cfg, start


def test_fix_is_committed_to_a_new_branch_and_checkout_is_untouched(env):
    repo, _, graph, cfg, start = env
    head = git(repo, "rev-parse", "HEAD")
    r = start(deliver="branch")
    card = r["__interrupt__"][0].value
    assert "commit it to new branch aeops/abcdef12" in card["description"]
    assert git(repo, "branch", "--list", "aeops/*").strip() == ""  # nothing before approval
    graph.invoke(Command(resume=YES), cfg)
    assert "aeops/abcdef12" in git(repo, "branch", "--list", "aeops/*")
    assert "/ len(items)" in git(repo, "show", "aeops/abcdef12:stats.py")
    assert "(len(items) + 1)" in (repo / "stats.py").read_text()  # working tree unchanged
    assert git(repo, "rev-parse", "HEAD") == head and git(repo, "status", "--porcelain") == ""
    assert len(git(repo, "worktree", "list").strip().splitlines()) == 1  # temp worktree removed


def test_failed_verify_then_approved_revert_deletes_the_branch(env, monkeypatch):
    from aeops.plugins.base import VerifyResult
    from aeops.plugins.github.adapter import GitHubAdapter

    repo, _, graph, cfg, start = env
    monkeypatch.setattr(GitHubAdapter, "verify", lambda self, ctx, p: VerifyResult(passed=False))
    start(deliver="branch")
    r = graph.invoke(Command(resume=YES), cfg)
    assert r["__interrupt__"][0].value["kind"] == "revert"
    assert "aeops/abcdef12" in git(repo, "branch", "--list", "aeops/*")
    graph.invoke(Command(resume=YES), cfg)
    assert git(repo, "branch", "--list", "aeops/*").strip() == ""


def test_non_git_repo_or_unknown_mode_is_refused(env, tmp_path):
    repo, _, graph, cfg, start = env
    r = start(deliver="ftp")
    assert "__interrupt__" not in r and any("unknown deliver mode" in x for x in r["replies"])
    plain = tmp_path / "plain"
    shutil.copytree(DEMO, plain, ignore=shutil.ignore_patterns("__pycache__"))
    cfg2 = {"configurable": {"thread_id": "zzzzzzzz1"}}
    r = graph.invoke(
        {
            "thread_id": "zzzzzzzz1",
            "user_id": 1,
            "user_input": "fix the bug in my code",
            "target": {"repo": str(plain), "deliver": "branch"},
            "plugin_context": {},
            "replies": [],
        },
        cfg2,
    )
    assert any("needs a git repository" in x for x in r["replies"])


def test_repository_hooks_are_never_run(env):
    repo, _, graph, cfg, start = env
    marker = repo.parent / "hook_ran"
    hook = repo / ".git" / "hooks" / "post-commit"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
    hook.chmod(0o755)
    start(deliver="branch")
    graph.invoke(Command(resume=YES), cfg)
    assert not marker.exists()


def test_branch_delivery_refuses_uncommitted_changes(env):
    repo, _, graph, cfg, start = env
    (repo / "stats.py").write_text((repo / "stats.py").read_text() + "\n# uncommitted\n")
    r = start(deliver="branch")
    assert "__interrupt__" not in r and any("uncommitted changes" in x for x in r["replies"])
    assert git(repo, "branch", "--list", "aeops/*").strip() == ""
