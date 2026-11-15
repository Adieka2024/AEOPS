"""Pre-approval guardrails for patches: refuse before a human is even asked."""

from __future__ import annotations

import fnmatch
import re
from pathlib import PurePosixPath

from aeops.errors import ProposalRefused
from aeops.plugins.github.tools import is_helper

MAX_CHANGED_LINES = 80
PROTECTED = [
    ".github/*",
    "*.lock",
    "requirements*.txt",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "Dockerfile*",
    ".env*",
    "*.pem",
    "package.json",
]
SECRET_PATTERNS = [
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*['\"][^'\"\s]{8,}['\"]"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
]


def check_patch(target: str, diff: str, max_lines: int = MAX_CHANGED_LINES) -> None:
    name = PurePosixPath(target)
    if is_helper(target):
        raise ProposalRefused(f"{target} is a test or helper file; fixes must change source code")
    if any(fnmatch.fnmatch(target, g) or fnmatch.fnmatch(name.name, g) for g in PROTECTED):
        raise ProposalRefused(f"{target} is a protected path")
    changed = [
        ln for ln in diff.splitlines() if ln[:1] in "+-" and not ln.startswith(("+++", "---"))
    ]
    if len(changed) > max_lines:
        raise ProposalRefused(f"patch changes {len(changed)} lines; limit is {max_lines}")
    for ln in changed:
        if ln.startswith("+") and any(p.search(ln) for p in SECRET_PATTERNS):
            raise ProposalRefused("patch appears to add a secret; refused")
