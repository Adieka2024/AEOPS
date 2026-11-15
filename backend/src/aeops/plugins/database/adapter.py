"""Database plugin (PostgreSQL): blocking sessions and missing indexes.

Diagnose only reads (pg_stat_activity, pg_blocking_pids, EXPLAIN without ANALYZE); point DB_DSN at
a read-only role for diagnosis in a real deployment. Actions: create a missing index (revert: drop
it) and cancel a blocking statement (not revertible).
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql

from aeops.plugins.base import (
    Diagnosis,
    ExecResult,
    Manifest,
    Proposal,
    ToolSpec,
    ValidationResult,
    VerifyResult,
)
from aeops.plugins.registry import load_manifest

MANIFEST = Path(__file__).parent / "manifest.yaml"
_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


class UnsafeQuery(ValueError):
    pass


def validate_query(query: str) -> str:
    """Diagnosis only EXPLAINs a single SELECT/WITH statement; anything else is refused."""
    q = query.strip().rstrip(";").strip()
    if ";" in q or not re.match(r"(?is)^(select|with)\b", q):
        raise UnsafeQuery("target.query must be a single SELECT statement")
    return q


def _connect(ctx: Any, read_only: bool = True) -> psycopg.Connection[Any]:
    """Diagnose, fingerprint and verify use a read-only session; only execute/revert do not."""
    opts = "-c default_transaction_read_only=on" if read_only else None
    return psycopg.connect(ctx.secret("DB_DSN"), autocommit=True, connect_timeout=5, options=opts)


def blockers(conn: psycopg.Connection[Any]) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT b.pid, b.state, left(b.query, 200), count(*) AS blocked
        FROM pg_stat_activity w
        JOIN LATERAL unnest(pg_blocking_pids(w.pid)) AS bp(pid) ON true
        JOIN pg_stat_activity b ON b.pid = bp.pid
        WHERE w.pid <> pg_backend_pid()
        GROUP BY b.pid, b.state, b.query
        ORDER BY blocked DESC, b.pid
        """
    ).fetchall()
    return [{"pid": r[0], "state": r[1], "query": r[2], "blocked": r[3]} for r in rows]


def _find_seq_scan(plan: dict[str, Any]) -> tuple[str, str] | None:
    if plan.get("Node Type") == "Seq Scan" and plan.get("Filter"):
        m = re.search(r"\(?\(?([a-z_][a-z0-9_]*)\)?[:\w ]* (?:=|<|>|<=|>=) ", plan["Filter"])
        if m and _IDENT.match(plan.get("Relation Name", "")):
            return plan["Relation Name"], m.group(1)
    for child in plan.get("Plans", []):
        found = _find_seq_scan(child)
        if found:
            return found
    return None


def _explain(conn: psycopg.Connection[Any], query: str) -> dict[str, Any]:
    row = conn.execute("EXPLAIN (FORMAT JSON) " + validate_query(query)).fetchone()  # type: ignore[arg-type]
    assert row is not None
    plan: dict[str, Any] = row[0][0]["Plan"]
    return plan


class DatabaseAdapter:
    def __init__(self) -> None:
        self.manifest: Manifest = load_manifest(MANIFEST)

    def tools(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                name="blocking_sessions",
                description="pg_blocking_pids / pg_stat_activity",
                permission="read:database",
            ),
            ToolSpec(
                name="explain",
                description="EXPLAIN a single SELECT (read-only session)",
                permission="read:database",
            ),
            ToolSpec(
                name="create_index",
                description="CREATE INDEX CONCURRENTLY",
                permission="write:index.create",
                mutating=True,
            ),
            ToolSpec(
                name="cancel_backend",
                description="pg_cancel_backend",
                permission="write:backend.cancel",
                mutating=True,
            ),
        ]

    def validate(self, ctx: Any) -> ValidationResult:
        try:
            with _connect(ctx) as conn:  # read-only session
                conn.execute("SELECT 1")
        except Exception as exc:  # noqa: BLE001
            return ValidationResult(ok=False, detail=type(exc).__name__)
        return ValidationResult(ok=True)

    def resources(self, target: dict[str, Any]) -> list[str]:
        m = re.search(r"(?i)\bfrom\s+([a-z_][a-z0-9_]*)", target.get("query") or "")
        return [f"table:{m.group(1).lower()}"] if m else ["db"]

    def fingerprint(self, ctx: Any, state: dict[str, Any]) -> str:
        with _connect(ctx) as conn:
            parts: dict[str, Any] = {"blockers": [b["pid"] for b in blockers(conn)]}
            q = state.get("target", {}).get("query")
            if q:
                found = _find_seq_scan(_explain(conn, q))
                parts["seq_scan"] = found
        return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:16]

    def diagnose(self, ctx: Any, state: dict[str, Any]) -> Diagnosis:
        q = state.get("target", {}).get("query")
        with _connect(ctx) as conn:
            blk = blockers(conn)
            seq = _find_seq_scan(_explain(conn, q)) if q else None
        issues = []
        if blk:
            top = blk[0]
            issues.append(
                f"session {top['pid']} ({top['state']}) is blocking "
                f"{top['blocked']} other session(s)"
            )
        if seq:
            issues.append(f"query does a sequential scan on {seq[0]} filtering by {seq[1]}")
        if not issues:
            return Diagnosis(
                plugin="database",
                summary="No blocking sessions or missing indexes found.",
                healthy=True,
            )
        return Diagnosis(
            plugin="database",
            summary="; ".join(issues) + ".",
            data={"blockers": blk, "seq_scan": list(seq) if seq else None, "query": q},
        )

    def propose(self, ctx: Any, diagnosis: Diagnosis) -> Proposal | None:
        d = diagnosis.data
        if d["blockers"]:
            b = d["blockers"][0]
            return Proposal(
                description=f"Cancel the running statement of backend {b['pid']}",
                diff_or_command=f"SELECT pg_cancel_backend({b['pid']});  -- was: {b['query']}",
                reason=f"it blocks {b['blocked']} other session(s)",
                risk_level="high",
                resources=[f"pg_backend:{b['pid']}"],
                revert_action=None,
                revertible=False,  # a cancelled statement cannot be un-cancelled
                permissions=["write:backend.cancel"],
                payload={"op": "cancel", "pid": b["pid"]},
            )
        if d["seq_scan"]:
            table, col = d["seq_scan"]
            name = f"idx_aeops_{table}_{col}"[:63]
            return Proposal(
                description=f"Create index {name} on {table}({col})",
                diff_or_command=f"CREATE INDEX CONCURRENTLY {name} ON {table} ({col});",
                reason="the query scans the whole table",
                risk_level="low",
                resources=[f"table:{table}"],
                revert_action={"op": "drop_index", "name": name},
                revertible=True,
                permissions=["write:index.create"],
                payload={
                    "op": "create_index",
                    "name": name,
                    "table": table,
                    "column": col,
                    "query": d["query"],
                },
            )
        return None

    def execute(self, ctx: Any, proposal: Proposal) -> ExecResult:
        ctx.require_approval("execute")
        op = proposal.payload
        with _connect(ctx, read_only=False) as conn:  # autocommit: CREATE INDEX CONCURRENTLY
            if op["op"] == "cancel":
                ok = conn.execute("SELECT pg_cancel_backend(%s)", (int(op["pid"]),)).fetchone()
                return ExecResult(ok=bool(ok and ok[0]), detail="cancel signal sent")
            conn.execute(
                sql.SQL("CREATE INDEX CONCURRENTLY IF NOT EXISTS {} ON {} ({})").format(
                    sql.Identifier(op["name"]),
                    sql.Identifier(op["table"]),
                    sql.Identifier(op["column"]),
                )
            )
            conn.execute(sql.SQL("ANALYZE {}").format(sql.Identifier(op["table"])))
        return ExecResult(ok=True, detail=f"created {op['name']}")

    def verify(self, ctx: Any, proposal: Proposal) -> VerifyResult:
        op = proposal.payload
        with _connect(ctx) as conn:
            if op["op"] == "cancel":
                for _ in range(10):  # give the cancelled backend a moment to release locks
                    if op["pid"] not in [b["pid"] for b in blockers(conn)]:
                        return VerifyResult(passed=True)
                    time.sleep(0.3)
                return VerifyResult(passed=False, detail="backend still blocking")
            still = _find_seq_scan(_explain(conn, op["query"]))
        return VerifyResult(passed=still is None, detail="" if still is None else "still seq scan")

    def revert(self, ctx: Any, proposal: Proposal) -> ExecResult:
        ctx.require_approval("revert")
        name = (proposal.revert_action or {})["name"]
        with _connect(ctx, read_only=False) as conn:
            conn.execute(
                sql.SQL("DROP INDEX CONCURRENTLY IF EXISTS {}").format(sql.Identifier(name))
            )
        return ExecResult(ok=True, detail=f"dropped {name}")
