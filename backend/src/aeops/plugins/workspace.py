"""Ephemeral workspaces: created per session and plugin, deleted when the session is over.

What stays after a session ends: the audit log, approvals, the knowledge records (if enabled), the
evidence files in artifacts/<thread>/ (logs, fix.patch) and any branch created in the user's repo.
What goes: every ``workspace*`` directory (the repository copies).
"""

from __future__ import annotations

import shutil
from pathlib import Path


def cleanup_session(artifacts_dir: Path, thread_id: str) -> int:
    """Delete the session's workspace copies. Safe to call twice. Returns directories removed."""
    root = (artifacts_dir / thread_id).resolve()
    if not root.is_dir() or root.parent != artifacts_dir.resolve():
        return 0  # refuse anything that is not artifacts/<thread_id>
    removed = 0
    for d in root.glob("workspace*"):
        if d.is_dir() and not d.is_symlink():
            shutil.rmtree(d)  # rmtree does not follow symlinks
            removed += 1
    return removed
