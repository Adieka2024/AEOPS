"""SQL implementations of the Ledger and Audit protocols, plus plugin/user repos."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from aeops.errors import AlreadyDecided
from aeops.persistence.models import (
    ActionRow,
    ApprovalRow,
    AuditRow,
    PluginRow,
    PluginRun,
    User,
)
from aeops.plugins.ledger import ActionRecord
from aeops.plugins.registry import PluginRegistry


class SqlLedger:
    def __init__(self, sf: sessionmaker[Session]) -> None:
        self.sf = sf

    def save_action(self, rec: ActionRecord) -> None:
        run_id = f"{rec.thread_id}:{rec.plugin}"
        with self.sf.begin() as s:  # revert_action is stored in this same transaction
            if s.get(PluginRun, run_id) is None:
                s.add(PluginRun(run_id=run_id, thread_id=rec.thread_id, plugin_name=rec.plugin))
                s.flush()
            s.add(
                ActionRow(
                    action_id=rec.action_id,
                    run_id=run_id,
                    description=rec.description,
                    risk_level=rec.risk_level,
                    resources=rec.resources,
                    revert_action=rec.revert_action,
                    revertible=rec.revertible,
                    status=rec.status,
                )
            )

    def get_action(self, action_id: str) -> ActionRecord | None:
        with self.sf() as s:
            row = s.get(ActionRow, action_id)
            if row is None:
                return None
            run = s.get(PluginRun, row.run_id)
            assert run is not None
            return ActionRecord(
                action_id=row.action_id,
                thread_id=run.thread_id,
                plugin=run.plugin_name,
                description=row.description,
                risk_level=row.risk_level,
                resources=list(row.resources),
                revert_action=row.revert_action,
                revertible=row.revertible,
                status=row.status,
            )

    def set_status(self, action_id: str, status: str) -> None:
        with self.sf.begin() as s:
            row = s.get(ActionRow, action_id)
            assert row is not None
            row.status = status

    def record_decision(self, action_id: str, kind: str, decision: str, decided_by: int) -> None:
        try:
            with self.sf.begin() as s:
                s.add(
                    ApprovalRow(
                        action_id=action_id,
                        kind=kind,
                        decision=decision,
                        decided_by=decided_by or None,
                    )
                )
        except IntegrityError as exc:
            raise AlreadyDecided(f"{kind} for {action_id} already decided") from exc

    def decision(self, action_id: str, kind: str) -> str | None:
        with self.sf() as s:
            return s.scalar(
                select(ApprovalRow.decision).where(
                    ApprovalRow.action_id == action_id, ApprovalRow.kind == kind
                )
            )

    def is_approved(self, action_id: str, kind: str) -> bool:
        return self.decision(action_id, kind) == "approve"

    def actions_for(self, thread_id: str) -> list[dict[str, Any]]:
        with self.sf() as s:
            rows = s.execute(
                select(ActionRow, PluginRun.plugin_name)
                .join(PluginRun, PluginRun.run_id == ActionRow.run_id)
                .where(PluginRun.thread_id == thread_id)
            ).all()
            return [
                {
                    "action_id": a.action_id,
                    "plugin": plugin,
                    "description": a.description,
                    "risk_level": a.risk_level,
                    "revertible": a.revertible,
                    "status": a.status,
                }
                for a, plugin in rows
            ]


class SqlAudit:
    """Append-only: this class has no update or delete."""

    def __init__(self, sf: sessionmaker[Session]) -> None:
        self.sf = sf

    def append(
        self, thread_id: str, event: str, detail: dict[str, Any], action_id: str | None = None
    ) -> None:
        with self.sf.begin() as s:
            s.add(AuditRow(thread_id=thread_id, action_id=action_id, event=event, detail=detail))

    def rows(self, thread_id: str) -> list[dict[str, Any]]:
        with self.sf() as s:
            out = s.scalars(
                select(AuditRow).where(AuditRow.thread_id == thread_id).order_by(AuditRow.log_id)
            ).all()
            return [
                {
                    "log_id": r.log_id,
                    "thread_id": r.thread_id,
                    "action_id": r.action_id,
                    "event": r.event,
                    "detail": r.detail,
                    "ts": r.ts.isoformat(),
                }
                for r in out
            ]

    def events(self, thread_id: str) -> list[str]:
        return [r["event"] for r in self.rows(thread_id)]


def sync_plugins(sf: sessionmaker[Session], registry: PluginRegistry) -> None:
    """Seed the plugins table from manifests; DB `enabled` wins over the registry default."""
    with sf.begin() as s:
        for name in registry.names():
            m = registry.manifest(name)
            row = s.get(PluginRow, name)
            if row is None:
                s.add(
                    PluginRow(
                        name=name,
                        keywords=m.keywords,
                        required_credentials=m.required_credentials,
                        permissions=m.permissions_requested,
                        enabled=registry.is_enabled(name),
                        version=m.version,
                    )
                )
            else:
                row.keywords, row.version = m.keywords, m.version
                row.required_credentials, row.permissions = (
                    m.required_credentials,
                    m.permissions_requested,
                )
                (registry.enable if row.enabled else registry.disable)(name)


def set_plugin_enabled(
    sf: sessionmaker[Session], registry: PluginRegistry, name: str, on: bool
) -> None:
    with sf.begin() as s:
        row = s.get(PluginRow, name)
        if row is None:
            raise KeyError(name)
        row.enabled = on
    (registry.enable if on else registry.disable)(name)


class UserRepo:
    def __init__(self, sf: sessionmaker[Session]) -> None:
        self.sf = sf

    def create(self, username: str, password_hash: str, role: str = "user") -> int:
        with self.sf.begin() as s:
            u = User(username=username, password_hash=password_hash, role=role)
            s.add(u)
            s.flush()
            return u.id

    def by_username(self, username: str) -> User | None:
        with self.sf() as s:
            return s.scalar(select(User).where(User.username == username))

    def by_id(self, uid: int) -> User | None:
        with self.sf() as s:
            return s.get(User, uid)
