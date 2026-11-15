"""Regressions for bugs found in the full-code review."""

import logging

import pytest
from cryptography.fernet import Fernet

from aeops.core.intent import detect_mode
from aeops.secrets.file import EncryptedFileSecretProvider
from tests.helpers import FakePlugin, Harness


def test_verify_that_raises_offers_a_revert_instead_of_stranding_the_change():
    class Boom(FakePlugin):
        def verify(self, ctx, proposal):
            raise RuntimeError("cloud API down")

    fake = Boom()
    h = Harness(fake)
    h.start("fix my widget")
    r = h.approve()
    assert fake.executes == 1 and h.pending(r)["kind"] == "revert"


def test_revert_that_raises_is_reported_not_crashed():
    class Boom(FakePlugin):
        def revert(self, ctx, proposal):
            ctx.require_approval("revert")
            raise RuntimeError("cannot undo")

    fake = Boom(verify_results=[False])
    h = Harness(fake)
    h.start("fix my widget")
    h.approve()
    r = h.approve()
    assert any("revert failed" in x for x in r["replies"])
    aid = [e for e in h.audit.rows if e["event"] == "reverted"][0]["action_id"]
    assert h.rt.ledger.get_action(aid).status == "executed"  # not marked reverted


@pytest.mark.parametrize(
    "text,mode",
    [
        ("please fix it", "fix"),
        ("don't fix anything, just tell me what is wrong", "diagnose_only"),
        ("do not fix yet", "diagnose_only"),
        ("only diagnose the problem", "diagnose_only"),
        ("diagnose only", "diagnose_only"),
        ("without applying anything", "diagnose_only"),
        ("fix it", "fix"),
    ],
)
def test_mode_detection_respects_negation(text, mode):
    assert detect_mode(text) == mode


def test_secret_store_masking_does_not_read_the_disk_per_log_record(tmp_path, monkeypatch):
    p = EncryptedFileSecretProvider(str(tmp_path / "s.enc"), Fernet.generate_key().decode())
    p.put("aws", {"K": "AKIA-masked-value"})
    monkeypatch.setattr(p, "_load", lambda: (_ for _ in ()).throw(AssertionError("disk read")))
    assert "AKIA-masked-value" in p.all_values()
    from aeops.secrets.masking import install_log_masking

    install_log_masking(p.all_values)
    logging.getLogger("t").warning("value=%s", "AKIA-masked-value")  # must not raise


def test_create_user_and_login(make_api, tmp_path):
    from aeops.cli import create_user
    from aeops.config import Settings

    api = make_api()
    s = Settings(database_url=f"sqlite:///{tmp_path / 'app.db'}", bcrypt_rounds=4)
    create_user("carol", "a-long-password", "user", s)
    r = api.c.post("/api/auth/login", json={"username": "carol", "password": "a-long-password"})
    assert r.status_code == 200 and r.json()["role"] == "user"
    with pytest.raises(ValueError):
        create_user("carol", "a-long-password", "user", s)  # duplicate
    with pytest.raises(ValueError):
        create_user("dave", "short", "user", s)
    with pytest.raises(ValueError):
        create_user("dave", "a-long-password", "root", s)


def test_stuck_running_sessions_are_reconciled_after_restart(make_api):
    from aeops.api.main import reconcile_sessions
    from aeops.plugins.registry import PluginRegistry

    reg = PluginRegistry()
    fake = FakePlugin()
    reg.register(fake)
    api = make_api(reg)
    fake.rt = api.st.rt
    h = api.login("alice", "pw")
    tid = api.c.post("/api/sessions", json={"message": "fix my widget"}, headers=h).json()[
        "thread_id"
    ]
    api.st.sessions.set_status(tid, "running")  # as if the process died mid-update
    orphan = "orphan-thread"
    api.st.sessions.create(orphan, api.st.users.by_username("alice").id)
    api.st.sessions.set_status(orphan, "running")  # no checkpoint at all
    assert reconcile_sessions(api.st) == 2
    assert api.st.sessions.get(tid).status == "waiting_approval"
    assert api.st.sessions.get(orphan).status == "failed"
    # and the approval can now be decided
    card = api.c.get(f"/api/sessions/{tid}", headers=h).json()["pending_interrupt"]
    body = {"action_id": card["action_id"], "kind": "execute", "decision": "approve"}
    assert api.c.post(f"/api/sessions/{tid}/decisions", json=body, headers=h).status_code == 202
    assert fake.executes == 1
