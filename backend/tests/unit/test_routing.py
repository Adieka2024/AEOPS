from pathlib import Path

import pytest

from aeops.core.intent import detect_mode
from aeops.core.planner import plan_stages
from aeops.core.router import route
from aeops.core.state import merge_plugin_context
from aeops.plugins.registry import PluginRegistry
from aeops.plugins.stubs import StubAdapter

ROOT = Path(__file__).resolve().parents[2] / "src/aeops/plugins"


def make_registry(enabled=("github", "aws", "database")) -> PluginRegistry:
    reg = PluginRegistry()
    for n in ("github", "aws", "database"):
        reg.register(StubAdapter(ROOT / n / "manifest.yaml"), enabled=n in enabled)
    return reg


def test_tc1_bug_routes_to_github():
    assert route("there is a bug in my code", make_registry()).selected == ["github"]


def test_ec2_routes_to_aws():
    assert route("ec2 instance is down", make_registry()).selected == ["aws"]


def test_disabled_plugin_is_missing_not_selected():
    r = route("ec2 instance is down", make_registry(enabled=("github", "database")))
    assert r.missing == ["aws"] and r.selected == []


def test_unknown_text_is_unsure():
    assert route("hello there", make_registry()).unsure


def test_word_boundaries_dont_match_substrings():
    assert route("the latest news", make_registry()).unsure  # 'test' inside 'latest'


@pytest.mark.parametrize(
    "text,mode",
    [("fix it", "fix"), ("please repair the thing", "fix"), ("what is wrong?", "diagnose_only")],
)
def test_intent(text, mode):
    assert detect_mode(text) == mode


def test_plan_default_order_one_per_stage():
    reg = make_registry()
    assert plan_stages(["database", "github", "aws"], reg) == [["github"], ["aws"], ["database"]]


def test_reducer_keeps_other_plugins_keys():
    a = {"github": {"x": 1}}
    b = {"aws": {"y": 2}, "github": {"z": 3}}
    out = merge_plugin_context(a, b)
    assert out == {"github": {"x": 1, "z": 3}, "aws": {"y": 2}}
    assert a == {"github": {"x": 1}}


def test_router_classifier_breaks_ambiguity():
    reg = make_registry()
    r = route("query is slow and my test fails", reg, classifier=lambda t, names: ["database"])
    assert r.selected == ["database"]


def test_router_speed_under_200ms():
    import time

    reg = make_registry()
    t = time.perf_counter()
    for _ in range(100):
        route("my ec2 instance is down and the query is slow", reg)
    assert (time.perf_counter() - t) / 100 < 0.2
