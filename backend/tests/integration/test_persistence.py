import shutil
from datetime import timedelta
from pathlib import Path

import pytest
from langgraph.types import Command
from sqlalchemy import inspect

from aeops.app import build_registry
from aeops.core.engine import build_engine
from aeops.errors import AlreadyDecided, SessionExpired
from aeops.llm.client import LLMClient
from aeops.persistence.checkpointer import make_checkpointer
from aeops.persistence.db import make_engine, make_session_factory, migrate, utcnow
from aeops.persistence.models import SessionRow
from aeops.persistence.repos import SqlAudit, SqlLedger, UserRepo, sync_plugins
from aeops.persistence.sessions import SessionRepo
from aeops.plugins.context import Runtime
from aeops.plugins.ledger import ActionRecord

DEMO = Path(__file__).resolve().parents[1] / "fixtures" / "demo_repo"


def boot(tmp: Path):
    """Simulates starting the process: new engine, new graph, same files on disk."""
    url = f"sqlite:///{tmp / 'app.db'}"
    migrate(url)
    engine = make_engine(url)
    sf = make_session_factory(engine)
    reg = build_registry({"github"})
    sync_plugins(sf, reg)
    rt = Runtime(
        registry=reg,
        ledger=SqlLedger(sf),
        audit=SqlAudit(sf),
        artifacts_dir=tmp / "artifacts",
        llm=LLMClient(),
    )
    saver = make_checkpointer(str(tmp / "checkpoints.db"))
    return build_engine(rt, saver), rt, sf, engine, saver


def test_migrations_up_from_empty(tmp_path):
    url = f"sqlite:///{tmp_path / 'x.db'}"
    migrate(url)
    tables = set(inspect(make_engine(url)).get_table_names())
    assert {
        "users",
        "sessions",
        "plugins",
        "plugin_runs",
        "actions",
        "approvals",
        "audit_log",
    } <= tables


def test_paused_run_survives_restart_and_fix_applies(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(DEMO, repo, ignore=shutil.ignore_patterns("__pycache__"))
    graph, rt, sf, engine, saver = boot(tmp_path)
    uid = UserRepo(sf).create("u", "x")
    SessionRepo(sf).create("t1", uid)
    cfg = {"configurable": {"thread_id": "t1"}}
    r = graph.invoke(
        {
            "thread_id": "t1",
            "user_id": uid,
            "user_input": "fix the bug in my code",
            "target": {"repo": str(repo)},
            "plugin_context": {},
            "replies": [],
        },
        cfg,
    )
    assert r["__interrupt__"][0].value["type"] == "approval_required"
    # --- "kill the process": drop everything, reopen from disk ---
    saver.conn.close()
    engine.dispose()
    del graph, rt, sf, engine, saver
    graph, rt, sf, engine, saver = boot(tmp_path)
    r = graph.invoke(Command(resume={"decision": "approve", "decided_by": uid}), cfg)
    assert "__interrupt__" not in r
    ws = tmp_path / "artifacts" / "t1" / "workspace" / "stats.py"
    assert "/ (len(items) + 1)" not in ws.read_text()
    assert SqlAudit(sf).events("t1") == [
        "routed",
        "diagnosis",
        "approval_required",
        "execute_decision",
        "executed",
        "verified",
    ]
    saver.conn.close()


def test_unique_decision_per_action_and_kind(tmp_path):
    graph, rt, sf, *_ = boot(tmp_path)
    uid = UserRepo(sf).create("u", "x")
    SessionRepo(sf).create("t", uid)
    led = rt.ledger
    led.save_action(ActionRecord("a1", "t", "github", "d", "low", [], {"k": 1}, True))
    led.record_decision("a1", "execute", "approve", uid)
    with pytest.raises(AlreadyDecided):
        led.record_decision("a1", "execute", "reject", uid)
    led.record_decision("a1", "revert", "approve", uid)  # different kind is fine
    assert led.is_approved("a1", "execute")
    assert led.get_action("a1").revert_action == {"k": 1}


def test_session_ttl_expiry_and_sweep(tmp_path):
    _, _, sf, *_ = boot(tmp_path)
    uid = UserRepo(sf).create("u", "x")
    repo = SessionRepo(sf, ttl_hours=24)
    repo.create("live", uid)
    repo.create("old", uid)
    with sf.begin() as s:
        s.get(SessionRow, "old").expires_at = utcnow() - timedelta(seconds=1)
    assert repo.get_live("live").thread_id == "live"
    with pytest.raises(SessionExpired):
        repo.get_live("old")
    with pytest.raises(SessionExpired):
        repo.get_live("missing")
    assert repo.sweep_expired() == 1
    assert repo.get("old").status == "expired"


def test_plugin_enabled_flag_persists(tmp_path):
    from aeops.persistence.repos import set_plugin_enabled

    _, rt, sf, *_ = boot(tmp_path)
    set_plugin_enabled(sf, rt.registry, "aws", True)
    reg2 = build_registry({"github"})
    sync_plugins(sf, reg2)
    assert reg2.is_enabled("aws")


def test_migrate_creates_missing_data_directory(tmp_path):
    url = f"sqlite:///{tmp_path / 'nested' / 'dir' / 'app.db'}"
    migrate(url)
    assert (tmp_path / "nested" / "dir" / "app.db").exists()
