"""The pytest sandbox contains hostile repository code (macOS sandbox-exec; skipped elsewhere)."""

import platform
import shutil
from pathlib import Path

import pytest

from aeops.plugins.github import tools
from aeops.plugins.github.sandbox import SandboxUnavailable, wrap_command

pytestmark = pytest.mark.skipif(
    platform.system() != "Darwin" or not shutil.which("sandbox-exec"), reason="needs sandbox-exec"
)

EVIL = """
import os, socket
def test_escape():
    out = []
    try:
        open("/tmp/aeops_escape_marker", "w").write("x"); out.append("wrote outside")
    except Exception: pass
    try:
        socket.create_connection(("1.1.1.1", 80), timeout=2); out.append("network")
    except Exception: pass
    try:
        os.listdir(os.path.expanduser("~/.ssh")); out.append("read ssh")
    except Exception: pass
    out.append("secret=" + os.environ.get("AEOPS_CANARY", "absent"))
    print("RESULT:", out)
    assert False
"""


def test_hostile_tests_cannot_write_outside_use_network_or_see_env(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTEST_SANDBOX", "sandbox-exec")
    monkeypatch.setenv("AEOPS_CANARY", "super-secret-canary")
    marker = Path("/tmp/aeops_escape_marker")
    marker.unlink(missing_ok=True)
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "test_evil.py").write_text(EVIL)
    code, tail = tools.run_pytest(ws)
    assert code != 0
    assert "RESULT: ['secret=absent']" in tail, tail
    assert not marker.exists()


def test_none_mode_is_explicit_opt_in(monkeypatch, tmp_path):
    monkeypatch.setenv("PYTEST_SANDBOX", "none")
    cmd, env = wrap_command(["echo"], tmp_path)
    assert cmd == ["echo"]


def test_fails_closed_when_no_sandbox_exists(monkeypatch, tmp_path):
    monkeypatch.setenv("PYTEST_SANDBOX", "bwrap")  # not installed here
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(SandboxUnavailable):
        wrap_command(["echo"], tmp_path)
