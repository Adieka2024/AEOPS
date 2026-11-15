"""Keyword router (LLM fallback is added in P8)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from aeops.plugins.registry import PluginRegistry

Classifier = Callable[[str, list[str]], list[str]]


@dataclass
class RouteResult:
    selected: list[str] = field(default_factory=list)  # enabled plugins to run
    missing: list[str] = field(default_factory=list)  # needed but disabled
    unsure: bool = False


def route(text: str, registry: PluginRegistry, classifier: Classifier | None = None) -> RouteResult:
    matched = registry.select(text)
    if (len(matched) != 1) and classifier is not None:
        picked = [n for n in classifier(text, registry.names()) if n in registry.names()]
        if picked:
            matched = sorted(set(picked), key=registry.names().index)
    if not matched:
        return RouteResult(unsure=True)
    return RouteResult(
        selected=[n for n in matched if registry.is_enabled(n)],
        missing=[n for n in matched if not registry.is_enabled(n)],
    )
