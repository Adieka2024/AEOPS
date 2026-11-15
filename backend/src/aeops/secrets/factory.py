from __future__ import annotations

from aeops.config import Settings
from aeops.secrets.env import EnvSecretProvider
from aeops.secrets.provider import SecretProvider


def build_secret_provider(settings: Settings) -> SecretProvider:
    if settings.secret_provider == "vault":
        from aeops.secrets.vault import VaultSecretProvider

        return VaultSecretProvider(settings.vault_addr, settings.vault_token)
    if settings.secret_provider == "file":
        from aeops.secrets.file import EncryptedFileSecretProvider

        return EncryptedFileSecretProvider(settings.secrets_file, settings.secrets_key)
    return EnvSecretProvider()
