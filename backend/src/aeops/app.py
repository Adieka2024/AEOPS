"""Assembly: builds the registry and runtime shared by the CLI and the API."""

from __future__ import annotations

from pathlib import Path

from aeops.config import Settings, get_settings
from aeops.llm.client import LLMClient
from aeops.llm.router_llm import make_llm_classifier
from aeops.plugins.context import Runtime
from aeops.plugins.discovery import discover
from aeops.plugins.registry import PluginRegistry


def build_registry(
    enabled: set[str] | None = None, plugin_dirs: list[Path] | None = None
) -> PluginRegistry:
    """Discover plugins (built-in + trusted dirs). ``enabled=None`` activates all (local CLI use);
    pass a set (possibly empty) to activate only those, which is what the API does."""
    adapters, errors = discover(plugin_dirs)
    reg = PluginRegistry()
    for adapter in adapters:
        on = enabled is None or adapter.manifest.name in enabled
        reg.register(adapter, enabled=on)
    reg.errors = errors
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
        from aeops.knowledge.scrub import make_scrubber
        from aeops.knowledge.store import KnowledgeStore, default_embedder

        store = KnowledgeStore(
            path=settings.qdrant_path, embedder=default_embedder(settings.embedder)
        )
        store.scrub = make_scrubber(lambda: list(getattr(provider, "all_values", lambda: [])()))
        rt.recall, rt.on_verified, rt.on_incident = (
            store.recall,
            store.on_verified,
            store.on_incident,
        )
        rt.knowledge = store
    if rt.llm is not None:
        rt.classifier = make_llm_classifier(rt.llm.small())
    return rt
