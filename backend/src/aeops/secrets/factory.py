from __future__ import annotations

from aeops.config import Settings
from aeops.secrets.env import EnvSecretProvider
from aeops.secrets.provider import SecretProvider


def build_secret_provider(settings: Settings) -> SecretProvider:
    if settings.secret_provider == "vault":
        from aeops.secrets.vault import VaultSecretProvider

        return VaultSecretProvider(settings.vault_addr, settings.vault_token)
    return EnvSecretProvider()
