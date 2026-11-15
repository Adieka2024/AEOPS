"""Assembly: builds the registry and runtime shared by the CLI and the API."""

from __future__ import annotations

from pathlib import Path

from aeops.config import Settings, get_settings
from aeops.llm.client import LLMClient
from aeops.plugins.context import Runtime
from aeops.plugins.github.adapter import GitHubAdapter
from aeops.plugins.registry import PluginRegistry
from aeops.plugins.stubs import StubAdapter

_PLUGINS = Path(__file__).parent / "plugins"


def build_registry(enabled: set[str] | None = None) -> PluginRegistry:
    reg = PluginRegistry()
    on = enabled if enabled is not None else {"github", "aws", "database"}
    reg.register(GitHubAdapter(), enabled="github" in on)
    for name in ("aws", "database"):
        reg.register(StubAdapter(_PLUGINS / name / "manifest.yaml"), enabled=name in on)
    return reg


def build_runtime(
    settings: Settings | None = None, registry: PluginRegistry | None = None
) -> Runtime:
    s = settings or get_settings()
    return Runtime(
        registry=registry or build_registry(),
        artifacts_dir=Path(s.artifacts_dir),
        llm=LLMClient(s),
    )
