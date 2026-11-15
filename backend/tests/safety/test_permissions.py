"""Permissions are enforced by the framework: before diagnose, at propose and at execute."""

from tests.helpers import FakePlugin, Harness

PERMS = ["read:x", "write:y"]


def make(granted):
    fake = FakePlugin(perms=PERMS)
    h = Harness(fake)
    h.reg.set_granted("fake", set(granted))
    return h, fake


def test_without_the_read_grant_diagnosis_never_runs():
    h, fake = make([])
    r = h.start("fix my widget")
    assert "__interrupt__" not in r and any(
        "lacks permission(s): read:x" in x for x in r["replies"]
    )
    assert "diagnosis" not in h.sink.types() and fake.executes == 0


def test_read_only_grant_can_diagnose_but_never_propose_an_action():
    h, fake = make(["read:x"])
    r = h.start("fix my widget")
    assert "__interrupt__" not in r and fake.executes == 0
    assert any("proposal refused: plugin lacks permission(s): write:y" in x for x in r["replies"])
    assert "diagnosis" in h.sink.types()


def test_revoking_the_write_grant_while_a_card_is_open_voids_the_approval():
    h, fake = make(PERMS)
    r = h.start("fix my widget")
    assert h.pending(r)["type"] == "approval_required"
    h.reg.set_granted("fake", {"read:x"})  # an admin revokes the grant
    r = h.approve()
    assert fake.executes == 0
    void = [e for e in h.audit.rows if e["event"] == "approval_void"][0]
    assert void["detail"]["reason"] == "permission_revoked"
    assert "__interrupt__" not in r  # re-run is refused at propose: no write grant


def test_deactivating_the_plugin_while_a_card_is_open_voids_the_approval():
    h, fake = make(PERMS)
    h.start("fix my widget")
    h.reg.disable("fake")
    r = h.approve()
    assert fake.executes == 0
    reasons = [e["detail"]["reason"] for e in h.audit.rows if e["event"] == "approval_void"]
    assert reasons == ["plugin_inactive"]
    assert any("is not active" in x for x in r["replies"])  # the redo is blocked at preflight


def test_a_deactivated_plugin_cannot_revert_either():
    h, fake = make(PERMS)
    fake.verify_results = [False]
    h.start("fix my widget")
    r = h.approve()
    assert h.pending(r)["kind"] == "revert"
    h.reg.disable("fake")
    r = h.approve()
    assert fake.reverts == 0 and any("revert blocked" in x for x in r["replies"])


def test_granular_proposal_permissions_are_enforced():
    class Granular(FakePlugin):
        def propose(self, ctx, diagnosis):
            return super().propose(ctx, diagnosis).model_copy(update={"permissions": ["write:z"]})

    fake = Granular(perms=["read:x", "write:y", "write:z"])
    h = Harness(fake)
    h.reg.set_granted("fake", {"read:x", "write:y"})  # y is granted but the action needs z
    r = h.start("fix my widget")
    assert any("write:z" in x for x in r["replies"]) and fake.executes == 0
