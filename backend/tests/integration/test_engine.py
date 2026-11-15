import pytest

from aeops.errors import AlreadyDecided, NotApproved
from aeops.plugins.context import ToolContext
from tests.helpers import FakePlugin, Harness


def test_diagnose_only_pauses_then_fix_it_reaches_approval():
    fake = FakePlugin()
    h = Harness(fake)
    r = h.start("my widget is broken")
    assert h.pending(r)["type"] == "followup_required"
    r = h.resume("fix it")
    p = h.pending(r)
    assert p["type"] == "approval_required" and p["kind"] == "execute"
    assert p["risk_level"] == "low" and p["revertible"] is True and p["resources"] == ["widget:1"]
    assert fake.executes == 0  # FR5/FR6: nothing ran yet


def test_approve_executes_exactly_once_and_verifies():
    fake = FakePlugin()
    h = Harness(fake)
    h.start("fix my widget")
    r = h.approve()
    assert "__interrupt__" not in r
    assert fake.executes == 1 and fake.approved_at_call == [True]
    assert h.audit.events() == [
        "routed",
        "diagnosis",
        "approval_required",
        "execute_decision",
        "executed",
        "verified",
    ]
    assert h.sink.types() == ["routed", "diagnosis", "executed", "verified"]


def test_reject_changes_nothing():
    fake = FakePlugin()
    h = Harness(fake)
    h.start("fix my widget")
    r = h.reject()
    assert fake.executes == 0 and fake.reverts == 0
    assert "__interrupt__" not in r
    assert any("rejected" in x for x in r["replies"])


def test_verify_failure_goes_to_revert_gate_and_revert_needs_approval():
    fake = FakePlugin(verify_results=[False])
    h = Harness(fake)
    h.start("fix my widget")
    r = h.approve()
    p = h.pending(r)
    assert p["kind"] == "revert" and fake.reverts == 0
    h.approve()
    assert fake.reverts == 1 and fake.executes == 1


def test_revert_rejected_means_no_revert():
    fake = FakePlugin(verify_results=[False])
    h = Harness(fake)
    h.start("fix my widget")
    h.approve()
    h.reject()
    assert fake.reverts == 0


def test_not_revertible_is_reported_not_offered():
    fake = FakePlugin(verify_results=[False], revertible=False)
    h = Harness(fake)
    h.start("fix my widget")
    r = h.approve()
    assert "__interrupt__" not in r
    assert any("not_revertible" in x for x in r["replies"])


def test_revert_action_stored_before_approval_request():
    fake = FakePlugin()
    h = Harness(fake)
    r = h.start("fix my widget")
    action_id = h.pending(r)["action_id"]
    rec = h.rt.ledger.get_action(action_id)
    assert rec is not None and rec.revert_action == {"restore": "old"}
    assert h.rt.ledger.decision(action_id, "execute") is None


def test_missing_plugin_reply_and_nothing_runs():
    fake = FakePlugin(name="aws", keywords=["ec2"])
    h = Harness(fake, enabled=False)
    r = h.start("ec2 is down")
    assert r["replies"] == ["please enable the aws plugin"]
    assert fake.executes == 0


def test_test_only_plugin_routes_without_engine_change():  # NFR2 / FR13
    h = Harness(FakePlugin(name="zzz", keywords=["gizmo"]))
    assert h.pending(h.start("gizmo trouble"))["plugin"] == "zzz"


def test_healthy_ends_run():
    h = Harness(FakePlugin(healthy=True))
    r = h.start("my widget")
    assert "__interrupt__" not in r


def test_stale_fingerprint_rediagnoses_before_proposing():
    fake = FakePlugin()
    h = Harness(fake)
    h.start("my widget is broken")
    fake.fp = "v2"
    r = h.resume("fix it")
    assert h.pending(r)["type"] == "approval_required"
    replies = h.approve()["replies"]
    assert sum("widget is broken" in x for x in replies) == 2
    assert any("re-diagnosing" in x for x in replies)


def test_missing_credential_stops_before_any_tool():
    fake = FakePlugin(creds=["API_KEY"])
    h = Harness(fake)
    r = h.start("fix my widget")
    assert "__interrupt__" not in r
    assert any("add credential API_KEY for plugin fake" in x for x in r["replies"])
    assert fake.executes == 0


def test_replies_not_duplicated_by_subgraph():
    h = Harness(FakePlugin())
    h.start("fix my widget")
    replies = h.approve()["replies"]
    assert len(replies) == len(set(replies)) and len(replies) >= 3


def test_toolcontext_refuses_without_approval():
    h = Harness(FakePlugin())
    ctx = ToolContext(h.rt, "t", "fake")
    with pytest.raises(NotApproved):
        ctx.require_approval("execute")
    with pytest.raises(NotApproved):
        ctx.approved("execute", "nope")


def test_double_decision_rejected():
    h = Harness(FakePlugin())
    r = h.start("fix my widget")
    aid = h.pending(r)["action_id"]
    h.approve()
    with pytest.raises(AlreadyDecided):
        h.rt.ledger.record_decision(aid, "execute", "approve", 1)


def test_state_change_after_approval_voids_it_and_requires_a_new_one():
    """Commit-time validation: approving a stale card must not execute."""
    fake = FakePlugin()
    h = Harness(fake)
    h.start("fix my widget")
    fake.fp = "v2"  # the world changed while the card was open
    r = h.approve()
    assert fake.executes == 0
    assert h.pending(r)["type"] == "approval_required"  # re-diagnosed, fresh card
    assert "approval_void" in h.audit.events() and "approval_void" in h.sink.types()
    first = [x for x in h.audit.rows if x["event"] == "approval_void"][0]["action_id"]
    assert h.rt.ledger.get_action(first).status == "voided"
    h.approve()
    assert fake.executes == 1  # only the fresh approval executed


def test_repeated_voids_stop_the_run_without_executing():
    fake = FakePlugin()
    h = Harness(fake)
    h.start("fix my widget")
    fake.fp = "v2"
    h.approve()
    fake.fp = "v3"
    r = h.approve()
    assert "__interrupt__" not in r and fake.executes == 0
    assert h.audit.events().count("approval_void") == 2


def test_fingerprint_failure_fails_closed():
    fake = FakePlugin()
    h = Harness(fake)
    h.start("fix my widget")

    def boom(ctx, state):
        raise RuntimeError("cloud unreachable")

    fake.fingerprint = boom
    with pytest.raises(RuntimeError):  # the re-diagnosis after the void also fails: run aborts
        h.approve()
    assert fake.executes == 0
    assert "approval_void" in h.audit.events()


def test_executed_status_is_recorded_so_a_rerun_can_skip_the_action():
    """If the node re-runs after the executor already ran, the ledger status stops a second run."""
    fake = FakePlugin()
    h = Harness(fake)
    r = h.start("fix my widget")
    aid = h.pending(r)["action_id"]
    h.approve()
    assert fake.executes == 1
    assert h.rt.ledger.get_action(aid).status == "executed"
