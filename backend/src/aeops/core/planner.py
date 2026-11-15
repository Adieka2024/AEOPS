"""Planner: turn selected plugins into ordered stages."""

from __future__ import annotations

from aeops.plugins.registry import PluginRegistry


def plan_stages(selected: list[str], registry: PluginRegistry) -> list[list[str]]:
    """Default: one plugin per stage in default_order (GitHub, AWS, Database)."""
    ordered = sorted(selected, key=lambda n: registry.manifest(n).default_order)
    return [[n] for n in ordered]
