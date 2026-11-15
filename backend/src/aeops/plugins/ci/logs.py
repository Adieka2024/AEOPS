# ruff: noqa: E501
"""Parse and classify GitHub Actions logs. Logs are untrusted data: this module only reads text."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_TS = re.compile(r"^\ufeff?\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z ?", re.M)
TAIL_CHARS = 3000
MAX_LOG_BYTES = 2_000_000

# Checked in this order against the FAILED STEP's output only (not the whole log).
# (kind, patterns, can the plugin propose a source patch, advice when it cannot)
_KINDS: list[tuple[str, list[str], bool, str]] = [
    (
        "workflow",
        [r"Invalid workflow file", r"workflow is not valid"],
        False,
        "The workflow file is invalid. Fix the YAML under .github/workflows by hand (protected path).",
    ),
    (
        "timeout",
        [r"exceeded the maximum execution time", r"The operation was canceled"],
        False,
        "The job timed out. Look for a hanging test or step, or raise `timeout-minutes`.",
    ),
    (
        "permissions",
        [r"Resource not accessible by integration"],
        False,
        "The workflow token lacks a permission. Check the `permissions:` block and repository settings.",
    ),
    (
        "syntax",
        [
            r"^\s*(?:SyntaxError|IndentationError|TabError)\b",
            r"E\s+(?:SyntaxError|IndentationError)",
        ],
        True,
        "",
    ),
    ("pytest", [r"\bFAILED\b\s+\S+::", r"^=+ FAILURES =+"], True, ""),
    (
        "dependency",
        [
            r"ModuleNotFoundError",
            r"No module named",
            r"No matching distribution found",
            r"Could not find a version that satisfies",
            r"ResolutionImpossible",
        ],
        False,
        "A dependency is missing or cannot be resolved. Fix requirements/pyproject by hand (protected path).",
    ),
    ("pytest", [r"short test summary info", r"AssertionError"], True, ""),
    (
        "lint",
        [r"\bruff\b.*(?:found|error)", r"flake8", r"\bpylint\b", r"^\S+:\d+:\d+: [A-Z]\d{3}\b"],
        False,
        "A linter failed. Run the same linter locally and fix the reported lines.",
    ),
]

_STDLIB_HINTS = ("site-packages", "/lib/python", "/Lib/", "<frozen", "dist-packages")


@dataclass
class LogAnalysis:
    kind: str = "none"  # none = the log shows no failure
    fixable: bool = False
    advice: str = ""
    failed_step: str | None = None
    error_lines: list[str] = field(default_factory=list)
    tail: str = ""
    files: list[str] = field(default_factory=list)  # path candidates from the failed step


def clean(raw: str) -> str:
    return _TS.sub("", _ANSI.sub("", raw)).replace("\r\n", "\n")


def failed_segment(text: str) -> tuple[str | None, str]:
    """(step name, the failed step's output up to its first ##[error]). Empty if nothing failed."""
    lines = text.splitlines()
    err = next((i for i, ln in enumerate(lines) if ln.startswith("##[error]")), None)
    if err is None:
        return None, ""
    start, step = max(err - 200, 0), None
    for i in range(err, -1, -1):
        if lines[i].startswith("##[group]"):
            start, step = i, lines[i][len("##[group]") :].strip()
            break
    return step, "\n".join(lines[start : err + 1])


def error_lines(text: str, limit: int = 8) -> list[str]:
    out = [ln[len("##[error]") :].strip() for ln in text.splitlines() if ln.startswith("##[error]")]
    return out[:limit]


def path_candidates(text: str) -> list[str]:
    """Repo-relative .py paths mentioned in the text (flat `stats.py:7`, packages, runner paths)."""
    found: list[str] = []
    for m in re.finditer(r"[\w./\-]+\.py\b", text):
        p = m.group(0)
        if any(h in p for h in _STDLIB_HINTS):
            continue
        p = re.sub(r"^/home/runner/work/[^/]+/[^/]+/", "", p)
        p = re.sub(r"^\.{0,2}/+", "", p)
        if p and not p.startswith("/") and ".." not in p.split("/") and p not in found:
            found.append(p)
    return found


def failed_test_ids(text: str) -> set[str]:
    """`file.py::test_name` for each `FAILED path/file.py::test_name - ...` line (path-independent)."""
    ids = set()
    for m in re.finditer(r"FAILED\s+(\S+?)::(\S+)", text):
        ids.add(f"{m.group(1).replace(chr(92), '/').rsplit('/', 1)[-1]}::{m.group(2)}")
    return ids


def classify(segment: str) -> tuple[str, bool, str]:
    for name, patterns, can_fix, adv in _KINDS:
        if any(re.search(p, segment, re.I | re.M) for p in patterns):
            return name, can_fix, adv
    return "unknown", False, "Could not classify the failure; read the failing step's output."


def analyze(raw: str, conclusion: str | None = None) -> LogAnalysis:
    """Failure is decided by ##[error] or the API conclusion, never by words found in a passing log."""
    text = clean(raw)
    step, segment = failed_segment(text)
    if not segment and conclusion != "failure":
        return LogAnalysis(kind="none", tail=text[-TAIL_CHARS:])
    seg = segment or text[-4000:]
    kind, fixable, advice = classify(seg)
    return LogAnalysis(
        kind=kind,
        fixable=fixable,
        advice=advice,
        failed_step=step,
        error_lines=error_lines(text),
        tail=seg[-TAIL_CHARS:],
        files=path_candidates(seg),
    )
