"""SecretProvider interface: hides whether secrets come from Vault or the environment."""

from __future__ import annotations

from typing import Protocol


class SecretProvider(Protocol):
    def get(self, plugin: str, key: str) -> str | None: ...
    def put(self, plugin: str, values: dict[str, str]) -> None: ...
    def names(self, plugin: str) -> list[str]: ...
