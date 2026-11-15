"""Database plugin against a real throwaway PostgreSQL cluster (skipped if postgres is absent)."""

import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import psycopg
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from aeops.core.engine import build_engine
from aeops.plugins.context import Runtime
from aeops.plugins.database.adapter import DatabaseAdapter
from aeops.plugins.ledger import InMemoryAudit
from aeops.plugins.registry import PluginRegistry
from aeops.secrets.env import EnvSecretProvider

pytestmark = pytest.mark.postgres
BIN = Path("/opt/homebrew/opt/postgresql@18/bin")
YES = {"decision": "approve", "decided_by": 1}
NO = {"decision": "reject", "decided_by": 1}


def _bin(name):
    p = BIN / name
    return str(p) if p.exists() else shutil.which(name)


@pytest.fixture(scope="module")
def dsn(tmp_path_factory):
    if not (_bin("initdb") and _bin("pg_ctl")):
        pytest.skip("postgres binaries not available")
    os.environ["LC_ALL"] = os.environ["LANG"] = (
        "en_US.UTF-8"  # postgres refuses to start without one
    )
    d = tmp_path_factory.mktemp("pg")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    subprocess.run(
        [_bin("initdb"), "-D", str(d / "data"), "-A", "trust", "-U", "aeops"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            _bin("pg_ctl"),
            "-D",
            str(d / "data"),
            "-o",
            f"-p {port} -k {tempfile.mkdtemp(dir='/tmp')} -c listen_addresses=127.0.0.1",
            "-l",
            str(d / "log"),
            "-w",
            "start",
        ],
        check=True,
        capture_output=True,
    )
    url = f"postgresql://aeops@127.0.0.1:{port}/postgres"
    yield url
    subprocess.run(
        [_bin("pg_ctl"), "-D", str(d / "data"), "-m", "immediate", "stop"], capture_output=True
    )


@pytest.fixture
def env(dsn, tmp_path):
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute("DROP TABLE IF EXISTS orders")
        c.execute("CREATE TABLE orders (id int primary key, customer_id int, v int)")
        c.execute("INSERT INTO orders SELECT g, g % 5000, 0 FROM generate_series(1, 30000) g")
        c.execute("ANALYZE orders")
    reg = PluginRegistry()
    reg.register(DatabaseAdapter())
    rt = Runtime(
        registry=reg,
        audit=InMemoryAudit(),
        artifacts_dir=tmp_path,
        secrets=EnvSecretProvider({"database": {"DB_DSN": dsn}}),
    )
    graph = build_engine(rt, InMemorySaver())
    cfg = {"configurable": {"thread_id": "t"}}

    class E:
        pass

    e = E()
    e.dsn, e.rt = dsn, rt
    e.start = lambda text, **target: graph.invoke(
        {
            "thread_id": "t",
            "user_id": 1,
            "user_input": text,
            "target": target,
            "plugin_context": {},
            "replies": [],
        },
        cfg,
    )
    e.resume = lambda v: graph.invoke(Command(resume=v), cfg)
    return e


def card(r):
    return r["__interrupt__"][0].value


def has_index(dsn):
    with psycopg.connect(dsn) as c:
        return c.execute(
            "SELECT count(*) FROM pg_indexes WHERE indexname = 'idx_aeops_orders_customer_id'"
        ).fetchone()[0]


QUERY = "SELECT * FROM orders WHERE customer_id = 42"


def test_missing_index_created_after_approval_and_reverted_after_approval(env):
    r = env.start("my database query is slow, fix it", query=QUERY)
    c = card(r)
    assert c["description"] == "Create index idx_aeops_orders_customer_id on orders(customer_id)"
    assert c["revertible"] is True and has_index(env.dsn) == 0  # nothing before approval
    r = env.resume(YES)
    assert "__interrupt__" not in r and has_index(env.dsn) == 1
    assert any("fix verified" in x for x in r["replies"])


def test_reject_creates_no_index(env):
    env.start("my database query is slow, fix it", query=QUERY)
    env.resume(NO)
    assert has_index(env.dsn) == 0


def test_revert_drops_index_when_verify_fails(env, monkeypatch):
    from aeops.plugins.base import VerifyResult

    monkeypatch.setattr(DatabaseAdapter, "verify", lambda self, ctx, p: VerifyResult(passed=False))
    env.start("my database query is slow, fix it", query=QUERY)
    r = env.resume(YES)
    assert card(r)["kind"] == "revert" and has_index(env.dsn) == 1
    env.resume(YES)
    assert has_index(env.dsn) == 0


def test_blocking_statement_cancelled_after_approval_and_flagged_not_revertible(env):
    def hold():
        try:
            with psycopg.connect(env.dsn, autocommit=True) as c:
                c.execute("UPDATE orders SET v = v + 1 WHERE id = 1 RETURNING pg_sleep(30)")
        except psycopg.errors.QueryCanceled:
            pass

    def wait():
        with psycopg.connect(env.dsn, autocommit=True) as c:
            c.execute("UPDATE orders SET v = v + 1 WHERE id = 1")

    t1 = threading.Thread(target=hold)
    t1.start()
    time.sleep(1.0)
    t2 = threading.Thread(target=wait)
    t2.start()
    time.sleep(1.0)
    r = env.start("database queries are stuck on a lock, fix it")
    c = card(r)
    assert c["description"].startswith("Cancel the running statement") and c["revertible"] is False
    r = env.resume(YES)
    t1.join(10)
    t2.join(10)
    assert not t1.is_alive() and not t2.is_alive()
    assert any("fix verified" in x for x in r["replies"])


def test_healthy_database_proposes_nothing(env):
    r = env.start("is my database ok", query="SELECT * FROM orders WHERE id = 5")
    assert "__interrupt__" not in r


def test_diagnose_cannot_change_the_database_even_with_a_malicious_query(env):
    """Diagnosis must be read-only: stacked statements are refused and sessions are read-only."""
    evil = "SELECT 1; CREATE TABLE pwned (x int)"
    with pytest.raises(Exception):  # noqa: B017  (run aborts; the point is nothing changed)
        env.start("my database is slow", query=evil)
    with psycopg.connect(env.dsn) as c:
        assert c.execute("SELECT to_regclass('pwned')").fetchone()[0] is None


def test_diagnosis_connection_is_read_only(env):
    from aeops.plugins.context import ToolContext
    from aeops.plugins.database.adapter import _connect

    ctx = ToolContext(env.rt, "t", "database")
    with _connect(ctx) as conn, pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        conn.execute("CREATE TABLE should_fail (x int)")
