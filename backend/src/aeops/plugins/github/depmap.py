"""Import graph of a repository: which files import which. Read by the patch prompt."""

from __future__ import annotations

from pathlib import Path

from aeops.plugins.github import tools


def build_dependency_map(repo: Path) -> dict[str, list[str]]:
    """file -> repo files it imports (dotted, relative, package and src layouts)."""
    files = tools._py_files(repo)
    return {f: sorted(tools._import_paths(repo, f, files) - {f}) for f in files}


def dependents(mapping: dict[str, list[str]], target: str, limit: int = 8) -> list[str]:
    """Files that import ``target``."""
    return sorted(f for f, deps in mapping.items() if target in deps)[:limit]
