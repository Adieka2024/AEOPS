"""Plugin registry: manifests, active flags, granted permissions, tools; selects by keyword."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from aeops.plugins.base import Manifest, PluginAdapter, ToolSpec


def load_manifest(path: Path) -> Manifest:
    return Manifest.model_validate(yaml.safe_load(path.read_text()))


def _contains(text: str, keyword: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(keyword.lower())}(?![a-z0-9])", text) is not None


class PluginRegistry:
    """In-memory view of installed plugins. The API/DB lifecycle keeps it in sync (see repos.py)."""

    def __init__(self) -> None:
        self._adapters: dict[str, PluginAdapter] = {}
        self._enabled: set[str] = set()
        self._granted: dict[str, set[str]] = {}
        self.errors: dict[str, str] = {}  # plugins skipped at discovery, with the reason

    def register(
        self, adapter: PluginAdapter, *, enabled: bool = True, granted: set[str] | None = None
    ) -> None:
        """Programmatic registration is a trusted code path: unless told otherwise it grants every
        permission the plugin requests. The admin API path (lifecycle) is strict."""
        name = adapter.manifest.name
        self._adapters[name] = adapter
        self._granted[name] = (
            set(adapter.manifest.permissions_requested) if granted is None else set(granted)
        )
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

    # -- permissions (a grant limits what the framework will run, not what the credential can do)
    def granted(self, name: str) -> set[str]:
        return set(self._granted.get(name, set()))

    def set_granted(self, name: str, perms: set[str]) -> None:
        self._granted[name] = set(perms) & set(self.manifest(name).permissions_requested)

    def missing_permissions(
        self, name: str, kind: str, needed: list[str] | None = None
    ) -> list[str]:
        """Permissions of ``kind`` ("read"/"write") required but not granted."""
        req = set(self.manifest(name).permissions_requested)
        want = set(needed) if needed else {p for p in req if p.startswith(f"{kind}:")}
        return sorted(want - self._granted.get(name, set()))

    def tools(self, name: str) -> list[ToolSpec]:
        fn = getattr(self._adapters[name], "tools", None)
        return list(fn()) if fn else []

    def select(self, text: str) -> list[str]:
        """Plugins (enabled or not) whose keywords appear in text, in default order."""
        low = text.lower()
        out = []
        for n in self.names():
            m = self.manifest(n)
            if any(_contains(low, k) for k in m.exclude_keywords):
                continue
            if any(_contains(low, k) for k in m.keywords):
                out.append(n)
        return out
