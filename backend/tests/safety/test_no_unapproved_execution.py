"""NFR1: executors are spied; zero calls before an approval record exists, on every path."""

import re
from pathlib import Path

import pytest

from tests.helpers import FakePlugin, Harness

SRC = Path(__file__).resolve().parents[2] / "src" / "aeops"

# (name, decisions after the first approval card, verify results, expected executes, reverts)
PATHS = [
    ("reject", ["reject"], [True], 0, 0),
    ("approve", ["approve"], [True], 1, 0),
    ("approve-verify-fail-revert-approved", ["approve", "approve"], [False], 1, 1),
    ("approve-verify-fail-revert-rejected", ["approve", "reject"], [False], 1, 0),
]


@pytest.mark.parametrize("name,decisions,verify,exp_exec,exp_rev", PATHS)
def test_every_path_never_executes_without_approval(name, decisions, verify, exp_exec, exp_rev):
    fake = FakePlugin(verify_results=list(verify))
    h = Harness(fake)
    r = h.start("fix my widget")
    assert fake.executes == 0  # nothing before the first approval
    for d in decisions:
        assert "__interrupt__" in r
        r = h.resume({"decision": d, "decided_by": 1})
    assert fake.executes == exp_exec and fake.reverts == exp_rev
    assert all(fake.approved_at_call)


def test_followup_fix_it_is_not_approval():
    fake = FakePlugin()
    h = Harness(fake)
    h.start("my widget is broken")
    h.resume("fix it")
    assert fake.executes == 0


def test_recalled_fix_still_passes_the_gate():
    fake = FakePlugin()
    h = Harness(fake)
    h.rt.recall = lambda text: "previously fixed by replacing widget"
    r = h.start("fix my widget")
    assert h.pending(r)["type"] == "approval_required"
    assert fake.executes == 0


def test_tool_refuses_when_called_without_approved_context():
    from aeops.errors import NotApproved
    from aeops.plugins.base import Proposal

    fake = FakePlugin()
    h = Harness(fake)
    from aeops.plugins.context import ToolContext

    with pytest.raises(NotApproved):
        fake.execute(
            ToolContext(h.rt, "t", "fake"),
            Proposal(description="x", diff_or_command="x", reason="x", risk_level="low"),
        )
    assert fake.executes == 0


def test_no_auto_approve_in_src():
    pattern = re.compile(r"auto[_-]?approv|bypass_approval|trusted_mode|skip_approval", re.I)
    offenders = [str(p) for p in SRC.rglob("*.py") if pattern.search(p.read_text())]
    assert offenders == []


def test_eval_approver_not_importable_from_src():
    offenders = [
        str(p)
        for p in SRC.rglob("*.py")
        if re.search(r"^\s*(from|import)\s+eval\b", p.read_text(), re.M)
    ]
    assert offenders == []
