"""Engine state schema and the namespaced plugin-context reducer."""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

Mode = Literal["diagnose_only", "fix"]


def merge_plugin_context(
    left: dict[str, dict[str, Any]] | None, right: dict[str, dict[str, Any]] | None
) -> dict[str, dict[str, Any]]:
    """Merge per plugin key; a write to one plugin's key never touches another's."""
    merged: dict[str, dict[str, Any]] = {k: dict(v) for k, v in (left or {}).items()}
    for name, ctx in (right or {}).items():
        merged[name] = {**merged.get(name, {}), **ctx}
    return merged


class EngineState(TypedDict, total=False):
    thread_id: str
    user_id: int
    user_input: str
    target: dict[str, Any]
    mode: Mode
    knowledge_summary: str | None
    selected: list[str]
    missing: list[str]
    plan: list[list[str]]
    stage_index: int
    plugin_context: Annotated[dict[str, dict[str, Any]], merge_plugin_context]
    replies: Annotated[list[str], operator.add]
    findings: Annotated[list[dict[str, Any]], operator.add]  # diagnoses of earlier stages
