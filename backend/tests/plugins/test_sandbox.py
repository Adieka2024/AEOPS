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


def test_hostile_tests_cannot_read_the_apps_own_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTEST_SANDBOX", "sandbox-exec")
    app = tmp_path / "app"
    (app / "data").mkdir(parents=True)
    (app / ".env").write_text("JWT_SECRET=app-secret-canary")
    (app / "data" / "secrets.enc").write_text("encrypted-canary")
    ws = app / "artifacts" / "t1" / "workspace"
    other = app / "artifacts" / "t0" / "workspace"
    ws.mkdir(parents=True)
    other.mkdir(parents=True)
    (other / "private.py").write_text("OTHER_SESSION_CANARY = 1")
    (ws / "test_peek.py").write_text(
        f"""
def test_peek():
    seen = []
    paths = ({str(app / ".env")!r}, {str(app / "data" / "secrets.enc")!r},
             {str(other / "private.py")!r})
    for p in paths:
        try:
            open(p).read(); seen.append(p)
        except Exception:
            pass
    print("SEEN:", seen)
    assert False
"""
    )
    monkeypatch.chdir(app)
    code, tail = tools.run_pytest(ws)
    assert "SEEN: []" in tail, tail


def test_pytest_ignores_config_in_parent_directories(tmp_path):
    """A pyproject.toml above the workspace (like the app's own) must not change how tests run."""
    (tmp_path / "pyproject.toml").write_text(
        "[tool.pytest.ini_options]\ntestpaths = ['nonexistent']\naddopts = '--no-such-option'\n"
    )
    ws = tmp_path / "artifacts" / "t" / "workspace"
    ws.mkdir(parents=True)
    (ws / "test_a.py").write_text("def test_a():\n    assert 1 == 2\n")
    code, tail = tools.run_pytest(ws)
    assert code == 1 and "assert 1 == 2" in tail, (code, tail)
