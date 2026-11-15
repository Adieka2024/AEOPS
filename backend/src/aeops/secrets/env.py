"""In-memory / environment secret provider (tests and local dev)."""

from __future__ import annotations

import os


class EnvSecretProvider:
    persistent = False  # in-memory: values are lost on restart

    """Reads ``AEOPS_SECRET_<PLUGIN>_<KEY>`` from the environment, plus values put at runtime."""

    def __init__(self, initial: dict[str, dict[str, str]] | None = None) -> None:
        self._store: dict[str, dict[str, str]] = {p: dict(v) for p, v in (initial or {}).items()}

    @staticmethod
    def _env_key(plugin: str, key: str) -> str:
        return f"AEOPS_SECRET_{plugin}_{key}".upper()

    def get(self, plugin: str, key: str) -> str | None:
        return self._store.get(plugin, {}).get(key) or os.environ.get(self._env_key(plugin, key))

    def put(self, plugin: str, values: dict[str, str]) -> None:
        self._store.setdefault(plugin, {}).update(values)

    def names(self, plugin: str) -> list[str]:
        return sorted(self._store.get(plugin, {}))

    def all_values(self) -> list[str]:
        return [v for d in self._store.values() for v in d.values() if v]
