"""FastAPI application factory. Run: uvicorn aeops.api.main:create_app --factory"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from aeops.api import ws
from aeops.api.auth import hash_password
from aeops.api.deps import AppState, pending_interrupts
from aeops.api.events import EventHub
from aeops.api.routes import core, sessions
from aeops.api.runner import Runner
from aeops.app import build_registry, wire_services
from aeops.config import Settings, get_settings
from aeops.core.engine import build_engine
from aeops.errors import (
    AlreadyDecided,
    ConfigError,
    LifecycleError,
    MissingCredential,
    NotApproved,
    SessionExpired,
)
from aeops.llm.client import LLMClient
from aeops.persistence.checkpointer import make_checkpointer
from aeops.persistence.db import make_engine, make_session_factory, migrate
from aeops.persistence.repos import SqlAudit, SqlLedger, UserRepo, sync_plugins
from aeops.persistence.sessions import SessionRepo
from aeops.plugins.context import Runtime
from aeops.plugins.registry import PluginRegistry
from aeops.plugins.workspace import cleanup_session


def check_production_config(s: Settings) -> None:
    if s.app_env != "production":
        return
    problems = []
    if s.jwt_secret == "change-me-dev-only" or len(s.jwt_secret) < 32:
        problems.append("JWT_SECRET must be set to a random value of at least 32 characters")
    if s.admin_password in ("change-me", "") or len(s.admin_password) < 10:
        problems.append("ADMIN_PASSWORD must be set (at least 10 characters)")
    if problems:
        raise ConfigError("; ".join(problems) + " (or set APP_ENV=dev for local use)")


def build_state(
    settings: Settings, registry: PluginRegistry | None = None, llm: Any = None
) -> AppState:
    check_production_config(settings)
    migrate(settings.database_url)
    sf = make_session_factory(make_engine(settings.database_url))
    reg = registry or build_registry(
        {p.strip() for p in settings.bootstrap_plugins.split(",") if p.strip()},
        [Path(d.strip()) for d in settings.plugin_dirs.split(",") if d.strip()],
    )
    sync_plugins(sf, reg)
    hub = EventHub()
    ledger, audit = SqlLedger(sf), SqlAudit(sf)
    rt = Runtime(
        registry=reg,
        ledger=ledger,
        audit=audit,
        events=hub,
        artifacts_dir=Path(settings.artifacts_dir),
        llm=llm or LLMClient(settings),
    )
    rt.approval_ttl_minutes = settings.approval_ttl_minutes
    wire_services(rt, settings)
    graph = build_engine(rt, make_checkpointer(settings.checkpoint_path))
    sessions_repo = SessionRepo(sf, settings.session_ttl_hours)
    users = UserRepo(sf)
    if users.by_username(settings.admin_username) is None:
        users.create(
            settings.admin_username,
            hash_password(settings.admin_password, settings.bcrypt_rounds),
            "admin",
        )
    return AppState(
        settings,
        sf,
        rt,
        graph,
        sessions_repo,
        users,
        hub,
        Runner(graph, rt, sessions_repo),
        ledger,
        audit,
    )


def reconcile_sessions(state: AppState) -> int:
    """A crash can leave a session stuck 'running'; rebuild its status from the checkpoint."""
    fixed = 0
    for tid in state.sessions.running_ids():
        if state.runner.is_active(tid):
            continue
        kinds = [i.get("type") for i in pending_interrupts(state, tid)]
        if "approval_required" in kinds:
            status = "waiting_approval"
        elif "followup_required" in kinds:
            status = "waiting_followup"
        else:
            status = "failed"  # interrupted mid-run with nothing to resume; start again
        state.sessions.set_status(tid, status)
        fixed += 1
    return fixed


def sweep_workspaces(state: AppState) -> int:
    """Delete leftover workspaces of finished sessions (crash before cleanup). Waiting and running
    sessions are never touched: a paused approval needs its workspace after a restart."""
    removed = 0
    for tid in state.sessions.ids_with_status(("done", "failed", "expired")):
        removed += cleanup_session(state.rt.artifacts_dir, tid)
    return removed


def create_app(
    settings: Settings | None = None, registry: PluginRegistry | None = None, llm: Any = None
) -> FastAPI:
    state = build_state(settings or get_settings(), registry, llm)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        state.hub.loop = asyncio.get_running_loop()
        state.sessions.sweep_expired()
        reconcile_sessions(state)
        sweep_workspaces(state)
        yield

    app = FastAPI(title="AEOps", lifespan=lifespan)
    app.state.aeops = state
    app.include_router(core.router, prefix="/api")
    app.include_router(sessions.router, prefix="/api")
    app.include_router(ws.router, prefix="/api")

    def _handler(code: int):  # type: ignore[no-untyped-def]
        async def h(_: Request, exc: Exception) -> JSONResponse:
            return JSONResponse({"detail": str(exc)}, status_code=code)

        return h

    app.add_exception_handler(NotApproved, _handler(403))
    app.add_exception_handler(SessionExpired, _handler(410))
    app.add_exception_handler(AlreadyDecided, _handler(409))
    app.add_exception_handler(MissingCredential, _handler(422))
    app.add_exception_handler(LifecycleError, _handler(409))
    return app
