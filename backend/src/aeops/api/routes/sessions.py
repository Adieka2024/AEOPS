"""Session lifecycle: create, list, get, follow-up message, approval decisions."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from aeops.api.deps import (
    AppState,
    CurrentUser,
    current_user,
    get_app_state,
    owned_session,
    pending_interrupt,
    pending_interrupts,
)
from aeops.api.runner import Busy
from aeops.api.schemas import DecisionIn, MessageIn, SessionIn
from aeops.core.intent import detect_mode

router = APIRouter()


def check_repo_allowed(st: AppState, target: dict[str, Any] | None) -> None:
    """Local paths in the target (repo, ci_log) must be under ALLOWED_REPO_ROOTS (dev: any path)."""
    s = st.settings
    roots = [Path(r).resolve() for r in s.allowed_repo_roots.split(",") if r.strip()]
    for key in ("repo", "ci_log"):
        value = (target or {}).get(key)
        if not value:
            continue
        if not roots and s.app_env == "dev":
            continue
        resolved = Path(str(value)).resolve()
        if not any(resolved == r or r in resolved.parents for r in roots):
            raise HTTPException(403, f"{key} path is not under an allowed root")


St = Annotated[AppState, Depends(get_app_state)]
User = Annotated[CurrentUser, Depends(current_user)]


@router.post("/sessions", status_code=202)
def create_session(body: SessionIn, bg: BackgroundTasks, st: St, user: User) -> dict[str, str]:
    check_repo_allowed(st, body.target)
    thread_id = uuid.uuid4().hex
    st.sessions.create(thread_id, user.id)
    st.audit.append(thread_id, "session_created", {"user_id": user.id})
    st.runner.claim(thread_id)
    payload = {
        "thread_id": thread_id,
        "user_id": user.id,
        "user_input": body.message,
        "target": body.target or {},
        "plugin_context": {},
        "replies": [],
    }
    bg.add_task(st.runner.run, thread_id, payload)
    return {"thread_id": thread_id, "status": "running"}


@router.get("/sessions")
def list_sessions(st: St, user: User) -> list[dict[str, Any]]:
    return st.sessions.list_for_user(user.id)


@router.get("/sessions/{thread_id}")
def get_session(thread_id: str, st: St, user: User) -> dict[str, Any]:
    row = owned_session(st, thread_id, user)
    return {
        "session": {
            "thread_id": row.thread_id,
            "mode": row.mode,
            "status": row.status,
            "created_at": row.created_at.isoformat(),
            "expires_at": row.expires_at.isoformat(),
        },
        "actions": st.ledger.actions_for(thread_id),
        "pending_interrupt": None if row.status == "expired" else pending_interrupt(st, thread_id),
        "pending_interrupts": [] if row.status == "expired" else pending_interrupts(st, thread_id),
    }


@router.post("/sessions/{thread_id}/messages", status_code=202)
def post_message(
    thread_id: str, body: MessageIn, bg: BackgroundTasks, st: St, user: User
) -> dict[str, str]:
    row = owned_session(st, thread_id, user)
    st.sessions.get_live(thread_id)  # 410 if expired
    if row.status != "waiting_followup":
        raise HTTPException(409, f"session is {row.status}, not waiting for a follow-up")
    try:
        st.runner.claim(thread_id)
    except Busy:
        raise HTTPException(409, "a run is already active") from None
    followups = [
        i["interrupt_id"]
        for i in pending_interrupts(st, thread_id)
        if i.get("type") == "followup_required"
    ]
    if detect_mode(body.message) == "fix":
        st.sessions.set_status(thread_id, row.status, "fix")
    resume = {i: body.message for i in followups} if followups else body.message
    bg.add_task(st.runner.run, thread_id, st.runner.resume_command(resume))
    return {"status": "running"}


@router.post("/sessions/{thread_id}/decisions", status_code=202)
def post_decision(
    thread_id: str, body: DecisionIn, bg: BackgroundTasks, st: St, user: User
) -> dict[str, str]:
    row = owned_session(st, thread_id, user)  # only the owner may decide (403)
    st.sessions.get_live(thread_id)  # 410
    try:
        st.runner.claim(thread_id)
    except Busy:
        raise HTTPException(409, "a run is already active") from None
    try:
        approvals = [
            i for i in pending_interrupts(st, thread_id) if i.get("type") == "approval_required"
        ]
        if row.status != "waiting_approval" or not approvals:
            raise HTTPException(409, "no approval is pending")
        pending = next((i for i in approvals if i["action_id"] == body.action_id), None)
        if pending is None or pending["kind"] != body.kind:
            raise HTTPException(409, "that approval is not pending")
        if st.ledger.decision(body.action_id, body.kind) is not None:
            raise HTTPException(409, "already decided")
        if (
            pending.get("risk_level") == "high"
            and body.decision == "approve"
            and body.confirm != body.action_id[-6:]
        ):
            raise HTTPException(422, "high-risk action: type the confirmation code on the card")
    except HTTPException:
        st.runner.release(thread_id)  # release the claim we just took
        raise
    bg.add_task(
        st.runner.run,
        thread_id,
        st.runner.resume_command(
            {pending["interrupt_id"]: {"decision": body.decision, "decided_by": user.id}}
        ),
    )
    return {"status": "running"}
