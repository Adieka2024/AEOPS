"""Tiered LLM access. Small tier: routing and summaries. Large tier: diagnose and propose."""

from __future__ import annotations

from typing import Any, Protocol

from aeops.config import Settings, get_settings
from aeops.llm.fake import FakeChat


class Chat(Protocol):
    def complete(self, prompt: str) -> str: ...


class LangChainChat:
    def __init__(self, model: Any) -> None:
        self._model = model
        self.input_tokens = 0
        self.output_tokens = 0

    def complete(self, prompt: str) -> str:
        msg = self._model.invoke(prompt)
        usage = getattr(msg, "usage_metadata", None) or {}
        self.input_tokens += int(usage.get("input_tokens", 0))
        self.output_tokens += int(usage.get("output_tokens", 0))
        content = msg.content
        return content if isinstance(content, str) else "".join(str(c) for c in content)


class LLMClient:
    def __init__(self, settings: Settings | None = None) -> None:
        self.s = settings or get_settings()
        self._cache: dict[str, Chat] = {}

    def _build(self, model_name: str, tier: str) -> Chat:
        p = self.s.llm_provider
        if p == "anthropic" and self.s.anthropic_api_key:
            from langchain_anthropic import ChatAnthropic  # type: ignore[import-not-found]

            return LangChainChat(
                ChatAnthropic(model=model_name, api_key=self.s.anthropic_api_key, timeout=60)
            )
        if p == "openai" and self.s.openai_api_key:
            from langchain_openai import ChatOpenAI  # type: ignore[import-not-found]

            return LangChainChat(
                ChatOpenAI(model=model_name, api_key=self.s.openai_api_key, timeout=60)
            )
        return FakeChat(tier)  # no key: offline fake

    def small(self) -> Chat:
        return self._cache.setdefault("small", self._build(self.s.llm_small_model, "small"))

    def large(self) -> Chat:
        return self._cache.setdefault("large", self._build(self.s.llm_large_model, "large"))

    def token_usage(self) -> dict[str, int]:
        out = {"input": 0, "output": 0}
        for c in self._cache.values():
            out["input"] += getattr(c, "input_tokens", 0)
            out["output"] += getattr(c, "output_tokens", 0)
        return out
