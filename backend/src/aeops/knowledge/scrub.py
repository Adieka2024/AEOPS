"""Remove secrets from text before it is stored permanently (knowledge records)."""

from __future__ import annotations

import re
from collections.abc import Callable

_PATTERNS = [
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)"),
    re.compile(r"(?i)\b(api[_-]?key|secret|password|passwd|token|dsn)\s*[:=]\s*\S+"),
    re.compile(r"postgres(?:ql)?://\S+:\S+@\S+"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{12,}"),
]
MAX_CHARS = 600


def make_scrubber(known_values: Callable[[], list[str]] | None = None) -> Callable[[str], str]:
    def scrub(text: str) -> str:
        out = text
        for v in known_values() if known_values else []:
            if v and len(v) >= 4:
                out = out.replace(v, "[secret]")
        for p in _PATTERNS:
            out = p.sub("[secret]", out)
        return out[:MAX_CHARS]

    return scrub
