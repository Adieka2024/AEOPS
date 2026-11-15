"""HashiCorp Vault KV v2 provider (path aeops/plugins/<plugin>/<key>), read at call time."""

from __future__ import annotations

import threading
from typing import Any


class VaultSecretProvider:
    def __init__(self, addr: str, token: str, client: Any = None, mount: str = "secret") -> None:
        if client is None:
            import hvac

            client = hvac.Client(url=addr, token=token)
        self._kv = client.secrets.kv.v2
        self._mount = mount
        self._seen: set[str] = set()  # values handed out, so the log filter can mask them
        self._lock = threading.Lock()

    @staticmethod
    def _path(plugin: str, key: str) -> str:
        return f"aeops/plugins/{plugin}/{key}"

    def get(self, plugin: str, key: str) -> str | None:
        try:
            resp = self._kv.read_secret_version(
                path=self._path(plugin, key), mount_point=self._mount, raise_on_deleted_version=True
            )
        except Exception:
            return None
        value = resp["data"]["data"].get("value")
        if value:
            with self._lock:
                self._seen.add(value)
        return value or None

    def put(self, plugin: str, values: dict[str, str]) -> None:
        for key, value in values.items():
            self._kv.create_or_update_secret(
                path=self._path(plugin, key), secret={"value": value}, mount_point=self._mount
            )
            with self._lock:
                self._seen.add(value)

    def names(self, plugin: str) -> list[str]:
        try:
            resp = self._kv.list_secrets(path=f"aeops/plugins/{plugin}", mount_point=self._mount)
        except Exception:
            return []
        return sorted(resp["data"]["keys"])

    def all_values(self) -> list[str]:
        with self._lock:
            return list(self._seen)
