"""Encrypted-at-rest local secret store (Fernet), a persistent option without Vault."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from cryptography.fernet import Fernet


class EncryptedFileSecretProvider:
    persistent = True

    def __init__(self, path: str, key: str) -> None:
        if not key:
            raise ValueError("SECRETS_KEY is required for SECRET_PROVIDER=file (Fernet key)")
        self._path = Path(path)
        self._fernet = Fernet(key.encode())
        self._lock = threading.Lock()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._seen: set[str] = set()
        if self._path.exists():
            self._seen = {v for d in self._load().values() for v in d.values() if v}

    def _load(self) -> dict[str, dict[str, str]]:
        if not self._path.exists():
            return {}
        data: dict[str, dict[str, str]] = json.loads(self._fernet.decrypt(self._path.read_bytes()))
        return data

    def _save(self, data: dict[str, dict[str, str]]) -> None:
        tmp = self._path.with_suffix(".tmp")
        tmp.write_bytes(self._fernet.encrypt(json.dumps(data).encode()))
        os.chmod(tmp, 0o600)
        tmp.replace(self._path)

    def get(self, plugin: str, key: str) -> str | None:
        with self._lock:
            return self._load().get(plugin, {}).get(key) or None

    def put(self, plugin: str, values: dict[str, str]) -> None:
        with self._lock:
            data = self._load()
            data.setdefault(plugin, {}).update(values)
            self._save(data)
            self._seen.update(v for v in values.values() if v)

    def names(self, plugin: str) -> list[str]:
        with self._lock:
            return sorted(self._load().get(plugin, {}))

    def all_values(self) -> list[str]:
        with self._lock:  # in-memory: called for every log record, must not touch the disk
            return list(self._seen)
