"""One test per functional requirement (blueprint FR1-FR13), so the report table maps to code."""

import pytest

from aeops.core.planner import plan_stages
from aeops.knowledge.store import HashEmbedder, KnowledgeStore
from aeops.plugins.registry import PluginRegistry
from tests.helpers import FakePlugin, Harness
from tests.unit.test_routing import make_registry


def test_fr1_accepts_a_problem_in_natural_language():
    h = Harness(FakePlugin())
    r = h.start("hey, the widget thing stopped working again after lunch")
    assert h.pending(r)["type"] in ("followup_required", "approval_required")


def test_fr2_selects_plugin_or_asks_to_enable_it():
    h = Harness(FakePlugin(name="aws", keywords=["ec2"]), enabled=False)
    assert h.start("ec2 is down")["replies"] == ["please enable the aws plugin"]


def test_fr3_plans_stages_in_default_order():
    assert plan_stages(["database", "aws", "github"], make_registry()) == [
        ["github"],
        ["aws"],
        ["database"],
    ]


def test_fr4_runs_diagnosis_and_shows_it():
    h = Harness(FakePlugin())
    h.start("my widget is broken")
    assert "diagnosis" in h.sink.types()
    d = [e for e in h.sink.events if e[1] == "diagnosis"][0][2]
    assert d["summary"] == "widget is broken" and d["healthy"] is False


def test_fr5_diagnose_only_keeps_the_session_and_fix_it_resumes():
    fake = FakePlugin()
    h = Harness(fake)
    assert h.pending(h.start("my widget is broken"))["type"] == "followup_required"
    assert h.pending(h.resume("fix it"))["type"] == "approval_required"
    assert fake.executes == 0


@pytest.mark.parametrize("risk", ["low", "medium", "high"])
def test_fr6_every_action_pauses_for_approval_at_every_risk_level(risk):
    class P(FakePlugin):
        def propose(self, ctx, diagnosis):
            return super().propose(ctx, diagnosis).model_copy(update={"risk_level": risk})

    fake = P()
    h = Harness(fake)
    r = h.start("fix my widget")
    assert h.pending(r)["risk_level"] == risk and fake.executes == 0


def test_fr7_verifies_after_execution_and_failed_verify_goes_to_revert():
    fake = FakePlugin(verify_results=[False])
    h = Harness(fake)
    h.start("fix my widget")
    r = h.approve()
    assert h.pending(r)["kind"] == "revert"  # no automatic retry by design (see PROGRESS.md)
    assert "verified" in h.sink.types()


def test_fr8_revert_stored_before_execution_and_not_revertible_is_reported():
    fake = FakePlugin()
    h = Harness(fake)
    aid = h.pending(h.start("fix my widget"))["action_id"]
    assert h.rt.ledger.get_action(aid).revert_action == {"restore": "old"}
    assert fake.executes == 0
    nr = FakePlugin(verify_results=[False], revertible=False)
    h2 = Harness(nr)
    h2.start("fix my widget")
    assert any("not_revertible" in x for x in h2.approve()["replies"])


def test_fr9_credentials_are_read_from_the_vault_at_tool_call_time():
    from aeops.plugins.context import ToolContext
    from aeops.secrets.env import EnvSecretProvider

    h = Harness(FakePlugin())
    h.rt.secrets = EnvSecretProvider({"fake": {"K": "one"}})
    ctx = ToolContext(h.rt, "t", "fake")
    assert ctx.secret("K") == "one"
    h.rt.secrets.put("fake", {"K": "two"})  # rotated after the context was created
    assert ctx.secret("K") == "two"


def test_fr10_retrieves_similar_past_incidents_and_passes_a_summary_on():
    store = KnowledgeStore(embedder=HashEmbedder())
    store.upsert("widget flange gizmo broken", "fake", "replaced the widget")
    h = Harness(FakePlugin())
    h.rt.recall = store.recall
    h.start("fix my gizmo flange widget")
    assert "knowledge" in h.sink.types()
    assert h.graph.get_state(h.cfg).values["knowledge_summary"].startswith("[fake]")


def test_fr11_enable_a_plugin_and_add_its_credentials_through_the_api(make_api):
    reg = PluginRegistry()
    reg.register(FakePlugin(creds=["API_KEY"], perms=["read:x"]), enabled=False)
    api = make_api(reg)
    admin = api.login("admin", "adminpw")
    base = "/api/plugins/fake"
    assert api.c.post(f"{base}/install", headers=admin).json()["status"] == "needs_credentials"
    r = api.c.put(f"{base}/credentials", json={"API_KEY": "v-12345"}, headers=admin)
    assert r.json() == {"set": ["API_KEY"]}
    api.c.put(f"{base}/permissions", json={"granted": ["read:x"]}, headers=admin)
    api.c.post(f"{base}/validate", headers=admin)
    assert api.c.post(f"{base}/enable", headers=admin).json()["status"] == "active"


def test_fr12_history_and_audit_log_are_viewable(make_api):
    reg = PluginRegistry()
    fake = FakePlugin()
    reg.register(fake)
    api = make_api(reg)
    fake.rt = api.st.rt
    h = api.login("alice", "pw")
    tid = api.c.post("/api/sessions", json={"message": "my widget is broken"}, headers=h).json()[
        "thread_id"
    ]
    assert [s["thread_id"] for s in api.c.get("/api/sessions", headers=h).json()] == [tid]
    events = [r["event"] for r in api.c.get(f"/api/audit?thread_id={tid}", headers=h).json()]
    assert "routed" in events and "diagnosis" in events


def test_fr13_a_new_plugin_needs_no_change_to_router_logic():
    h = Harness(FakePlugin(name="brand_new", keywords=["frobnicate"]))
    assert h.pending(h.start("please frobnicate the thing"))["plugin"] == "brand_new"
