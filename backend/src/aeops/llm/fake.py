"""Offline fake LLM. Knows one canned patch: the demo repo's planted average() bug."""

from __future__ import annotations

import json
import re

_BEGIN = "<<<FILE_CONTENT"
_END = "FILE_CONTENT>>>"


class FakeChat:
    def __init__(self, tier: str = "large") -> None:
        self.tier = tier
        self.calls = 0
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> str:
        self.calls += 1
        self.prompts.append(prompt)
        if "Choose which plugins" in prompt:
            return "[]"  # fake classifier is always unsure
        m = re.search(rf"FILE: (\S+)\n{_BEGIN}\n(.*?)\n{_END}", prompt, re.S)
        if not m:
            return json.dumps({"file": "", "content": "", "explanation": "no file given"})
        path, content = m.group(1), m.group(2)
        fixed = content.replace("/ (len(items) + 1)", "/ len(items)")
        return json.dumps(
            {"file": path, "content": fixed, "explanation": "average divided by len(items) + 1"}
        )
