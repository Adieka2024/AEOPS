"""Application state and FastAPI dependencies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session, sessionmaker

from aeops.api.auth import decode_token
from aeops.api.events import EventHub
from aeops.api.runner import Runner
from aeops.config import Settings
from aeops.persistence.repos import SqlAudit, SqlLedger, UserRepo
from aeops.persistence.sessions import SessionRepo
from aeops.plugins.context import Runtime


@dataclass
class AppState:
    settings: Settings
    sf: sessionmaker[Session]
    rt: Runtime
    graph: Any
    sessions: SessionRepo
    users: UserRepo
    hub: EventHub
    runner: Runner
    ledger: SqlLedger
    audit: SqlAudit


def get_app_state(request: Request) -> AppState:
    state: AppState = request.app.state.aeops
    return state


@dataclass
class CurrentUser:
    id: int
    role: str


def current_user(
    st: Annotated[AppState, Depends(get_app_state)],
    authorization: Annotated[str | None, Header()] = None,
) -> CurrentUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    data = decode_token(st.settings.jwt_secret, authorization.split(" ", 1)[1])
    if data is None:
        raise HTTPException(401, "invalid or expired token")
    return CurrentUser(**data)


def admin_user(user: Annotated[CurrentUser, Depends(current_user)]) -> CurrentUser:
    if user.role != "admin":
        raise HTTPException(403, "admin only")
    return user


def owned_session(st: AppState, thread_id: str, user: CurrentUser) -> Any:
    row = st.sessions.get(thread_id)
    if row is None:
        raise HTTPException(404, "no such session")
    if row.user_id != user.id:
        raise HTTPException(403, "not your session")
    return row


def pending_interrupts(st: AppState, thread_id: str) -> list[dict[str, Any]]:
    """All pending interrupts (parallel stages can have several), each with its resume id."""
    snap = st.graph.get_state({"configurable": {"thread_id": thread_id}})
    return [
        {**dict(itr.value), "interrupt_id": itr.id}
        for task in snap.tasks
        for itr in task.interrupts
    ]


def pending_interrupt(st: AppState, thread_id: str) -> dict[str, Any] | None:
    snap = st.graph.get_state({"configurable": {"thread_id": thread_id}})
    for task in snap.tasks:
        for itr in task.interrupts:
            return dict(itr.value)
    return None
