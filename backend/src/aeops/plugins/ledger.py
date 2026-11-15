"""Approval ledger and audit log (in-memory; SQL versions arrive in P4)."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from aeops.errors import AlreadyDecided


@dataclass
class ActionRecord:
    action_id: str
    thread_id: str
    plugin: str
    description: str
    risk_level: str
    resources: list[str]
    revert_action: dict[str, Any] | None
    revertible: bool
    status: str = "proposed"  # proposed|approved|rejected|executed|failed|reverted


class Ledger(Protocol):
    def save_action(self, rec: ActionRecord) -> None: ...
    def get_action(self, action_id: str) -> ActionRecord | None: ...
    def set_status(self, action_id: str, status: str) -> None: ...
    def record_decision(
        self, action_id: str, kind: str, decision: str, decided_by: int
    ) -> None: ...
    def decision(self, action_id: str, kind: str) -> str | None: ...
    def is_approved(self, action_id: str, kind: str) -> bool: ...


class Audit(Protocol):
    def append(
        self, thread_id: str, event: str, detail: dict[str, Any], action_id: str | None = None
    ) -> None: ...


@dataclass
class InMemoryLedger:
    actions: dict[str, ActionRecord] = field(default_factory=dict)
    approvals: dict[tuple[str, str], tuple[str, int]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def save_action(self, rec: ActionRecord) -> None:
        self.actions[rec.action_id] = rec

    def get_action(self, action_id: str) -> ActionRecord | None:
        return self.actions.get(action_id)

    def set_status(self, action_id: str, status: str) -> None:
        self.actions[action_id].status = status

    def record_decision(self, action_id: str, kind: str, decision: str, decided_by: int) -> None:
        with self._lock:
            if (action_id, kind) in self.approvals:
                raise AlreadyDecided(f"{kind} for {action_id} already decided")
            self.approvals[(action_id, kind)] = (decision, decided_by)

    def decision(self, action_id: str, kind: str) -> str | None:
        got = self.approvals.get((action_id, kind))
        return got[0] if got else None

    def is_approved(self, action_id: str, kind: str) -> bool:
        return self.decision(action_id, kind) == "approve"


@dataclass
class InMemoryAudit:
    rows: list[dict[str, Any]] = field(default_factory=list)

    def append(
        self, thread_id: str, event: str, detail: dict[str, Any], action_id: str | None = None
    ) -> None:
        self.rows.append(
            {
                "thread_id": thread_id,
                "action_id": action_id,
                "event": event,
                "detail": detail,
                "ts": datetime.now(UTC).isoformat(),
            }
        )

    def events(self, thread_id: str | None = None) -> list[str]:
        return [r["event"] for r in self.rows if thread_id in (None, r["thread_id"])]
