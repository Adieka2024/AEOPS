"""Plugin registry: loads manifests, tracks enabled flags, selects by keyword."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from aeops.plugins.base import Manifest, PluginAdapter


def load_manifest(path: Path) -> Manifest:
    return Manifest.model_validate(yaml.safe_load(path.read_text()))


def _contains(text: str, keyword: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(keyword.lower())}(?![a-z0-9])", text) is not None


class PluginRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, PluginAdapter] = {}
        self._enabled: set[str] = set()

    def register(self, adapter: PluginAdapter, *, enabled: bool = True) -> None:
        name = adapter.manifest.name
        self._adapters[name] = adapter
        if enabled:
            self._enabled.add(name)

    def get(self, name: str) -> PluginAdapter:
        return self._adapters[name]

    def names(self) -> list[str]:
        return sorted(self._adapters, key=lambda n: self._adapters[n].manifest.default_order)

    def manifest(self, name: str) -> Manifest:
        return self._adapters[name].manifest

    def is_enabled(self, name: str) -> bool:
        return name in self._enabled

    def enable(self, name: str) -> None:
        if name not in self._adapters:
            raise KeyError(name)
        self._enabled.add(name)

    def disable(self, name: str) -> None:
        self._enabled.discard(name)

    def enabled_names(self) -> list[str]:
        return [n for n in self.names() if n in self._enabled]

    def select(self, text: str) -> list[str]:
        """Plugins (enabled or not) whose keywords appear in text, in default order."""
        low = text.lower()
        return [
            n for n in self.names() if any(_contains(low, k) for k in self.manifest(n).keywords)
        ]
