# ruff: noqa: E501
"""deliver=pr: pure REST (no git push), tests run before publishing, draft PR, safe revert."""

import base64
import json
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from aeops.core.engine import build_engine
from aeops.llm.client import LLMClient
from aeops.plugins.context import ListSink, Runtime
from aeops.plugins.github.adapter import GitHubAdapter
from aeops.plugins.ledger import InMemoryAudit
from aeops.plugins.registry import PluginRegistry
from aeops.secrets.env import EnvSecretProvider

DEMO = Path(__file__).resolve().parents[1] / "fixtures" / "demo_repo"
YES = {"decision": "approve", "decided_by": 1}
TOKEN = "ghp_PRCANARYTOKEN987654321"


class FakeGitHub:
    """A stateful stand-in for the endpoints the client uses (written from the REST docs)."""

    def __init__(self, head_sha, has_head=True, branch_exists=False, merged=False):
        self.head_sha, self.has_head, self.merged = head_sha, has_head, merged
        self.refs = {"main": head_sha}
        if branch_exists:
            self.refs["aeops/abcdef12"] = head_sha
        self.files, self.prs, self.log = {}, [], []

    @property
    def mutations(self):
        return [c for c in self.log if c[0] in ("POST", "PUT", "PATCH", "DELETE")]

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.log.append((req.method, req.url.path, req.url.host, req.headers.get("authorization")))
        p, m = req.url.path, req.method
        body = json.loads(req.content) if req.content else {}
        if p == "/repos/o/r" and m == "GET":
            return httpx.Response(200, json={"default_branch": "main"})
        if p.startswith("/repos/o/r/commits/") and m == "GET":
            return httpx.Response(200 if self.has_head else 404, json={})
        if p.startswith("/repos/o/r/git/ref/heads/") and m == "GET":
            b = p.split("/git/ref/heads/")[1]
            return (
                httpx.Response(200, json={"object": {"sha": self.refs[b]}})
                if b in self.refs
                else httpx.Response(404, json={})
            )
        if p == "/repos/o/r/git/refs" and m == "POST":
            self.refs[body["ref"].removeprefix("refs/heads/")] = body["sha"]
            return httpx.Response(201, json={})
        if p.startswith("/repos/o/r/git/refs/heads/") and m == "DELETE":
            self.refs.pop(p.split("/git/refs/heads/")[1], None)
            return httpx.Response(204)
        if p.startswith("/repos/o/r/contents/") and m == "GET":
            return httpx.Response(200, json={"sha": "blobsha1"})
        if p.startswith("/repos/o/r/contents/") and m == "PUT":
            assert body["sha"] == "blobsha1" and body["branch"] in self.refs
            self.files[(body["branch"], p.split("/contents/")[1])] = base64.b64decode(
                body["content"]
            ).decode()
            return httpx.Response(200, json={"commit": {"sha": "c0ffee"}})
        if p == "/repos/o/r/pulls" and m == "POST":
            self.prs.append(
                {
                    "number": 7,
                    "state": "open",
                    "head": body["head"],
                    "base": body["base"],
                    "draft": body["draft"],
                    "title": body["title"],
                    "merged": self.merged,
                    "merged_at": "x" if self.merged else None,
                }
            )
            return httpx.Response(
                201, json={"number": 7, "html_url": "https://github.com/o/r/pull/7"}
            )
        if p == "/repos/o/r/pulls" and m == "GET":
            head = req.url.params.get("head", "").split(":", 1)[1]
            return httpx.Response(
                200, json=[{"number": pr["number"]} for pr in self.prs if pr["head"] == head]
            )
        if p == "/repos/o/r/pulls/7" and m == "GET":
            return httpx.Response(
                200, json={"number": 7, "merged": self.merged, "state": self.prs[0]["state"]}
            )
        if p == "/repos/o/r/pulls/7" and m == "PATCH":
            self.prs[0]["state"] = body["state"]
            return httpx.Response(200, json={})
        return httpx.Response(404, json={})

    def factory(self):
        return lambda: httpx.Client(transport=httpx.MockTransport(self.handler))


def setup(
    tmp_path,
    *,
    has_head=True,
    branch_exists=False,
    merged=False,
    token=True,
    git=True,
    llm=None,
    grant=None,
):
    repo = tmp_path / "repo"
    shutil.copytree(DEMO, repo, ignore=shutil.ignore_patterns("__pycache__"))
    head = None
    if git:
        for a in (
            ["init", "-q", "-b", "main"],
            ["add", "-A"],
            ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "i"],
        ):
            subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
        head = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    gh = FakeGitHub(head or "0" * 40, has_head, branch_exists, merged)
    reg = PluginRegistry()
    reg.register(GitHubAdapter(http_factory=gh.factory()), granted=grant)
    rt = Runtime(
        registry=reg,
        audit=InMemoryAudit(),
        events=ListSink(),
        artifacts_dir=tmp_path / "art",
        llm=llm or LLMClient(),
        secrets=EnvSecretProvider({"github": {"GITHUB_TOKEN": TOKEN}} if token else {}),
    )
    graph = build_engine(rt, InMemorySaver())
    cfg = {"configurable": {"thread_id": "abcdef123456"}}

    def start(**target):
        return graph.invoke(
            {
                "thread_id": "abcdef123456",
                "user_id": 1,
                "user_input": "fix the bug in my code",
                "target": {"repo": str(repo), "deliver": "pr", "pr_repo": "o/r", **target},
                "plugin_context": {},
                "replies": [],
            },
            cfg,
        )

    return repo, head, gh, rt, graph, cfg, start


def local_state(repo):
    return subprocess.run(
        ["git", "-C", str(repo), "status", "--porcelain", "-b"], capture_output=True, text=True
    ).stdout, subprocess.run(
        ["git", "-C", str(repo), "branch", "--list"], capture_output=True, text=True
    ).stdout


def test_card_names_the_target_and_nothing_is_published_before_approval(tmp_path):
    repo, head, gh, rt, graph, cfg, start = setup(tmp_path)
    c = start()["__interrupt__"][0].value
    assert (
        "DRAFT pull request on o/r (base main) from new branch aeops/abcdef12" in c["description"]
    )
    assert c["risk_level"] == "medium" and c["revertible"] and "pr:o/r@main" in c["resources"]
    assert gh.mutations == []  # proposing only reads


def test_approval_publishes_a_draft_pr_via_rest_and_leaves_the_local_repo_alone(tmp_path):
    repo, head, gh, rt, graph, cfg, start = setup(tmp_path)
    before = local_state(repo)
    start()
    r = graph.invoke(Command(resume=YES), cfg)
    assert any("opened draft PR #7: https://github.com/o/r/pull/7" in x for x in r["replies"])
    assert gh.refs["aeops/abcdef12"] == head  # branch created at the verified local HEAD
    assert "/ len(items)" in gh.files[("aeops/abcdef12", "stats.py")]
    assert gh.prs[0]["draft"] is True and gh.prs[0]["base"] == "main"
    assert (
        local_state(repo) == before
        and (repo / "stats.py").read_text().count("(len(items) + 1)") == 1
    )
    assert all(c[2] == "api.github.com" and c[3] == f"Bearer {TOKEN}" for c in gh.log)
    assert TOKEN not in json.dumps(rt.audit.rows) + str(rt.events.events) + " ".join(r["replies"])


def test_if_the_tests_still_fail_with_the_patch_nothing_is_published(tmp_path):
    still_wrong = (DEMO / "stats.py").read_text().replace("(len(items) + 1)", "(len(items) + 2)")

    class Chat:
        def complete(self, prompt):
            return json.dumps({"file": "stats.py", "content": still_wrong})

    class LLM:
        def large(self):
            return Chat()

        small = large

    repo, head, gh, rt, graph, cfg, start = setup(tmp_path, llm=LLM())
    c = start()["__interrupt__"][0].value
    assert c["type"] == "approval_required"
    r = graph.invoke(Command(resume=YES), cfg)
    assert r["__interrupt__"][0].value["kind"] == "revert"  # execution failed: undo is offered
    r = graph.invoke(Command(resume=YES), cfg)
    assert gh.mutations == [] and gh.prs == []
    assert any("nothing was published" in x for x in r["replies"])


@pytest.mark.parametrize(
    "kw,msg",
    [
        ({"has_head": False}, "does not have your local HEAD"),
        ({"branch_exists": True}, "already exists on o/r"),
        ({"token": False}, "add credential GITHUB_TOKEN"),
        ({"git": False}, "needs a git repository"),
    ],
)
def test_unsafe_or_impossible_pr_requests_are_refused_before_any_card(tmp_path, kw, msg):
    *_, gh, rt, graph, cfg, start = setup(tmp_path, **kw)
    r = start()
    assert "__interrupt__" not in r and any(msg in x for x in r["replies"])
    assert gh.mutations == []


@pytest.mark.parametrize("pr_repo", ["../x", "o", "o/r/extra", "", "o/r;rm"])
def test_pr_repo_is_validated(tmp_path, pr_repo):
    *_, gh, rt, graph, cfg, start = setup(tmp_path)
    r = start(pr_repo=pr_repo)
    assert "__interrupt__" not in r and gh.log == []


def test_revert_closes_the_pr_and_deletes_the_remote_branch(tmp_path, monkeypatch):
    from aeops.plugins.base import VerifyResult

    monkeypatch.setattr(GitHubAdapter, "verify", lambda self, ctx, p: VerifyResult(passed=False))
    repo, head, gh, rt, graph, cfg, start = setup(tmp_path)
    start()
    r = graph.invoke(Command(resume=YES), cfg)
    assert r["__interrupt__"][0].value["kind"] == "revert"
    graph.invoke(Command(resume=YES), cfg)
    assert gh.prs[0]["state"] == "closed" and "aeops/abcdef12" not in gh.refs


def test_a_merged_pr_is_never_reverted(tmp_path, monkeypatch):
    from aeops.plugins.base import VerifyResult

    monkeypatch.setattr(GitHubAdapter, "verify", lambda self, ctx, p: VerifyResult(passed=False))
    repo, head, gh, rt, graph, cfg, start = setup(tmp_path, merged=True)
    start()
    graph.invoke(Command(resume=YES), cfg)
    r = graph.invoke(Command(resume=YES), cfg)
    assert gh.prs[0]["state"] == "open" and "aeops/abcdef12" in gh.refs  # untouched
    assert any("already merged" in x or "revert failed" in x for x in r["replies"])


def test_stale_edit_after_the_card_publishes_nothing(tmp_path):
    repo, head, gh, rt, graph, cfg, start = setup(tmp_path)
    start()
    (repo / "stats.py").write_text((repo / "stats.py").read_text() + "\n# colleague edit\n")
    graph.invoke(Command(resume=YES), cfg)
    assert "approval_void" in rt.audit.events() and gh.mutations == []


def test_without_the_write_pr_grant_no_proposal_is_made(tmp_path):
    reg_perms = {"read:repo", "write:workspace", "write:branch"}
    *_, gh, rt, graph, cfg, start = setup(tmp_path, grant=reg_perms)
    r = start()
    assert (
        "__interrupt__" not in r
        and any("write:pr" in x for x in r["replies"])
        and gh.mutations == []
    )


def test_the_plugin_never_shells_out_to_git_push():
    src = (Path(__file__).parents[2] / "src/aeops/plugins/github").glob("*.py")
    assert not any('"push"' in f.read_text() or "'push'" in f.read_text() for f in src)


def test_a_failure_halfway_through_publishing_removes_the_branch_it_created(tmp_path, monkeypatch):
    repo, head, gh, rt, graph, cfg, start = setup(tmp_path)
    orig = gh.handler

    def failing(req):
        if req.method == "POST" and req.url.path == "/repos/o/r/pulls":
            return httpx.Response(422, json={})
        return orig(req)

    gh.handler = failing
    start()
    r = graph.invoke(Command(resume=YES), cfg)
    assert r["__interrupt__"][0].value["kind"] == "revert"
    graph.invoke(Command(resume=YES), cfg)
    assert "aeops/abcdef12" not in gh.refs and gh.prs == []  # nothing left behind
    assert ("DELETE", "/repos/o/r/git/refs/heads/aeops/abcdef12") in [(c[0], c[1]) for c in gh.log]


def commit_all(repo, msg):
    for a in (
        ["add", "-A"],
        ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", msg],
    ):
        subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)


def test_uncommitted_edits_are_refused_so_the_pr_equals_the_approved_diff(tmp_path):
    repo, head, gh, rt, graph, cfg, start = setup(tmp_path)
    (repo / "stats.py").write_text((repo / "stats.py").read_text() + "\n# uncommitted note\n")
    r = start()
    assert "__interrupt__" not in r and any("uncommitted changes" in x for x in r["replies"])
    assert gh.mutations == []


def test_a_tracked_file_edited_after_approval_stops_publishing(tmp_path):
    repo, head, gh, rt, graph, cfg, start = setup(tmp_path)
    (repo / "README.md").write_text("docs\n")
    commit_all(repo, "docs")
    start()
    (repo / "README.md").write_text(
        "docs edited after the card was shown\n"
    )  # not in the fingerprint
    r = graph.invoke(Command(resume=YES), cfg)
    assert gh.mutations == [] and gh.prs == []
    assert (
        r["__interrupt__"][0].value["kind"] == "revert"
    )  # execution failed: undo offered, nothing published


def test_transport_errors_midway_also_remove_the_branch(tmp_path):
    repo, head, gh, rt, graph, cfg, start = setup(tmp_path)
    orig = gh.handler

    def flaky(req):
        if req.method == "PUT":
            raise httpx.ConnectTimeout("boom")
        return orig(req)

    gh.handler = flaky
    start()
    graph.invoke(Command(resume=YES), cfg)
    assert "aeops/abcdef12" not in gh.refs  # cleaned up even though the error was not a RestError
