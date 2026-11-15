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
from aeops.persistence.models import PluginRow
from aeops.persistence.repos import (
    activate_plugin,
    deactivate_plugin,
    grant_permissions,
    install_plugin,
    lifecycle_status,
    record_validation,
)
from aeops.plugins.base import ValidationResult
from aeops.plugins.context import ToolContext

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
    with st.sf() as s:
        row = s.get(PluginRow, name)
        creds = st.rt.secrets.names(name)
        status = lifecycle_status(row, m, creds) if row else "available"
        return {
            **m.model_dump(exclude={"adapter"}),
            "enabled": st.rt.registry.is_enabled(name),
            "status": status,
            "installed": bool(row and row.installed),
            "credentials_set": creds,
            "granted_permissions": sorted(st.rt.registry.granted(name)),
            "permissions_reviewed": bool(row and row.permissions_reviewed),
            "validated_at": row.validated_at.isoformat() if row and row.validated_at else None,
            "validation_detail": row.validation_detail if row else None,
            "tools": [t.model_dump() for t in st.rt.registry.tools(name)],
        }


def _known(st: AppState, name: str) -> None:
    if name not in st.rt.registry.names():
        raise HTTPException(404, "no such plugin")


@router.get("/plugins")
def list_plugins(st: St, _: Annotated[CurrentUser, Depends(current_user)]) -> list[dict[str, Any]]:
    return [_plugin_view(st, n) for n in st.rt.registry.names()]


@router.post("/plugins/{name}/install")
def install(name: str, st: St, _: Annotated[CurrentUser, Depends(admin_user)]) -> dict[str, Any]:
    _known(st, name)
    install_plugin(st.sf, name)
    return _plugin_view(st, name)


@router.put("/plugins/{name}/permissions")
def put_permissions(
    name: str, body: dict[str, list[str]], st: St, _: Annotated[CurrentUser, Depends(admin_user)]
) -> dict[str, Any]:
    _known(st, name)
    grant_permissions(st.sf, st.rt.registry, name, body.get("granted", []))
    return _plugin_view(st, name)


@router.post("/plugins/{name}/validate")
def validate(name: str, st: St, _: Annotated[CurrentUser, Depends(admin_user)]) -> dict[str, Any]:
    """Read-only connection check. Only the error type is stored or returned."""
    _known(st, name)
    adapter = st.rt.registry.get(name)
    fn = getattr(adapter, "validate", None)
    missing = [c for c in adapter.manifest.required_credentials if not st.rt.secrets.get(name, c)]
    if missing:
        result = ValidationResult(ok=False, detail="missing credentials")
    elif fn is None:
        result = ValidationResult(ok=True, detail="no connection to check")
    else:
        try:
            result = fn(ToolContext(st.rt, "validate", name))
        except Exception as exc:  # noqa: BLE001
            result = ValidationResult(ok=False, detail=type(exc).__name__)
    record_validation(st.sf, name, result.ok, result.detail)
    return _plugin_view(st, name)


@router.post("/plugins/{name}/enable")
def enable(name: str, st: St, _: Annotated[CurrentUser, Depends(admin_user)]) -> dict[str, Any]:
    """Activate: requires installed, credentials, reviewed permissions and a passing validation."""
    _known(st, name)
    activate_plugin(st.sf, st.rt.registry, name, st.rt.secrets.names(name))
    return _plugin_view(st, name)


@router.post("/plugins/{name}/disable")
def disable(name: str, st: St, _: Annotated[CurrentUser, Depends(admin_user)]) -> dict[str, Any]:
    _known(st, name)
    deactivate_plugin(st.sf, st.rt.registry, name)
    return _plugin_view(st, name)


@router.put("/plugins/{name}/credentials")
def put_credentials(
    name: str,
    body: dict[str, str],
    st: St,
    _: Annotated[CurrentUser, Depends(admin_user)],
) -> dict[str, list[str]]:
    _known(st, name)
    with st.sf() as s:
        row = s.get(PluginRow, name)
        if row is None or not row.installed:
            raise HTTPException(409, "install the plugin first")
    m = st.rt.registry.manifest(name)
    allowed = set(m.required_credentials) | set(m.optional_credentials)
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
