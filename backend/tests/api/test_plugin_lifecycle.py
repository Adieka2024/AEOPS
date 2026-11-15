# ruff: noqa: E501
"""Install -> credentials -> permissions -> validate -> activate, enforced by the API."""

import pytest

from aeops.plugins.base import ValidationResult
from aeops.plugins.registry import PluginRegistry
from tests.helpers import FakePlugin


class Checked(FakePlugin):
    def __init__(self, ok=True, boom=False, **kw):
        super().__init__(**kw)
        self.ok, self.boom = ok, boom

    def validate(self, ctx):
        if self.boom:
            raise RuntimeError(
                f"connect failed with key {ctx.secret('API_KEY')}"
            )  # leaks if echoed
        return ValidationResult(ok=self.ok, detail="" if self.ok else "ConnectTimeout")


@pytest.fixture
def lc(make_api):
    reg = PluginRegistry()
    plugin = Checked(name="svc", keywords=["svc"], creds=["API_KEY"], perms=["read:x", "write:y"])
    reg.register(plugin, enabled=False)
    api = make_api(reg)
    api.admin = api.login("admin", "adminpw")
    api.user = api.login("alice", "pw")
    api.plugin = plugin
    return api


def post(api, path, **kw):
    return api.c.post(f"/api/plugins/svc/{path}", headers=kw.pop("headers", api.admin), **kw)


def status(api):
    return [p for p in api.c.get("/api/plugins", headers=api.user).json() if p["name"] == "svc"][0]


def test_full_lifecycle_in_order(lc):
    assert status(lc)["status"] == "available"
    assert post(lc, "install").json()["status"] == "needs_credentials"
    assert (
        lc.c.put(
            "/api/plugins/svc/credentials", json={"API_KEY": "k-123456"}, headers=lc.admin
        ).status_code
        == 200
    )
    assert status(lc)["status"] == "needs_permissions"
    r = lc.c.put("/api/plugins/svc/permissions", json={"granted": ["read:x"]}, headers=lc.admin)
    assert r.json()["status"] == "needs_validation" and r.json()["granted_permissions"] == [
        "read:x"
    ]
    assert post(lc, "validate").json()["status"] == "ready"
    assert post(lc, "enable").json()["status"] == "active"
    assert lc.st.rt.registry.is_enabled("svc") and lc.st.rt.registry.granted("svc") == {"read:x"}
    assert post(lc, "disable").json()["status"] == "ready"
    assert not lc.st.rt.registry.is_enabled("svc")


def test_steps_cannot_be_skipped_and_need_admin(lc):
    assert post(lc, "enable").status_code == 409  # not installed
    assert (
        lc.c.put(
            "/api/plugins/svc/credentials", json={"API_KEY": "k"}, headers=lc.admin
        ).status_code
        == 409
    )
    assert post(lc, "install", headers=lc.user).status_code == 403
    post(lc, "install")
    assert post(lc, "enable").status_code == 409  # credentials missing
    lc.c.put("/api/plugins/svc/credentials", json={"API_KEY": "k-123456"}, headers=lc.admin)
    assert post(lc, "enable").status_code == 409  # permissions not reviewed
    r = lc.c.put("/api/plugins/svc/permissions", json={"granted": ["write:nope"]}, headers=lc.admin)
    assert r.status_code == 409  # cannot grant what was not requested
    lc.c.put("/api/plugins/svc/permissions", json={"granted": []}, headers=lc.admin)
    assert post(lc, "enable").status_code == 409  # not validated


def test_failed_validation_blocks_activation_and_reports_only_the_error_type(lc):
    post(lc, "install")
    lc.c.put(
        "/api/plugins/svc/credentials", json={"API_KEY": "CANARY-secret-9999"}, headers=lc.admin
    )
    lc.c.put("/api/plugins/svc/permissions", json={"granted": ["read:x"]}, headers=lc.admin)
    lc.plugin.ok = False
    r = post(lc, "validate")
    assert (
        r.json()["status"] == "needs_validation"
        and r.json()["validation_detail"] == "ConnectTimeout"
    )
    assert post(lc, "enable").status_code == 409
    lc.plugin.boom = True
    r = post(lc, "validate")
    assert "CANARY-secret-9999" not in r.text and r.json()["validation_detail"] == "RuntimeError"
    assert "CANARY-secret-9999" not in str(lc.st.audit.rows("x")) + r.text


def test_changing_the_grant_requires_validating_again(lc):
    post(lc, "install")
    lc.c.put("/api/plugins/svc/credentials", json={"API_KEY": "k-123456"}, headers=lc.admin)
    lc.c.put("/api/plugins/svc/permissions", json={"granted": ["read:x"]}, headers=lc.admin)
    post(lc, "validate")
    r = lc.c.put(
        "/api/plugins/svc/permissions", json={"granted": ["read:x", "write:y"]}, headers=lc.admin
    )
    assert r.json()["status"] == "needs_validation"


def test_plugin_view_lists_tools_and_requested_permissions(make_api):
    from aeops.app import build_registry

    api = make_api(build_registry(set()))
    admin = api.login("admin", "adminpw")
    aws = [p for p in api.c.get("/api/plugins", headers=admin).json() if p["name"] == "aws"][0]
    assert aws["status"] == "available" and "write:ec2.start" in aws["permissions_requested"]
    assert {t["name"] for t in aws["tools"]} >= {"describe_instance", "start_instance"}
    assert aws["tools"][0]["permission"].startswith("read:")


def test_nothing_is_active_by_default_in_the_api(make_api):
    from aeops.app import build_registry

    api = make_api(build_registry(set()))
    alice = api.login("alice", "pw")
    tid = api.c.post(
        "/api/sessions", json={"message": "there is a bug in my code"}, headers=alice
    ).json()["thread_id"]
    events = api.st.hub.history(tid)
    assert [e["data"].get("text") for e in events if e["type"] == "reply"] == [
        "please enable the github plugin"
    ]


def test_bootstrap_setting_activates_only_the_named_plugins(tmp_path):
    from fastapi.testclient import TestClient

    from aeops.api.main import create_app
    from aeops.config import Settings

    s = Settings(
        database_url=f"sqlite:///{tmp_path / 'a.db'}",
        checkpoint_path=str(tmp_path / "c.db"),
        artifacts_dir=str(tmp_path / "art"),
        app_env="dev",
        bcrypt_rounds=4,
        admin_password="adminpw1234",
        bootstrap_plugins="github",
        qdrant_path=str(tmp_path / "q"),
        jwt_secret="x" * 40,
    )
    with TestClient(create_app(s)) as c:
        tok = c.post(
            "/api/auth/login", json={"username": "admin", "password": "adminpw1234"}
        ).json()["token"]
        plugins = {
            p["name"]: p["status"]
            for p in c.get("/api/plugins", headers={"Authorization": f"Bearer {tok}"}).json()
        }
    assert (
        plugins["github"] == "active"
        and plugins["aws"] == "available"
        and plugins["database"] == "available"
    )
