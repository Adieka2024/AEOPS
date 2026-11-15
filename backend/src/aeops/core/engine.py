"""Main Engine graph: route -> (missing? respond) -> dispatch -> plugin subgraphs -> respond.

No plugin names appear here: plugin nodes are built from the registry (FR13).
"""

from __future__ import annotations

from collections.abc import Hashable
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Send

from aeops.core.intent import detect_mode
from aeops.core.planner import plan_stages
from aeops.core.router import route
from aeops.core.state import EngineState
from aeops.plugins.context import Runtime
from aeops.plugins.graph import build_plugin_graph


def plugin_node(name: str, sub: CompiledStateGraph[Any, Any, Any, Any]) -> Any:
    """Run a plugin subgraph and return ONLY its own context and replies.

    Mounting the subgraph directly would write every shared key back to the parent, which fails
    when several plugins run in parallel (LangGraph allows one write per key per step).
    """

    def node(state: EngineState) -> dict[str, Any]:
        out = sub.invoke(state)
        own = out["plugin_context"].get(name, {})
        diag = own.get("diagnosis")
        result: dict[str, Any] = {
            "plugin_context": {name: own},
            "replies": out.get("replies", []),
        }
        if diag:  # only this plugin's own finding goes back, never a copy of the others'
            result["findings"] = [
                {"plugin": name, "summary": diag["summary"][:300], "healthy": diag["healthy"]}
            ]
        return result

    return node


def build_engine(
    rt: Runtime, checkpointer: BaseCheckpointSaver[Any]
) -> CompiledStateGraph[Any, Any, Any, Any]:
    reg = rt.registry

    def knowledge(state: EngineState) -> dict[str, Any]:
        summary = rt.recall(state["user_input"]) if rt.recall else None
        if summary:
            rt.events.emit(state["thread_id"], "knowledge", {"matches": [{"summary": summary}]})
        return {"knowledge_summary": summary}

    def route_node(state: EngineState) -> dict[str, Any]:
        text = state["user_input"]
        result = route(text, reg, rt.classifier)
        mode = detect_mode(text)
        tid = state["thread_id"]
        if result.unsure:
            rt.audit.append(tid, "routed", {"unsure": True})
            return {
                "selected": [],
                "missing": [],
                "plan": [],
                "mode": mode,
                "replies": [
                    "I could not tell which plugin applies; please describe the problem more."
                ],
            }
        if result.missing:
            rt.audit.append(tid, "routed", {"missing": result.missing})
            rt.events.emit(tid, "routed", {"missing_plugins": result.missing})
            return {
                "selected": [],
                "missing": result.missing,
                "plan": [],
                "mode": mode,
                "replies": [f"please enable the {m} plugin" for m in result.missing],
            }
        target = dict(state.get("target", {}))
        plan = plan_stages(result.selected, reg, target, bool(target.get("parallel")))
        rt.audit.append(tid, "routed", {"plugins": result.selected, "plan": plan, "mode": mode})
        rt.events.emit(tid, "routed", {"plugins": result.selected, "plan": plan, "mode": mode})
        return {
            "selected": result.selected,
            "missing": [],
            "plan": plan,
            "stage_index": 0,
            "mode": mode,
        }

    def after_route(state: EngineState) -> str:
        return "dispatch" if state.get("plan") else "end"

    def dispatch(state: EngineState) -> dict[str, Any]:
        return {}

    def next_stage(state: EngineState) -> list[Send] | str:
        plan = state.get("plan", [])
        i = state.get("stage_index", 0)
        if i >= len(plan):
            return "end"
        # Each branch sees only its own plugin's context and starts with no replies, so parallel
        # branches never overwrite each other's keys or duplicate replies.
        base = {k: v for k, v in state.items() if k not in ("plugin_context", "replies")}
        pcx = state.get("plugin_context", {})
        return [
            Send(name, {**base, "plugin_context": {name: pcx.get(name, {})}, "replies": []})
            for name in plan[i]
        ]

    def advance(state: EngineState) -> dict[str, Any]:
        return {"stage_index": state.get("stage_index", 0) + 1}

    g = StateGraph(EngineState)
    g.add_node("knowledge", knowledge)
    g.add_node("route", route_node)
    g.add_node("dispatch", dispatch)
    g.add_node("advance", advance)
    g.add_edge(START, "knowledge")
    g.add_edge("knowledge", "route")
    g.add_conditional_edges("route", after_route, {"dispatch": "dispatch", "end": END})
    targets: dict[Hashable, str] = {"end": END}
    for name in reg.names():
        g.add_node(name, plugin_node(name, build_plugin_graph(reg.get(name), rt)))
        g.add_edge(name, "advance")
        targets[name] = name
    g.add_conditional_edges("dispatch", next_stage, targets)
    g.add_edge("advance", "dispatch")
    return g.compile(checkpointer=checkpointer)
