"""Mode detection: diagnose_only unless a fix verb is present and not negated."""

from __future__ import annotations

import re

from aeops.core.state import Mode

_FIX_VERBS = re.compile(r"\b(fix|solve|repair|apply|resolve)\b", re.IGNORECASE)
_NEGATED = re.compile(
    r"(\b(don'?t|do not|dont|never|without|no need to|not to)\b(\s+\w+){0,2}\s+"
    r"(fix|solve|repair|apply|resolve)\b)"
    r"|(\b(just|only)\s+(diagnos\w*|investigat\w*|look|check|analy[sz]\w*|tell me)\b)"
    r"|(\bdiagnos\w*\s+only\b)",
    re.IGNORECASE,
)


def detect_mode(text: str) -> Mode:
    if _NEGATED.search(text):
        return "diagnose_only"
    return "fix" if _FIX_VERBS.search(text) else "diagnose_only"
