"""Session map with TTL (the report's active_sessions)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from aeops.errors import SessionExpired
from aeops.persistence.db import utcnow
from aeops.persistence.models import SessionRow


class SessionRepo:
    def __init__(self, sf: sessionmaker[Session], ttl_hours: int = 24) -> None:
        self.sf = sf
        self.ttl = timedelta(hours=ttl_hours)

    def create(self, thread_id: str, user_id: int, mode: str = "diagnose_only") -> None:
        with self.sf.begin() as s:
            s.add(
                SessionRow(
                    thread_id=thread_id, user_id=user_id, mode=mode, expires_at=utcnow() + self.ttl
                )
            )

    def get(self, thread_id: str) -> SessionRow | None:
        with self.sf() as s:
            return s.get(SessionRow, thread_id)

    def get_live(self, thread_id: str) -> SessionRow:
        """Return the session or raise SessionExpired (410) if expired or swept."""
        row = self.get(thread_id)
        if row is None or row.status == "expired" or row.expires_at <= utcnow():
            raise SessionExpired("session expired; please start again")
        return row

    def set_status(self, thread_id: str, status: str, mode: str | None = None) -> None:
        with self.sf.begin() as s:
            row = s.get(SessionRow, thread_id)
            if row is not None:
                row.status = status
                if mode:
                    row.mode = mode

    def list_for_user(self, user_id: int) -> list[dict[str, Any]]:
        with self.sf() as s:
            rows = s.scalars(
                select(SessionRow)
                .where(SessionRow.user_id == user_id)
                .order_by(SessionRow.created_at.desc())
            ).all()
            return [
                {
                    "thread_id": r.thread_id,
                    "mode": r.mode,
                    "status": r.status,
                    "created_at": r.created_at.isoformat(),
                }
                for r in rows
            ]

    def running_ids(self) -> list[str]:
        with self.sf() as s:
            return list(
                s.scalars(select(SessionRow.thread_id).where(SessionRow.status == "running"))
            )

    def ids_with_status(self, statuses: tuple[str, ...]) -> list[str]:
        with self.sf() as s:
            return list(
                s.scalars(select(SessionRow.thread_id).where(SessionRow.status.in_(statuses)))
            )

    def sweep_expired(self) -> int:
        with self.sf.begin() as s:
            res = s.execute(
                update(SessionRow)
                .where(SessionRow.expires_at <= utcnow(), SessionRow.status != "expired")
                .values(status="expired")
            )
            return res.rowcount or 0
