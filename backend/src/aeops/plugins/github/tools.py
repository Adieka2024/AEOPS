"""GitHub plugin tools: temp workspace, pytest runner, target-file chooser, fingerprint."""

from __future__ import annotations

import ast
import fnmatch
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from aeops.plugins.github.sandbox import wrap_command

TAIL_CHARS = 3000
_SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache"}


def _py_files(root: Path) -> list[str]:
    out = []
    for p in root.rglob("*.py"):
        rel = p.relative_to(root)
        if not any(part in _SKIP_DIRS for part in rel.parts):
            out.append(rel.as_posix())
    return sorted(out)


def is_helper(rel: str) -> bool:
    name = Path(rel).name
    return (
        name in {"conftest.py", "setup.py", "__init__.py"}
        or name.startswith("test_")
        or name.endswith("_test.py")
    )


_SKIP_NAMES = {".git", "__pycache__", ".pytest_cache", ".venv", "venv", "node_modules"}
_SECRET_GLOBS = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "id_rsa*",
    "id_ed25519*",
    "*.p12",
    "*.pfx",
    "credentials*",
    ".netrc",
    ".npmrc",
    ".pypirc",
)


def _ignore(directory: str, names: list[str]) -> list[str]:
    """Never copy symlinks (their targets may be outside the repo), secrets or build junk."""
    skip = []
    for n in names:
        p = Path(directory) / n
        secret = any(fnmatch.fnmatch(n, g) for g in _SECRET_GLOBS) and not n.endswith(".py")
        if n in _SKIP_NAMES or p.is_symlink() or secret:  # .py files (credentials.py) are source
            skip.append(n)
    return skip


def make_workspace(repo: Path, dest: Path) -> Path:
    """Throwaway copy of the repo; the user's checkout is never edited.

    The copy leaves out symlinks, `.env`-style files and keys: the workspace is readable by the
    sandboxed test run and its output can reach the model prompt.
    """
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(repo, dest, ignore=_ignore, symlinks=True)
    return dest


def run_pytest(workspace: Path, save_to: Path | None = None) -> tuple[int, str]:
    """Run pytest; return (exit_code, last 3000 chars). Full output goes to ``save_to``."""
    try:
        cmd, env = wrap_command(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "--no-header",
                # never inherit configuration from a parent directory (the app's own pyproject)
                "-c",
                "/dev/null",
                "--rootdir",
                str(workspace.resolve()),
                "--confcutdir",
                str(workspace.resolve()),
            ],
            workspace.resolve(),
        )
        proc = subprocess.run(
            cmd, cwd=workspace, capture_output=True, text=True, timeout=120, env=env
        )
        code, out = proc.returncode, proc.stdout + proc.stderr
    except subprocess.TimeoutExpired:
        code, out = 124, "pytest timed out after 120s"
    if save_to is not None:
        save_to.parent.mkdir(parents=True, exist_ok=True)
        save_to.write_text(out)
    return code, out[-TAIL_CHARS:]


def _imported_modules(path: Path) -> set[str]:
    try:
        tree = ast.parse(path.read_text())
    except (SyntaxError, OSError):
        return set()
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module.split(".")[0])
    return mods


def choose_target_file(
    workspace: Path, output: str, listing: list[str] | None = None
) -> str | None:
    """Prefer files named in the traceback, then files imported by failing tests.

    Skips conftest.py, tests and helpers. Deterministic whatever the listing order.
    """
    files = sorted(set(listing if listing is not None else _py_files(workspace)))
    candidates = [f for f in files if not is_helper(f)]
    if not candidates:
        return None
    failing_tests = {
        Path(m).as_posix()
        for m in re.findall(r"([\w./-]*test_?\w*\.py|[\w./-]*\w+_test\.py)", output)
    }
    imported: set[str] = set()
    for t in failing_tests:
        if (workspace / t).exists():
            imported |= _imported_modules(workspace / t)

    def score(f: str) -> int:
        s = 0
        if re.search(rf"(^|[\s/\"']){re.escape(f)}\b", output) or Path(f).name in output.replace(
            "test_" + Path(f).name, ""
        ):
            s += 10
        if Path(f).stem in imported:
            s += 5
        return s

    ranked = sorted(candidates, key=lambda f: (-score(f), f))
    return ranked[0]


def fingerprint_repo(repo: Path) -> str:
    h = hashlib.sha256()
    for rel in _py_files(repo):
        h.update(rel.encode())
        h.update((repo / rel).read_bytes())
    return h.hexdigest()[:16]


def _import_paths(repo: Path, rel: str, files: list[str]) -> set[str]:
    """Repo files a module imports: dotted, relative, package and src/ layouts (suffix match)."""
    try:
        tree = ast.parse((repo / rel).read_text())
    except (SyntaxError, OSError):
        return set()
    dotted: set[tuple[str, ...]] = set()
    base = Path(rel).parent.parts
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            dotted.update(tuple(a.name.split(".")) for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                root = base[: max(len(base) - (node.level - 1), 0)]
                mod = tuple(node.module.split(".")) if node.module else ()
                prefix: tuple[str, ...] = tuple(root) + mod
                anchored = True
            else:
                prefix = tuple((node.module or "").split(".")) if node.module else ()
                anchored = False
            for alias in node.names:  # `from pkg import stats` may import the submodule
                dotted.add(prefix + (alias.name,))
            dotted.add(prefix)
            if anchored:
                dotted = {d for d in dotted if d}
    found: set[str] = set()
    for parts in dotted:
        if not parts:
            continue
        tail = "/".join(parts)
        for f in files:
            stem = f[:-3] if f.endswith(".py") else f
            if stem == tail or stem.endswith("/" + tail) or stem in (tail + "/__init__",):
                found.add(f)
            elif stem.endswith("/" + tail + "/__init__"):
                found.add(f)
    return found


def fingerprint_scoped(repo: Path, extra: list[str] | None = None) -> str:
    """Hash what a test run depends on plus every file a proposal may overwrite.

    Covers test files, conftest, the local modules they import (dotted, relative, package and src
    layouts, transitively) and ``extra`` (the target file). An unrelated file edited elsewhere does
    not change it, so it causes no false void. Falls back to the whole repo when no tests exist.
    """
    files = _py_files(repo)
    seeds = [f for f in files if Path(f).name == "conftest.py" or is_helper(f)]
    if not seeds:
        return fingerprint_repo(repo)
    included: set[str] = set()
    stack = list(seeds) + [e for e in (extra or []) if e in files]
    while stack:
        f = stack.pop()
        if f in included:
            continue
        included.add(f)
        stack.extend(p for p in _import_paths(repo, f, files) if p not in included)
    h = hashlib.sha256()
    for rel in sorted(included):
        h.update(rel.encode())
        h.update((repo / rel).read_bytes())
    return h.hexdigest()[:16]


def _git(repo: Path, *args: str) -> str:
    """Run git with hooks disabled (repository hooks are untrusted code)."""
    proc = subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed: {proc.stderr.strip()[:200]}")
    return proc.stdout


def is_git_repo(repo: Path) -> bool:
    try:
        _git(repo, "rev-parse", "--verify", "HEAD")
        return True
    except (RuntimeError, OSError):
        return False


def branch_exists(repo: Path, branch: str) -> bool:
    try:
        _git(repo, "rev-parse", "--verify", f"refs/heads/{branch}")
        return True
    except RuntimeError:
        return False


def commit_to_new_branch(
    repo: Path, branch: str, rel_file: str, content: str, message: str
) -> None:
    """Create ``branch`` from HEAD with one commit. The checkout and working tree are untouched."""
    wt = Path(tempfile.mkdtemp(prefix="aeops-wt-"))
    shutil.rmtree(wt)
    _git(repo, "worktree", "add", "-q", "-b", branch, str(wt), "HEAD")
    try:
        (wt / rel_file).write_text(content)
        _git(wt, "add", "--", rel_file)
        _git(
            wt,
            "-c",
            "user.name=AEOps",
            "-c",
            "user.email=aeops@localhost",
            "commit",
            "-q",
            "--no-verify",
            "-m",
            message,
        )
    finally:
        _git(repo, "worktree", "remove", "--force", str(wt))


def delete_branch(repo: Path, branch: str) -> None:
    if branch_exists(repo, branch):
        _git(repo, "branch", "-D", branch)


def is_dirty(repo: Path) -> bool:
    """Uncommitted changes to tracked files (a published change must equal what was approved)."""
    return bool(_git(repo, "status", "--porcelain", "--untracked-files=no").strip())
