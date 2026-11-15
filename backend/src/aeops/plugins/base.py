"""Plugin contracts: Manifest, Proposal, results and the PluginAdapter protocol.

``build_plugin_graph`` (the shared workflow, owned by the framework) is added in P2.
"""

from __future__ import annotations

from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field


class Manifest(BaseModel):
    """What a plugin declares. Permissions: ``read:<x>`` (diagnosis), ``write:<x>`` (actions)."""

    name: str
    version: str = "0.1.0"
    description: str = ""
    keywords: list[str]
    exclude_keywords: list[str] = Field(default_factory=list)  # never selected if any matches
    required_credentials: list[str] = Field(default_factory=list)
    optional_credentials: list[str] = Field(default_factory=list)
    permissions_requested: list[str] = Field(default_factory=list)
    default_order: int = 100
    adapter: str | None = None  # "package.module:Class" or "adapter.py:Class" (trusted dirs only)


class Diagnosis(BaseModel):
    plugin: str
    summary: str
    healthy: bool = False
    evidence_ref: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class ToolSpec(BaseModel):
    """Declarative description of a tool a plugin contributes (shown in the UI and API)."""

    name: str
    description: str
    permission: str  # a read:* or write:* permission from the manifest
    mutating: bool = False


class ValidationResult(BaseModel):
    ok: bool
    detail: str = ""  # error TYPE only, never a message that could contain a secret


class Proposal(BaseModel):
    description: str
    diff_or_command: str
    reason: str
    risk_level: Literal["low", "medium", "high"]
    resources: list[str] = Field(default_factory=list)
    revert_action: dict[str, Any] | None = None
    revertible: bool = True
    permissions: list[str] = Field(default_factory=list)  # write:* needed; empty = all of them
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
