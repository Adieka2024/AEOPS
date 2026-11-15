"""Mode detection: diagnose_only unless a fix verb is present."""

from __future__ import annotations

import re

from aeops.core.state import Mode

_FIX_VERBS = re.compile(r"\b(fix|solve|repair|apply|resolve)\b", re.IGNORECASE)


def detect_mode(text: str) -> Mode:
    return "fix" if _FIX_VERBS.search(text) else "diagnose_only"
