"""Test-only fake plugin and graph helpers. Registered in tests only (NFR2)."""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from aeops.core.engine import build_engine
from aeops.plugins.base import Diagnosis, ExecResult, Manifest, Proposal, VerifyResult
from aeops.plugins.context import ListSink, Runtime
from aeops.plugins.ledger import InMemoryAudit
from aeops.plugins.registry import PluginRegistry


class FakePlugin:
    def __init__(
        self,
        name: str = "fake",
        keywords: list[str] | None = None,
        verify_results: list[bool] | None = None,
        revertible: bool = True,
        creds: list[str] | None = None,
        healthy: bool = False,
        perms: list[str] | None = None,
    ) -> None:
        self.manifest = Manifest(
            name=name,
            keywords=keywords or ["widget"],
            required_credentials=creds or [],
            permissions_requested=perms or [],
            default_order=50,
        )
        self.verify_results = list(verify_results or [True])
        self.revertible = revertible
        self.healthy = healthy
        self.fp = "v1"
        self.executes = 0
        self.reverts = 0
        self.approved_at_call: list[bool] = []
        self.rt: Runtime | None = None

    def diagnose(self, ctx: Any, state: dict[str, Any]) -> Diagnosis:
        return Diagnosis(
            plugin=self.manifest.name, summary="widget is broken", healthy=self.healthy
        )

    def fingerprint(self, ctx: Any, state: dict[str, Any]) -> str:
        return self.fp

    def propose(self, ctx: Any, diagnosis: Diagnosis) -> Proposal | None:
        return Proposal(
            description="Replace widget",
            diff_or_command="- old\n+ new",
            reason="widget broken",
            risk_level="low",
            resources=["widget:1"],
            revert_action={"restore": "old"} if self.revertible else None,
            revertible=self.revertible,
        )

    def execute(self, ctx: Any, proposal: Proposal) -> ExecResult:
        action_id = ctx.require_approval("execute")
        assert self.rt is not None
        self.approved_at_call.append(self.rt.ledger.is_approved(action_id, "execute"))
        self.executes += 1
        return ExecResult(ok=True)

    def verify(self, ctx: Any, proposal: Proposal) -> VerifyResult:
        ok = self.verify_results.pop(0) if self.verify_results else True
        return VerifyResult(passed=ok, detail="" if ok else "still broken")

    def revert(self, ctx: Any, proposal: Proposal) -> ExecResult:
        ctx.require_approval("revert")
        self.reverts += 1
        return ExecResult(ok=True)


class Harness:
    def __init__(self, *plugins: FakePlugin, enabled: bool = True) -> None:
        self.reg = PluginRegistry()
        self.audit = InMemoryAudit()
        self.sink = ListSink()
        self.rt = Runtime(registry=self.reg, audit=self.audit, events=self.sink)
        self.plugins = plugins
        for p in plugins:
            p.rt = self.rt
            self.reg.register(p, enabled=enabled)
        self.graph = build_engine(self.rt, InMemorySaver())
        self.cfg = {"configurable": {"thread_id": "t1"}}

    def start(self, text: str) -> dict[str, Any]:
        return self.graph.invoke(
            {
                "thread_id": "t1",
                "user_id": 1,
                "user_input": text,
                "plugin_context": {},
                "replies": [],
            },
            self.cfg,
        )

    def resume(self, value: Any) -> dict[str, Any]:
        return self.graph.invoke(Command(resume=value), self.cfg)

    @staticmethod
    def pending(result: dict[str, Any]) -> dict[str, Any]:
        return result["__interrupt__"][0].value

    def approve(self, kind: str = "execute") -> dict[str, Any]:
        return self.resume({"decision": "approve", "decided_by": 1})

    def reject(self) -> dict[str, Any]:
        return self.resume({"decision": "reject", "decided_by": 1})
