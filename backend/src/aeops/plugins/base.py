"""Plugin contracts: Manifest, Proposal, results and the PluginAdapter protocol.

``build_plugin_graph`` (the shared workflow, owned by the framework) is added in P2.
"""

from __future__ import annotations

from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field


class Manifest(BaseModel):
    name: str
    version: str = "0.1.0"
    keywords: list[str]
    required_credentials: list[str] = Field(default_factory=list)
    permissions_requested: list[str] = Field(default_factory=list)
    default_order: int = 100
    max_verify_retries: int = 1


class Diagnosis(BaseModel):
    plugin: str
    summary: str
    healthy: bool = False
    evidence_ref: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class Proposal(BaseModel):
    description: str
    diff_or_command: str
    reason: str
    risk_level: Literal["low", "medium", "high"]
    resources: list[str] = Field(default_factory=list)
    revert_action: dict[str, Any] | None = None
    revertible: bool = True
    payload: dict[str, Any] = Field(default_factory=dict)


class ExecResult(BaseModel):
    ok: bool
    detail: str = ""
    output_ref: str | None = None


class VerifyResult(BaseModel):
    passed: bool
    detail: str = ""


@runtime_checkable
class PluginAdapter(Protocol):
    manifest: Manifest

    def diagnose(self, ctx: Any, state: dict[str, Any]) -> Diagnosis: ...
    def fingerprint(self, ctx: Any, state: dict[str, Any]) -> str: ...
    def propose(self, ctx: Any, diagnosis: Diagnosis) -> Proposal | None: ...
    def execute(self, ctx: Any, proposal: Proposal) -> ExecResult: ...
    def verify(self, ctx: Any, proposal: Proposal) -> VerifyResult: ...
    def revert(self, ctx: Any, proposal: Proposal) -> ExecResult: ...
