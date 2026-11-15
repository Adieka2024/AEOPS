"""Stub adapters used until the real AWS/Database plugins land: always healthy."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from aeops.plugins.base import Diagnosis, ExecResult, Manifest, Proposal, VerifyResult
from aeops.plugins.registry import load_manifest


class StubAdapter:
    def __init__(self, manifest_path: Path) -> None:
        self.manifest: Manifest = load_manifest(manifest_path)

    def diagnose(self, ctx: Any, state: dict[str, Any]) -> Diagnosis:
        return Diagnosis(plugin=self.manifest.name, summary="stub: healthy", healthy=True)

    def fingerprint(self, ctx: Any, state: dict[str, Any]) -> str:
        return "stub"

    def propose(self, ctx: Any, diagnosis: Diagnosis) -> Proposal | None:
        return None

    def execute(self, ctx: Any, proposal: Proposal) -> ExecResult:
        return ExecResult(ok=False, detail="stub")

    def verify(self, ctx: Any, proposal: Proposal) -> VerifyResult:
        return VerifyResult(passed=False)

    def revert(self, ctx: Any, proposal: Proposal) -> ExecResult:
        return ExecResult(ok=False, detail="stub")
