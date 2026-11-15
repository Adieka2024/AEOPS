"""Assembly: builds the registry and runtime shared by the CLI and the API."""

from __future__ import annotations

from pathlib import Path

from aeops.config import Settings, get_settings
from aeops.llm.client import LLMClient
from aeops.llm.router_llm import make_llm_classifier
from aeops.plugins.aws.adapter import AwsAdapter
from aeops.plugins.context import Runtime
from aeops.plugins.github.adapter import GitHubAdapter
from aeops.plugins.registry import PluginRegistry
from aeops.plugins.stubs import StubAdapter

_PLUGINS = Path(__file__).parent / "plugins"


def build_registry(enabled: set[str] | None = None) -> PluginRegistry:
    reg = PluginRegistry()
    on = enabled if enabled is not None else {"github", "aws", "database"}
    reg.register(GitHubAdapter(), enabled="github" in on)
    reg.register(AwsAdapter(), enabled="aws" in on)
    reg.register(StubAdapter(_PLUGINS / "database" / "manifest.yaml"), enabled="database" in on)
    return reg


def build_runtime(
    settings: Settings | None = None, registry: PluginRegistry | None = None
) -> Runtime:
    s = settings or get_settings()
    rt = Runtime(
        registry=registry or build_registry(),
        artifacts_dir=Path(s.artifacts_dir),
        llm=LLMClient(s),
    )
    return wire_services(rt, s)


def wire_services(rt: Runtime, settings: Settings) -> Runtime:
    """Attach secrets, log masking, the knowledge store and the small-tier router classifier."""
    from aeops.secrets.factory import build_secret_provider
    from aeops.secrets.masking import install_log_masking

    rt.secrets = build_secret_provider(settings)
    provider = rt.secrets
    install_log_masking(lambda: list(getattr(provider, "all_values", lambda: [])()))
    if settings.knowledge_enabled:
        from aeops.knowledge.store import KnowledgeStore, default_embedder

        store = KnowledgeStore(
            path=settings.qdrant_path, embedder=default_embedder(settings.embedder)
        )
        rt.recall, rt.on_verified = store.recall, store.on_verified
        rt.knowledge = store
    if rt.llm is not None:
        rt.classifier = make_llm_classifier(rt.llm.small())
    return rt
