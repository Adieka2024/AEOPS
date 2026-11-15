"""Auth, health, plugins, audit."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text

from aeops.api.auth import make_token, verify_password
from aeops.api.deps import (
    AppState,
    CurrentUser,
    admin_user,
    current_user,
    get_app_state,
)
from aeops.api.schemas import LoginIn, LoginOut
from aeops.persistence.repos import set_plugin_enabled

router = APIRouter()
St = Annotated[AppState, Depends(get_app_state)]


@router.post("/auth/login", response_model=LoginOut)
def login(body: LoginIn, st: St) -> LoginOut:
    u = st.users.by_username(body.username)
    if u is None or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "bad credentials")
    return LoginOut(token=make_token(st.settings.jwt_secret, u.id, u.role), role=u.role)


@router.get("/health")
def health(st: St) -> dict[str, str]:
    try:
        with st.sf() as s:
            s.execute(text("SELECT 1"))
        db = "ok"
    except Exception:
        db = "down"
    return {
        "status": "ok" if db == "ok" else "degraded",
        "vault": st.settings.secret_provider,
        "qdrant": "local" if st.rt.recall is not None else "off",
        "db": db,
    }


def _plugin_view(st: AppState, name: str) -> dict[str, Any]:
    m = st.rt.registry.manifest(name)
    return {
        **m.model_dump(),
        "enabled": st.rt.registry.is_enabled(name),
        "credentials_set": st.rt.secrets.names(name),
    }


@router.get("/plugins")
def list_plugins(st: St, _: Annotated[CurrentUser, Depends(current_user)]) -> list[dict[str, Any]]:
    return [_plugin_view(st, n) for n in st.rt.registry.names()]


@router.post("/plugins/{name}/enable")
def enable(name: str, st: St, _: Annotated[CurrentUser, Depends(admin_user)]) -> dict[str, Any]:
    return _toggle(st, name, True)


@router.post("/plugins/{name}/disable")
def disable(name: str, st: St, _: Annotated[CurrentUser, Depends(admin_user)]) -> dict[str, Any]:
    return _toggle(st, name, False)


def _toggle(st: AppState, name: str, on: bool) -> dict[str, Any]:
    try:
        set_plugin_enabled(st.sf, st.rt.registry, name, on)
    except KeyError:
        raise HTTPException(404, "no such plugin") from None
    return _plugin_view(st, name)


@router.put("/plugins/{name}/credentials")
def put_credentials(
    name: str,
    body: dict[str, str],
    st: St,
    _: Annotated[CurrentUser, Depends(admin_user)],
) -> dict[str, list[str]]:
    if name not in st.rt.registry.names():
        raise HTTPException(404, "no such plugin")
    allowed = set(st.rt.registry.manifest(name).required_credentials)
    unknown = set(body) - allowed
    if unknown:
        raise HTTPException(422, f"unknown credential names: {sorted(unknown)}")
    if st.settings.app_env == "production" and not getattr(st.rt.secrets, "persistent", True):
        raise HTTPException(
            409,
            "credentials would be lost on restart: use SECRET_PROVIDER=file (SECRETS_KEY) or vault",
        )
    st.rt.secrets.put(name, body)  # values go to the provider (Vault) and are never echoed
    return {"set": st.rt.secrets.names(name)}


@router.get("/audit")
def audit(
    thread_id: str, st: St, user: Annotated[CurrentUser, Depends(current_user)]
) -> list[dict[str, Any]]:
    row = st.sessions.get(thread_id)
    if row is None:
        raise HTTPException(404, "no such session")
    if row.user_id != user.id and user.role != "admin":
        raise HTTPException(403, "not your session")
    return st.audit.rows(thread_id)
