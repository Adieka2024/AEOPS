"""Planner: turn selected plugins into ordered stages, serialising plugins that share a resource."""

from __future__ import annotations

from typing import Any

from aeops.plugins.registry import PluginRegistry


def _resources(registry: PluginRegistry, name: str, target: dict[str, Any]) -> set[str]:
    fn = getattr(registry.get(name), "resources", None)
    return set(fn(target)) if fn else {f"plugin:{name}"}


def plan_stages(
    selected: list[str],
    registry: PluginRegistry,
    target: dict[str, Any] | None = None,
    parallel: bool = False,
) -> list[list[str]]:
    """Default: one plugin per stage in default_order (GitHub, AWS, Database).

    With ``parallel`` the plugins of a stage run concurrently, so a plugin joins the earliest stage
    after every plugin it shares a resource with (resource lock); independent plugins share a stage.
    """
    ordered = sorted(selected, key=lambda n: registry.manifest(n).default_order)
    if not parallel:
        return [[n] for n in ordered]
    target = target or {}
    stages: list[list[str]] = []
    held: list[set[str]] = []  # resources locked by each stage
    for name in ordered:
        res = _resources(registry, name, target)
        place = 0
        for i, locked in enumerate(held):
            if res & locked:
                place = i + 1
        if place == len(stages):
            stages.append([name])
            held.append(set(res))
        else:
            stages[place].append(name)
            held[place] |= res
    return stages
