"""Application settings, read from environment / .env."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_provider: str = "fake"  # fake | anthropic | openai
    llm_small_model: str = "claude-haiku-5-5"
    llm_large_model: str = "claude-sonnet-5-5"
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    jwt_secret: str = "change-me-dev-only"
    admin_username: str = "admin"
    admin_password: str = "change-me"
    database_url: str = "sqlite:///data/aeops.db"
    checkpoint_path: str = "data/checkpoints.db"
    qdrant_path: str = "data/qdrant"
    artifacts_dir: str = "artifacts"
    vault_addr: str = "http://localhost:8200"
    vault_token: str = ""
    secret_provider: str = "env"  # env | vault
    session_ttl_hours: int = 24
    app_env: str = "production"  # dev | production (production refuses default secrets)
    allowed_repo_roots: str = ""  # comma-separated; API only accepts repos under these
    secrets_file: str = "data/secrets.enc"
    secrets_key: str = ""  # Fernet key for SECRET_PROVIDER=file
    approval_ttl_minutes: int = 60
    plugin_dirs: str = ""  # comma-separated TRUSTED directories to discover extra plugins from
    bootstrap_plugins: str = (
        ""  # plugins installed+granted+activated on first start (dev convenience)
    )
    bcrypt_rounds: int = 12
    embedder: str = "auto"  # auto | fastembed | hash
    knowledge_enabled: bool = False  # experimental: recalled text enters prompts


@lru_cache
def get_settings() -> Settings:
    return Settings()
