"""Parallel stages: independent plugins run together, plugins sharing a resource are serialised."""

from langgraph.types import Command

from aeops.core.planner import plan_stages
from aeops.plugins.registry import PluginRegistry
from tests.helpers import FakePlugin, Harness
from tests.unit.test_routing import make_registry


class Res(FakePlugin):
    def __init__(self, name, keyword, resource):
        super().__init__(name=name, keywords=[keyword])
        self._res = resource
        self.manifest.default_order = {"alpha": 1, "beta": 2}.get(name, 3)

    def resources(self, target):
        return [self._res]


def two(res_a="a", res_b="b"):
    a, b = Res("alpha", "alpha", res_a), Res("beta", "beta", res_b)
    h = Harness(a, b)
    return h, a, b


def start(h, parallel=True):
    return h.graph.invoke(
        {
            "thread_id": "t1",
            "user_id": 1,
            "user_input": "alpha and beta are broken, fix both",
            "target": {"parallel": parallel},
            "plugin_context": {},
            "replies": [],
        },
        h.cfg,
    )


def decide(h, r, plugin, decision):
    itr = next(i for i in r["__interrupt__"] if i.value["plugin"] == plugin)
    return h.graph.invoke(Command(resume={itr.id: {"decision": decision, "decided_by": 1}}), h.cfg)


def test_planner_groups_independent_plugins_and_serialises_shared_resources():
    reg = PluginRegistry()
    for p in (Res("alpha", "alpha", "x"), Res("beta", "beta", "y")):
        reg.register(p)
    assert plan_stages(["alpha", "beta"], reg, {}, parallel=True) == [["alpha", "beta"]]
    reg2 = PluginRegistry()
    for p in (Res("alpha", "alpha", "same"), Res("beta", "beta", "same")):
        reg2.register(p)
    assert plan_stages(["alpha", "beta"], reg2, {}, parallel=True) == [["alpha"], ["beta"]]
    assert plan_stages(["beta", "alpha"], reg, {}, parallel=False) == [["alpha"], ["beta"]]
    assert plan_stages(["github", "aws", "database"], make_registry(), {}, True)  # real adapters


def test_independent_plugins_ask_for_approval_at_the_same_time():
    h, a, b = two()
    r = start(h)
    cards = {i.value["plugin"]: i.value for i in r["__interrupt__"]}
    assert set(cards) == {"alpha", "beta"} and a.executes == b.executes == 0
    r = decide(h, r, "beta", "approve")  # answer out of order
    assert (a.executes, b.executes) == (0, 1)
    assert [i.value["plugin"] for i in r["__interrupt__"]] == ["alpha"]
    r = decide(h, r, "alpha", "approve")
    assert (a.executes, b.executes) == (1, 1) and "__interrupt__" not in r


def test_parallel_state_is_not_mixed_up_and_replies_are_not_duplicated():
    h, a, b = two()
    r = start(h)
    r = decide(h, r, "alpha", "approve")
    r = decide(h, r, "beta", "approve")
    pcx = h.graph.get_state(h.cfg).values["plugin_context"]
    assert pcx["alpha"]["proposal"] and pcx["beta"]["proposal"]
    assert pcx["alpha"]["action_id"] != pcx["beta"]["action_id"]
    replies = r["replies"]
    assert len(replies) == len(set(replies))
    assert sum("fix verified" in x for x in replies) == 2


def test_one_approved_one_rejected_in_parallel():
    h, a, b = two()
    r = start(h)
    r = decide(h, r, "alpha", "reject")
    decide(h, r, "beta", "approve")
    assert (a.executes, b.executes) == (0, 1)


def test_plugins_sharing_a_resource_never_run_at_the_same_time():
    h, a, b = two("shared", "shared")
    r = start(h)
    assert [i.value["plugin"] for i in r["__interrupt__"]] == ["alpha"]  # beta is locked out
    r = decide(h, r, "alpha", "approve")
    assert [i.value["plugin"] for i in r["__interrupt__"]] == ["beta"]  # runs after alpha finished
    assert (a.executes, b.executes) == (1, 0)
    decide(h, r, "beta", "approve")
    assert (a.executes, b.executes) == (1, 1)


def test_without_the_parallel_flag_stages_stay_sequential():
    h, a, b = two()
    r = start(h, parallel=False)
    assert len(r["__interrupt__"]) == 1


def test_a_stale_approval_in_one_parallel_branch_voids_only_that_branch():
    h, a, b = two()
    r = start(h)
    a.fp = "changed"
    r = decide(h, r, "alpha", "approve")
    assert a.executes == 0 and "approval_void" in h.audit.events()
    r = decide(h, r, "beta", "approve")
    assert b.executes == 1
