from aeops.core.router import route
from aeops.knowledge.store import HashEmbedder, KnowledgeStore
from aeops.llm.client import LLMClient
from aeops.llm.fake import FakeChat
from aeops.llm.router_llm import make_llm_classifier
from tests.helpers import FakePlugin, Harness
from tests.unit.test_routing import make_registry


def test_reworded_problem_retrieves_stored_fix_and_unrelated_does_not():
    store = KnowledgeStore(embedder=HashEmbedder())
    store.upsert(
        "average function returns wrong value in stats", "github", "removed the +1 divisor"
    )
    hits = store.search("stats average gives wrong value")
    assert hits and "removed the +1 divisor" in hits[0]["summary"]
    assert store.search("ec2 instance cannot reach the internet") == []
    assert len(store.search("average wrong stats", top=3)) <= 3


def test_verified_fix_is_stored_then_recalled_but_still_gated():
    store = KnowledgeStore(embedder=HashEmbedder())
    fake = FakePlugin()
    h = Harness(fake)
    h.rt.recall, h.rt.on_verified = store.recall, store.on_verified
    h.start("fix my widget gizmo flange")
    h.approve()  # verified -> upserted
    assert fake.executes == 1

    fake2 = FakePlugin()
    h2 = Harness(fake2)
    h2.rt.recall, h2.rt.on_verified = store.recall, store.on_verified
    h2.cfg = {"configurable": {"thread_id": "t2"}}
    r = h2.graph.invoke(
        {
            "thread_id": "t2",
            "user_id": 1,
            "user_input": "widget flange gizmo is broken",
            "plugin_context": {},
            "replies": [],
        },
        h2.cfg,
    )
    assert "knowledge" in h2.sink.types()
    assert r["__interrupt__"][0].value["type"] in ("followup_required", "approval_required")
    assert fake2.executes == 0  # a recalled fix is a suggestion: nothing runs without approval


def test_small_tier_used_for_routing_and_unsure_keeps_keyword_order():
    llm = LLMClient()
    classifier = make_llm_classifier(llm.small())
    reg = make_registry()
    r = route("my query is slow and my test fails", reg, classifier=classifier)
    assert isinstance(llm.small(), FakeChat) and llm.small().calls == 1
    assert llm.large().calls == 0
    assert r.selected == ["github", "database"]  # unsure -> keyword matches in default order


def test_classifier_rejects_unknown_plugin_names():
    class Bad:
        def complete(self, prompt):
            return '["github", "rm -rf", "nonexistent"]'

    assert make_llm_classifier(Bad())("x", ["github", "aws"]) == ["github"]


def test_token_usage_is_tracked():
    llm = LLMClient()
    assert llm.token_usage() == {"input": 0, "output": 0}
