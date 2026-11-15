"""Shared plugin workflow. The approval gates are owned here, not by plugins (NFR1).

Rules (see CLAUDE.md): gate nodes only build a payload and call interrupt(); every write happens
in the *next* node, because LangGraph re-runs a node from its first line on resume.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt

from aeops.core.intent import detect_mode
from aeops.core.state import EngineState
from aeops.errors import NotApproved, ProposalRefused
from aeops.plugins.base import Diagnosis, ExecResult, PluginAdapter, Proposal, VerifyResult
from aeops.plugins.context import Runtime, ToolContext
from aeops.plugins.ledger import ActionRecord


def _decision_value(raw: Any) -> tuple[str, int]:
    if isinstance(raw, dict):
        return str(raw.get("decision", "reject")), int(raw.get("decided_by", 0))
    return str(raw), 0


def proposal_digest(proposal: dict[str, Any]) -> str:
    """Approval is bound to this exact proposal; any change voids it."""
    return hashlib.sha256(json.dumps(proposal, sort_keys=True, default=str).encode()).hexdigest()


def build_plugin_graph(
    adapter: PluginAdapter, rt: Runtime
) -> CompiledStateGraph[Any, Any, Any, Any]:
    name = adapter.manifest.name

    def pc(state: EngineState) -> dict[str, Any]:
        return dict(state.get("plugin_context", {}).get(name, {}))

    def upd(**kw: Any) -> dict[str, Any]:
        return {"plugin_context": {name: kw}}

    def ctx(state: EngineState) -> ToolContext:
        return ToolContext(
            rt,
            state["thread_id"],
            name,
            knowledge_hint=state.get("knowledge_summary"),
            target=dict(state.get("target", {})),
            findings=list(state.get("findings", [])),
        )

    def reply(text: str) -> list[str]:
        return [f"[{name}] {text}"]

    # ---- nodes -------------------------------------------------------------------------
    def preflight(state: EngineState) -> dict[str, Any]:
        blocked = None
        if not rt.registry.is_enabled(name):
            blocked = f"plugin {name} is not active"
        else:
            lacking = rt.registry.missing_permissions(name, "read")
            if lacking:
                blocked = f"plugin {name} lacks permission(s): {', '.join(lacking)}"
        if blocked:
            rt.audit.append(state["thread_id"], "plugin_blocked", {"plugin": name, "why": blocked})
            return {**upd(blocked=True), "replies": reply(blocked)}
        missing = [c for c in adapter.manifest.required_credentials if not rt.secrets.get(name, c)]
        if missing:
            rt.audit.append(
                state["thread_id"], "missing_credential", {"plugin": name, "names": missing}
            )
            rt.events.emit(
                state["thread_id"],
                "error",
                {"code": "missing_credential", "message": ", ".join(missing)},
            )
            return {
                **upd(blocked=True),
                "replies": reply(f"add credential {', '.join(missing)} for plugin {name}"),
            }
        return upd(blocked=False)

    def diagnose(state: EngineState) -> dict[str, Any]:
        c = ctx(state)
        diag = adapter.diagnose(c, dict(state))
        with_diag = {
            **state,
            "plugin_context": {
                **state.get("plugin_context", {}),
                name: {**pc(state), "diagnosis": diag.model_dump()},
            },
        }
        fp = adapter.fingerprint(c, dict(with_diag))
        rt.audit.append(state["thread_id"], "diagnosis", {"plugin": name, "healthy": diag.healthy})
        if not diag.healthy and rt.on_incident:
            rt.on_incident(state["thread_id"], name, state.get("user_input", ""), diag.summary)
        rt.events.emit(
            state["thread_id"],
            "diagnosis",
            {
                "plugin": name,
                "summary": diag.summary,
                "evidence_ref": diag.evidence_ref,
                "healthy": diag.healthy,
            },
        )
        return {**upd(diagnosis=diag.model_dump(), fingerprint=fp), "replies": reply(diag.summary)}

    def wait_followup(state: EngineState) -> dict[str, Any]:
        answer = interrupt(
            {
                "type": "followup_required",
                "plugin": name,
                "question": "Diagnosis complete. Say 'fix it' to apply a fix, or anything else to stop.",  # noqa: E501
            }
        )
        text = str(answer)
        # mode is kept per plugin: parallel plugins must not write the same global key
        return upd(followup=text, mode="fix" if detect_mode(text) == "fix" else "diagnose_only")

    def recheck(state: EngineState) -> dict[str, Any]:
        new_fp = adapter.fingerprint(ctx(state), dict(state))
        stale = new_fp != pc(state).get("fingerprint")
        out = upd(stale=stale)
        if stale:
            out["replies"] = reply("state changed since diagnosis; re-diagnosing")
        return out

    def propose(state: EngineState) -> dict[str, Any]:
        p = pc(state)
        diag = Diagnosis.model_validate(p["diagnosis"])
        try:
            proposal = adapter.propose(ctx(state), diag)
        except NotApproved:
            raise
        except ProposalRefused as exc:
            rt.audit.append(
                state["thread_id"], "proposal_refused", {"plugin": name, "reason": str(exc)}
            )
            return {
                **upd(proposal=None, action_id=None),
                "replies": reply(f"proposal refused: {exc}"),
            }
        except Exception as exc:  # LLM/tool failure: nothing executes
            rt.audit.append(
                state["thread_id"], "propose_failed", {"plugin": name, "error": type(exc).__name__}
            )
            return {
                **upd(proposal=None, action_id=None),
                "replies": reply("could not propose a fix"),
            }
        if proposal is None:
            return {**upd(proposal=None, action_id=None), "replies": reply("no change possible")}
        lacking = rt.registry.missing_permissions(name, "write", proposal.permissions or None)
        if lacking:  # a plugin without a write grant can diagnose but never propose an action
            why = f"plugin lacks permission(s): {', '.join(lacking)}"
            rt.audit.append(state["thread_id"], "proposal_refused", {"plugin": name, "reason": why})
            return {
                **upd(proposal=None, action_id=None),
                "replies": reply(f"proposal refused: {why}"),
            }
        action_id = uuid.uuid4().hex
        # Rule 2: revert_action is stored with the action, before any approval request.
        rt.ledger.save_action(
            ActionRecord(
                action_id=action_id,
                thread_id=state["thread_id"],
                plugin=name,
                description=proposal.description,
                risk_level=proposal.risk_level,
                resources=proposal.resources,
                revert_action=proposal.revert_action,
                revertible=proposal.revertible,
            )
        )
        rt.audit.append(
            state["thread_id"], "approval_required", {"plugin": name, "kind": "execute"}, action_id
        )
        dumped = proposal.model_dump()
        return upd(
            proposal=dumped,
            action_id=action_id,
            proposal_digest=proposal_digest(dumped),
            proposal_fp=adapter.fingerprint(
                ctx(state), dict(state)
            ),  # state the human is approving
            void=False,
            expires_at=(rt.clock() + timedelta(minutes=rt.approval_ttl_minutes)).isoformat(),
        )

    def _payload(state: EngineState, kind: str) -> dict[str, Any]:
        p = pc(state)
        prop = p["proposal"]
        desc = prop["description"]
        cmd = prop["diff_or_command"]
        if kind == "revert":
            desc = f"Revert: {desc}"
            cmd = str(prop.get("revert_action"))
        return {
            "type": "approval_required",
            "action_id": p["action_id"],
            "kind": kind,
            "plugin": name,
            "description": desc,
            "diff_or_command": cmd,
            "reason": prop["reason"],
            "risk_level": prop["risk_level"],
            "revertible": prop["revertible"],
            "resources": prop["resources"],
            "expires_at": p.get("expires_at") if kind == "execute" else None,
        }

    def approval_gate(state: EngineState) -> dict[str, Any]:
        decision = interrupt(_payload(state, "execute"))  # side-effect free
        return upd(execute_decision=decision)

    def revert_gate(state: EngineState) -> dict[str, Any]:
        decision = interrupt(_payload(state, "revert"))
        return upd(revert_decision=decision)

    def make_record(kind: str, key: str):  # type: ignore[no-untyped-def]
        def record(state: EngineState) -> dict[str, Any]:
            p = pc(state)
            decision, who = _decision_value(p[key])
            rt.ledger.record_decision(p["action_id"], kind, decision, who)
            rt.audit.append(
                state["thread_id"],
                f"{kind}_decision",
                {"decision": decision, "by": who},
                p["action_id"],
            )
            if kind == "execute":
                rt.ledger.set_status(
                    p["action_id"], "approved" if decision == "approve" else "rejected"
                )
            out = upd(**{f"{kind}_approved": decision == "approve"})
            if decision != "approve":
                out["replies"] = reply(f"{kind} rejected; nothing was changed")
            return out

        return record

    def execute(state: EngineState) -> dict[str, Any]:
        p = pc(state)
        c = ctx(state).approved("execute", p["action_id"])
        done = rt.ledger.get_action(p["action_id"])
        if done is not None and done.status in ("executed", "failed", "reverted"):
            return upd(exec_ok=done.status != "failed", void=False)  # never run twice on a re-run
        # Commit-time validation: the approval covers the exact proposal and the state it was
        # shown against. If either changed while the card was open, the approval is void.
        reason = None
        if proposal_digest(p["proposal"]) != p["proposal_digest"]:
            reason = "proposal_modified"
        elif rt.clock() > datetime.fromisoformat(p["expires_at"]):
            reason = "expired"
        elif not rt.registry.is_enabled(name):
            reason = "plugin_inactive"  # deactivated while the card was open
        elif rt.registry.missing_permissions(
            name, "write", (p["proposal"].get("permissions") or None)
        ):
            reason = "permission_revoked"
        else:
            try:
                if adapter.fingerprint(c, dict(state)) != p["proposal_fp"]:
                    reason = "state_changed"
            except Exception:
                reason = "recheck_failed"  # fail closed
        if reason:
            rt.ledger.set_status(p["action_id"], "voided")
            rt.audit.append(state["thread_id"], "approval_void", {"reason": reason}, p["action_id"])
            rt.events.emit(
                state["thread_id"],
                "approval_void",
                {"action_id": p["action_id"], "reason": reason},
            )
            return {
                **upd(void=True, voids=p.get("voids", 0) + 1, exec_ok=False),
                "replies": reply(f"approval void ({reason}); nothing was changed"),
            }
        proposal = Proposal.model_validate(p["proposal"])
        try:
            res = adapter.execute(c, proposal)
        except NotApproved:
            raise
        except Exception as exc:
            res = ExecResult(ok=False, detail=f"{type(exc).__name__}")
        rt.ledger.set_status(p["action_id"], "executed" if res.ok else "failed")
        rt.audit.append(state["thread_id"], "executed", {"ok": res.ok}, p["action_id"])
        rt.events.emit(
            state["thread_id"],
            "executed",
            {
                "action_id": p["action_id"],
                "ok": res.ok,
                "output_ref": res.output_ref,
                "detail": res.detail[:300],
            },
        )
        return {
            **upd(exec_ok=res.ok, void=False),
            "replies": reply(
                f"executed: {res.detail}"
                if res.ok and res.detail
                else "executed"
                if res.ok
                else f"execution failed: {res.detail}"
            ),
        }

    def verify(state: EngineState) -> dict[str, Any]:
        p = pc(state)
        proposal = Proposal.model_validate(p["proposal"])
        try:
            res = adapter.verify(ctx(state), proposal)
        except Exception as exc:  # a broken check is a failed check: offer the revert
            res = VerifyResult(passed=False, detail=f"verification error: {type(exc).__name__}")
        rt.audit.append(state["thread_id"], "verified", {"passed": res.passed}, p["action_id"])
        rt.events.emit(
            state["thread_id"],
            "verified",
            {"action_id": p["action_id"], "passed": res.passed, "detail": res.detail},
        )
        if res.passed and rt.on_verified:
            rt.on_verified(
                state["thread_id"], name, state.get("user_input", ""), proposal.description
            )
        out = upd(verified=res.passed)
        out["replies"] = reply(
            "fix verified" if res.passed else f"verification failed: {res.detail}"
        )
        return out

    def revert_prepare(state: EngineState) -> dict[str, Any]:
        p = pc(state)
        prop = p["proposal"]
        if not prop["revertible"] or prop.get("revert_action") is None:
            rt.audit.append(state["thread_id"], "not_revertible", {}, p["action_id"])
            return {
                **upd(not_revertible=True),
                "replies": reply("not_revertible: no safe undo exists"),
            }
        return upd(not_revertible=False)

    def revert(state: EngineState) -> dict[str, Any]:
        p = pc(state)
        c = ctx(state).approved("revert", p["action_id"])
        lacking = (
            [] if rt.registry.is_enabled(name) else ["plugin is not active"]
        ) or rt.registry.missing_permissions(
            name, "write", p["proposal"].get("permissions") or None
        )
        if lacking:
            rt.audit.append(
                state["thread_id"], "revert_blocked", {"why": ", ".join(lacking)}, p["action_id"]
            )
            return {
                **upd(reverted=False),
                "replies": reply(f"revert blocked: {', '.join(lacking)}"),
            }
        try:
            res = adapter.revert(c, Proposal.model_validate(p["proposal"]))
        except NotApproved:
            raise
        except Exception as exc:
            res = ExecResult(ok=False, detail=f"{type(exc).__name__}")
        if res.ok:
            rt.ledger.set_status(p["action_id"], "reverted")
        rt.audit.append(state["thread_id"], "reverted", {"ok": res.ok}, p["action_id"])
        rt.events.emit(state["thread_id"], "reverted", {"action_id": p["action_id"], "ok": res.ok})
        return {**upd(reverted=res.ok), "replies": reply("reverted" if res.ok else "revert failed")}

    # ---- edges -------------------------------------------------------------------------
    g = StateGraph(EngineState)
    for node, fn in [
        ("preflight", preflight),
        ("diagnose", diagnose),
        ("wait_followup", wait_followup),
        ("recheck", recheck),
        ("propose", propose),
        ("approval_gate", approval_gate),
        ("record_execute", make_record("execute", "execute_decision")),
        ("execute", execute),
        ("verify", verify),
        ("revert_prepare", revert_prepare),
        ("revert_gate", revert_gate),
        ("record_revert", make_record("revert", "revert_decision")),
        ("revert", revert),
    ]:
        g.add_node(node, fn)

    g.add_edge(START, "preflight")
    g.add_conditional_edges(
        "preflight",
        lambda s: "stop" if pc(s).get("blocked") else "go",
        {"stop": END, "go": "diagnose"},
    )

    def after_diagnose(s: EngineState) -> str:
        if pc(s)["diagnosis"]["healthy"]:
            return "end"
        mode = pc(s).get("mode") or s.get("mode")
        return "propose" if mode == "fix" else "wait"

    g.add_conditional_edges(
        "diagnose", after_diagnose, {"end": END, "propose": "propose", "wait": "wait_followup"}
    )
    g.add_conditional_edges(
        "wait_followup",
        lambda s: "recheck" if pc(s).get("mode") == "fix" else "end",
        {"recheck": "recheck", "end": END},
    )
    g.add_conditional_edges(
        "recheck",
        lambda s: "diagnose" if pc(s).get("stale") else "propose",
        {"diagnose": "diagnose", "propose": "propose"},
    )
    g.add_conditional_edges(
        "propose",
        lambda s: "gate" if pc(s).get("proposal") else "end",
        {"gate": "approval_gate", "end": END},
    )
    g.add_edge("approval_gate", "record_execute")
    g.add_conditional_edges(
        "record_execute",
        lambda s: "go" if pc(s).get("execute_approved") else "end",
        {"go": "execute", "end": END},
    )

    def after_execute(s: EngineState) -> str:
        p = pc(s)
        if p.get("void"):
            return "redo" if p.get("voids", 0) <= 1 else "end"
        return "verify" if p.get("exec_ok") else "revert"

    g.add_conditional_edges(
        "execute",
        after_execute,
        {"verify": "verify", "revert": "revert_prepare", "redo": "preflight", "end": END},
    )

    def after_verify(s: EngineState) -> str:
        # No automatic retry: a failed verification goes to the revert gate. A new attempt is a new
        # run that diagnoses the current state, so every revert restores the true original.
        return "end" if pc(s).get("verified") else "revert"

    g.add_conditional_edges("verify", after_verify, {"end": END, "revert": "revert_prepare"})
    g.add_conditional_edges(
        "revert_prepare",
        lambda s: "end" if pc(s).get("not_revertible") else "gate",
        {"end": END, "gate": "revert_gate"},
    )
    g.add_edge("revert_gate", "record_revert")
    g.add_conditional_edges(
        "record_revert",
        lambda s: "go" if pc(s).get("revert_approved") else "end",
        {"go": "revert", "end": END},
    )
    g.add_edge("revert", END)
    return g.compile()
