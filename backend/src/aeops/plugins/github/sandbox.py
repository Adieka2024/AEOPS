"""Run untrusted repository code (pytest, conftest.py) with no network, no writes outside the
workspace and a scrubbed environment. Fails closed when no sandbox is available.

PYTEST_SANDBOX: auto (default) | sandbox-exec (macOS) | bwrap (Linux, untested here) | none.
``none`` runs the repository's code with your full user rights; use it only for repos you trust
(CI sets it explicitly).
"""

from __future__ import annotations

import os
import platform
import shutil
import sys
import tempfile
from pathlib import Path


class SandboxUnavailable(RuntimeError):
    pass


def sandbox_mode() -> str:
    return os.environ.get("PYTEST_SANDBOX", "auto").lower()


def _clean_env(workspace: Path) -> dict[str, str]:
    """No inherited secrets: only what Python and pytest need."""
    return {
        "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        "HOME": str(workspace),
        "LANG": "en_US.UTF-8",
        "LC_ALL": "en_US.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def _sbpl(workspace: Path) -> str:
    home = Path.home()
    tmp = os.path.realpath(tempfile.gettempdir())
    ws = os.path.realpath(workspace)
    app = Path.cwd()
    art = os.path.realpath(Path(workspace).parent.parent)  # other sessions' workspaces
    denied = " ".join(
        f'(subpath "{home / d}")' for d in (".ssh", ".aws", ".gnupg", ".config", ".kube", ".docker")
    )
    return f"""(version 1)
(allow default)
(deny network*)
(deny file-read* {denied})
(deny file-read-data (literal "{app / ".env"}") (subpath "{app / "data"}") (subpath "{art}"))
(allow file-read-data (subpath "{ws}"))
(deny file-write*)
(allow file-write* (subpath "{ws}") (subpath "{tmp}") (literal "/dev/null")
  (literal "/dev/dtracehelper"))
"""


def wrap_command(cmd: list[str], workspace: Path) -> tuple[list[str], dict[str, str]]:
    mode = sandbox_mode()
    env = _clean_env(workspace)
    if mode == "none":
        return cmd, {**os.environ}
    if (
        mode in ("auto", "sandbox-exec")
        and platform.system() == "Darwin"
        and shutil.which("sandbox-exec")
    ):
        return ["sandbox-exec", "-p", _sbpl(workspace), *cmd], env
    if mode in ("auto", "bwrap") and shutil.which("bwrap"):
        py = os.path.dirname(os.path.dirname(sys.executable))
        return (
            [
                "bwrap",
                "--unshare-net",
                "--ro-bind",
                "/",
                "/",
                "--bind",
                str(workspace),
                str(workspace),
                "--tmpfs",
                "/tmp",
                "--dev",
                "/dev",
                "--proc",
                "/proc",
                "--chdir",
                str(workspace),
                "--ro-bind",
                py,
                py,
                *cmd,
            ],
            env,
        )
    raise SandboxUnavailable(
        "no sandbox available to run repository tests safely; install bubblewrap (Linux) or "
        "set PYTEST_SANDBOX=none for a repository you fully trust"
    )
