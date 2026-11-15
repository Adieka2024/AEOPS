"""Expiry, guardrails, encrypted secrets and production config guard."""

from datetime import UTC, datetime, timedelta

import pytest
from cryptography.fernet import Fernet

from aeops.api.main import check_production_config
from aeops.config import Settings
from aeops.errors import ConfigError, ProposalRefused
from aeops.plugins.github.guardrails import check_patch
from aeops.secrets.file import EncryptedFileSecretProvider
from tests.helpers import FakePlugin, Harness


def test_approval_expires_and_is_not_honoured():
    fake = FakePlugin()
    h = Harness(fake)
    now = [datetime.now(UTC)]
    h.rt.clock = lambda: now[0]
    h.rt.approval_ttl_minutes = 30
    r = h.start("fix my widget")
    assert h.pending(r)["expires_at"]
    now[0] += timedelta(minutes=31)  # the card sat open too long
    r = h.approve()
    assert fake.executes == 0
    assert "approval_void" in h.audit.events()
    assert [e for e in h.audit.rows if e["event"] == "approval_void"][0]["detail"][
        "reason"
    ] == "expired"


def test_approval_within_ttl_executes():
    fake = FakePlugin()
    h = Harness(fake)
    h.start("fix my widget")
    h.approve()
    assert fake.executes == 1


@pytest.mark.parametrize(
    "target,diff",
    [
        ("test_stats.py", "+x\n-y"),
        ("conftest.py", "+x"),
        ("pyproject.toml", "+x"),
        (".github/workflows/ci.yml", "+x"),
        ("app.py", "\n".join("+l" for _ in range(81))),
        ("app.py", '+aws = "AKIAABCDEFGHIJKLMNOP"'),
        ("app.py", '+password = "hunter2hunter2"'),
    ],
)
def test_guardrails_refuse(target, diff):
    with pytest.raises(ProposalRefused):
        check_patch(target, diff)


def test_guardrails_allow_small_source_fix():
    check_patch("stats.py", "--- a/stats.py\n+++ b/stats.py\n-  return 1\n+  return 2")


def test_refused_proposal_is_reported_and_nothing_runs():
    class Refusing(FakePlugin):
        def propose(self, ctx, diagnosis):
            raise ProposalRefused("protected path")

    fake = Refusing()
    h = Harness(fake)
    r = h.start("fix my widget")
    assert "__interrupt__" not in r and fake.executes == 0
    assert any("proposal refused: protected path" in x for x in r["replies"])
    assert "proposal_refused" in h.audit.events()


def test_encrypted_secret_store_persists_and_is_not_plaintext(tmp_path):
    key = Fernet.generate_key().decode()
    path = str(tmp_path / "s.enc")
    p = EncryptedFileSecretProvider(path, key)
    p.put("aws", {"AWS_ACCESS_KEY_ID": "AKIA-plain-canary"})
    assert b"AKIA-plain-canary" not in (tmp_path / "s.enc").read_bytes()
    again = EncryptedFileSecretProvider(path, key)  # "restart"
    assert again.get("aws", "AWS_ACCESS_KEY_ID") == "AKIA-plain-canary"
    assert again.names("aws") == ["AWS_ACCESS_KEY_ID"]
    with pytest.raises(ValueError):
        EncryptedFileSecretProvider(path, "")


def test_production_refuses_default_secrets():
    with pytest.raises(ConfigError):
        check_production_config(Settings(app_env="production"))
    check_production_config(
        Settings(app_env="production", jwt_secret="x" * 40, admin_password="a-long-password")
    )
    check_production_config(Settings(app_env="dev"))


def test_production_refuses_to_store_credentials_in_memory(make_api):
    from aeops.plugins.registry import PluginRegistry

    reg = PluginRegistry()
    reg.register(FakePlugin(creds=["API_KEY"]))
    api = make_api(reg)
    api.st.settings.app_env = "production"
    admin = api.login("admin", "adminpw")
    r = api.c.put("/api/plugins/fake/credentials", json={"API_KEY": "v"}, headers=admin)
    assert r.status_code == 409
