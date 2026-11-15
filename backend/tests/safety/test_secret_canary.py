"""NFR3: canary secret never appears in prompts, logs, checkpoints, audit, events, API output."""

import logging
from typing import Any

from aeops.plugins.base import Diagnosis, ExecResult, Proposal
from aeops.plugins.registry import PluginRegistry
from aeops.secrets.vault import VaultSecretProvider
from tests.helpers import FakePlugin

CANARY = "CANARY-9f3b7c1e-do-not-leak"


class CanaryPlugin(FakePlugin):
    """Uses its secret inside tools, logs it carelessly, and raises with it in the message."""

    def __init__(self) -> None:
        super().__init__(name="canary", keywords=["widget"], creds=["API_KEY"])

    def diagnose(self, ctx: Any, state: dict[str, Any]) -> Diagnosis:
        key = ctx.secret("API_KEY")
        logging.getLogger("canary").warning("calling service with key %s", key)  # careless log
        ctx.llm.large().complete(f"diagnose: {state['user_input']}")  # prompt built from state only
        return Diagnosis(plugin="canary", summary="widget is broken", healthy=False)

    def execute(self, ctx: Any, proposal: Proposal) -> ExecResult:
        key = ctx.secret("API_KEY")
        ctx.require_approval("execute")
        raise RuntimeError(f"auth failed for key {key}")


def test_canary_never_leaks(make_api, caplog, tmp_path):
    caplog.set_level(logging.DEBUG)
    reg = PluginRegistry()
    reg.register(CanaryPlugin())
    api = make_api(reg)
    admin, alice = api.login("admin", "adminpw"), api.login("alice", "pw")
    responses: list[str] = []

    def rec(r):
        responses.append(r.text)
        return r

    rec(api.c.put("/api/plugins/canary/credentials", json={"API_KEY": CANARY}, headers=admin))
    rec(api.c.get("/api/plugins", headers=admin))
    tid = rec(api.c.post("/api/sessions", json={"message": "fix my widget"}, headers=alice)).json()[
        "thread_id"
    ]
    card = rec(api.c.get(f"/api/sessions/{tid}", headers=alice)).json()["pending_interrupt"]
    rec(
        api.c.post(
            f"/api/sessions/{tid}/decisions",
            json={"action_id": card["action_id"], "kind": "execute", "decision": "approve"},
            headers=alice,
        )
    )
    rec(api.c.get(f"/api/sessions/{tid}", headers=alice))
    rec(api.c.get(f"/api/audit?thread_id={tid}", headers=alice))

    assert any(
        "calling service with key" in r.getMessage() for r in caplog.records
    )  # log was emitted
    haystacks = {
        "responses": "\n".join(responses),
        "events": str(api.st.hub.history(tid)),
        "audit": str(api.st.audit.rows(tid)),
        "logs": caplog.text + "\n".join(r.getMessage() for r in caplog.records),
        "prompts": "\n".join(api.st.rt.llm.large().prompts),
    }
    for name, text in haystacks.items():
        assert CANARY not in text, f"canary leaked into {name}"
    for f in tmp_path.rglob("*"):  # checkpoints, app db, artifacts
        if f.is_file():
            assert CANARY.encode() not in f.read_bytes(), f"canary leaked into {f.name}"


class FakeKV:
    def __init__(self):
        self.store: dict[str, dict[str, str]] = {}

    def create_or_update_secret(self, path, secret, mount_point):
        self.store[path] = secret

    def read_secret_version(self, path, mount_point, raise_on_deleted_version):
        if path not in self.store:
            raise KeyError(path)
        return {"data": {"data": self.store[path]}}

    def list_secrets(self, path, mount_point):
        keys = [p.rsplit("/", 1)[1] for p in self.store if p.startswith(path + "/")]
        return {"data": {"keys": keys}}


class FakeVaultClient:
    class secrets:  # noqa: N801
        kv = type("kv", (), {})()

    def __init__(self):
        self.kv = FakeKV()
        self.secrets = type("s", (), {"kv": type("k", (), {"v2": self.kv})()})()


def test_vault_provider_paths_and_names_only():
    client = FakeVaultClient()
    v = VaultSecretProvider("http://x", "t", client=client)
    v.put("aws", {"AWS_ACCESS_KEY_ID": "AKIA-test-value"})
    assert "aeops/plugins/aws/AWS_ACCESS_KEY_ID" in client.kv.store
    assert v.get("aws", "AWS_ACCESS_KEY_ID") == "AKIA-test-value"
    assert v.get("aws", "missing") is None
    assert v.names("aws") == ["AWS_ACCESS_KEY_ID"]
    assert "AKIA-test-value" in v.all_values()  # so the log filter can mask it


def test_log_masking_replaces_known_values(caplog):
    from aeops.secrets.masking import install_log_masking

    install_log_masking(lambda: ["super-secret-value"])
    caplog.set_level(logging.INFO)
    logging.getLogger("x").info("token=%s done", "super-secret-value")
    assert "super-secret-value" not in caplog.text and "token=*** done" in caplog.text
