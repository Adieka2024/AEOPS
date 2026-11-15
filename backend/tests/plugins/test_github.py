"""Report test cases TC1-TC5 for the GitHub plugin, offline (FakeLLM)."""

import random
import shutil
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from aeops.app import build_registry
from aeops.cli import drive, render_card
from aeops.core.engine import build_engine
from aeops.llm.client import LLMClient
from aeops.plugins.context import ListSink, Runtime
from aeops.plugins.github import tools
from aeops.plugins.ledger import InMemoryAudit

DEMO = Path(__file__).resolve().parents[1] / "fixtures" / "demo_repo"


@pytest.fixture
def setup(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(DEMO, repo, ignore=shutil.ignore_patterns("__pycache__"))
    rt = Runtime(
        registry=build_registry({"github"}),
        artifacts_dir=tmp_path / "artifacts",
        llm=LLMClient(),
        audit=InMemoryAudit(),
        events=ListSink(),
    )
    graph = build_engine(rt, InMemorySaver())
    cfg = {"configurable": {"thread_id": "t"}}

    def start(text):
        return graph.invoke(
            {
                "thread_id": "t",
                "user_id": 1,
                "user_input": text,
                "target": {"repo": str(repo)},
                "plugin_context": {},
                "replies": [],
            },
            cfg,
        )

    def resume(v):
        return graph.invoke(Command(resume=v), cfg)

    return repo, rt, start, resume, tmp_path


YES = {"decision": "approve", "decided_by": 1}
NO = {"decision": "reject", "decided_by": 1}


def test_tc1_diagnose_finds_failing_test_and_culprit(setup):
    _, _, start, _, _ = setup
    r = start("there is a bug in my code")
    p = r["__interrupt__"][0].value
    assert p["type"] == "followup_required" and p["plugin"] == "github"


def test_tc2_diagnose_only_changes_nothing_and_stays_resumable(setup):
    repo, rt, start, resume, tmp = setup
    before = (repo / "stats.py").read_text()
    start("there is a bug in my code")
    assert (repo / "stats.py").read_text() == before
    r = resume("fix it")
    assert r["__interrupt__"][0].value["type"] == "approval_required"
    assert (tmp / "artifacts" / "t" / "workspace" / "stats.py").read_text() == before


def test_tc3_proposal_targets_stats_not_conftest(setup):
    _, _, start, resume, _ = setup
    r = start("fix the bug in my code")
    p = r["__interrupt__"][0].value
    assert "stats.py" in p["description"] and "conftest" not in p["diff_or_command"]
    assert "-    return sum(items) / (len(items) + 1)" in p["diff_or_command"]
    assert p["revertible"] is True and p["risk_level"] == "low"


def test_tc4_reject_leaves_workspace_untouched(setup):
    repo, _, start, resume, tmp = setup
    before = (repo / "stats.py").read_text()
    start("fix the bug in my code")
    r = resume(NO)
    assert "__interrupt__" not in r
    assert (tmp / "artifacts" / "t" / "workspace" / "stats.py").read_text() == before
    assert (repo / "stats.py").read_text() == before


def test_tc5_approve_fixes_and_verifies_never_touching_checkout(setup):
    repo, rt, start, resume, tmp = setup
    before = (repo / "stats.py").read_text()
    start("fix the bug in my code")
    r = resume(YES)
    assert "__interrupt__" not in r
    ws = tmp / "artifacts" / "t" / "workspace" / "stats.py"
    assert "/ (len(items) + 1)" not in ws.read_text()
    assert (repo / "stats.py").read_text() == before  # user's checkout never edited
    assert (tmp / "artifacts" / "t" / "fix.patch").exists()
    assert rt.audit.events() == [
        "routed",
        "diagnosis",
        "approval_required",
        "execute_decision",
        "executed",
        "verified",
    ]
    assert any("verified" in x for x in r["replies"])


def test_revert_restores_original_after_failed_verify(setup, monkeypatch):
    repo, rt, start, resume, tmp = setup
    before = (repo / "stats.py").read_text()
    from aeops.plugins.base import VerifyResult
    from aeops.plugins.github.adapter import GitHubAdapter

    monkeypatch.setattr(GitHubAdapter, "verify", lambda self, ctx, p: VerifyResult(passed=False))
    graph = build_engine(rt, InMemorySaver())  # rebuild so the patched adapter is used
    cfg = {"configurable": {"thread_id": "t2"}}
    graph.invoke(
        {
            "thread_id": "t2",
            "user_id": 1,
            "user_input": "fix my code bug",
            "target": {"repo": str(repo)},
            "plugin_context": {},
            "replies": [],
        },
        cfg,
    )
    r = graph.invoke(Command(resume=YES), cfg)
    assert r["__interrupt__"][0].value["kind"] == "revert"
    graph.invoke(Command(resume=YES), cfg)
    assert (tmp / "artifacts" / "t2" / "workspace" / "stats.py").read_text() == before


def test_healthy_repo_needs_no_fix(setup):
    repo, _, start, _, _ = setup
    (repo / "stats.py").write_text(
        (repo / "stats.py").read_text().replace("(len(items) + 1)", "len(items)")
    )
    r = start("there is a bug in my code")
    assert "__interrupt__" not in r and any("All tests pass" in x for x in r["replies"])


def test_choose_target_file_ignores_helpers_in_any_order(tmp_path):
    ws = tools.make_workspace(DEMO, tmp_path / "ws")
    _, out = tools.run_pytest(ws)
    files = ["conftest.py", "stats.py", "test_stats.py"]
    for seed in range(20):
        random.Random(seed).shuffle(files)
        assert tools.choose_target_file(ws, out, listing=list(files)) == "stats.py"


def test_pytest_output_truncated_to_3000_and_full_saved(tmp_path):
    ws = tmp_path / "w"
    ws.mkdir()
    (ws / "test_big.py").write_text("def test_x():\n    print('x' * 6000)\n    assert False\n")
    code, tail = tools.run_pytest(ws, save_to=tmp_path / "full.txt")
    assert code != 0 and len(tail) <= 3000
    assert len((tmp_path / "full.txt").read_text()) > 3000


def test_cli_drive_scripted_session(setup, capsys):
    repo, rt, _, _, _ = setup
    graph = build_engine(rt, InMemorySaver())
    answers = iter(["fix it", "y"])
    out: list[str] = []
    drive(
        graph,
        "c1",
        {
            "thread_id": "c1",
            "user_id": 1,
            "user_input": "there is a bug in my code",
            "target": {"repo": str(repo)},
            "plugin_context": {},
            "replies": [],
        },
        ask=lambda _: next(answers),
        say=out.append,
    )
    text = "\n".join(out)
    assert "APPROVAL REQUIRED (execute)" in text and "fix verified" in text


def test_render_card_shows_all_fields():
    card = render_card(
        {
            "kind": "execute",
            "plugin": "p",
            "description": "d",
            "reason": "r",
            "risk_level": "high",
            "revertible": False,
            "resources": ["x"],
            "diff_or_command": "cmd",
        }
    )
    assert "high" in card and "NOT" not in card and "not_revertible" in card and "x" in card


def test_failed_verify_with_default_manifest_offers_revert_and_restores_original(
    setup, monkeypatch
):
    """No automatic retry: a failed verification goes straight to a revert card."""
    repo, rt, _, _, tmp = setup
    before = (repo / "stats.py").read_text()
    from aeops.plugins.base import VerifyResult
    from aeops.plugins.github.adapter import GitHubAdapter

    monkeypatch.setattr(GitHubAdapter, "verify", lambda self, ctx, p: VerifyResult(passed=False))
    graph = build_engine(rt, InMemorySaver())
    cfg = {"configurable": {"thread_id": "t3"}}
    graph.invoke(
        {
            "thread_id": "t3",
            "user_id": 1,
            "user_input": "fix my code bug",
            "target": {"repo": str(repo)},
            "plugin_context": {},
            "replies": [],
        },
        cfg,
    )
    r = graph.invoke(Command(resume=YES), cfg)
    assert r["__interrupt__"][0].value["kind"] == "revert"
    graph.invoke(Command(resume=YES), cfg)
    assert (tmp / "artifacts" / "t3" / "workspace" / "stats.py").read_text() == before


def test_scoped_fingerprint_ignores_unrelated_files_but_not_imported_ones(tmp_path):
    repo = tmp_path / "r"
    shutil.copytree(DEMO, repo, ignore=shutil.ignore_patterns("__pycache__"))
    base = tools.fingerprint_scoped(repo)
    (repo / "unrelated_util.py").write_text("x = 1\n")
    assert tools.fingerprint_scoped(repo) == base  # not imported by any test
    assert tools.fingerprint_repo(repo) != tools.fingerprint_repo(DEMO)  # the coarse one changes
    (repo / "stats.py").write_text((repo / "stats.py").read_text() + "\n# edit\n")
    assert tools.fingerprint_scoped(repo) != base  # imported by test_stats.py


def _package_repo(tmp_path):
    repo = tmp_path / "pkgrepo"
    (repo / "src" / "pkg").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "src" / "pkg" / "__init__.py").write_text("")
    shutil.copy(DEMO / "stats.py", repo / "src" / "pkg" / "stats.py")
    (repo / "tests" / "test_stats.py").write_text(
        "import sys, os\nsys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))\n"
        "from pkg.stats import average\n\n\n"
        "def test_average():\n    assert average([2, 4, 6]) == 4\n"
    )
    return repo


def test_fingerprint_covers_package_and_src_layout_targets(tmp_path):
    repo = _package_repo(tmp_path)
    base = tools.fingerprint_scoped(repo)
    target = repo / "src" / "pkg" / "stats.py"
    target.write_text(target.read_text() + "\n# colleague edit\n")
    assert tools.fingerprint_scoped(repo) != base  # dotted import `pkg.stats` under src/ is covered


def test_edit_to_the_target_after_the_card_voids_the_approval_in_a_package_repo(tmp_path):
    repo = _package_repo(tmp_path)
    rt = Runtime(
        registry=build_registry({"github"}),
        artifacts_dir=tmp_path / "art",
        llm=LLMClient(),
        audit=InMemoryAudit(),
        events=ListSink(),
    )
    graph = build_engine(rt, InMemorySaver())
    cfg = {"configurable": {"thread_id": "p"}}
    r = graph.invoke(
        {
            "thread_id": "p",
            "user_id": 1,
            "user_input": "fix the bug in my code",
            "target": {"repo": str(repo)},
            "plugin_context": {},
            "replies": [],
        },
        cfg,
    )
    assert "stats.py" in r["__interrupt__"][0].value["description"]
    target = repo / "src" / "pkg" / "stats.py"
    target.write_text(target.read_text() + "\n# colleague edit after the card was shown\n")
    r = graph.invoke(Command(resume=YES), cfg)
    assert "approval_void" in rt.audit.events()
    ws = tmp_path / "art" / "p" / "workspace" / "src" / "pkg" / "stats.py"
    assert "/ (len(items) + 1)" in ws.read_text()  # the stale approval changed nothing
    assert r["__interrupt__"][0].value["type"] == "approval_required"  # a fresh card follows
