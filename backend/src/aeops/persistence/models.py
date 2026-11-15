"""Tables from docs/database.md."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from aeops.persistence.db import Base, utcnow


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(16), default="user")  # user | admin


class SessionRow(Base):
    __tablename__ = "sessions"
    thread_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    mode: Mapped[str] = mapped_column(String(16), default="diagnose_only")
    status: Mapped[str] = mapped_column(String(24), default="running")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    __table_args__ = (Index("ix_sessions_user_created", "user_id", "created_at"),)


class PluginRow(Base):
    __tablename__ = "plugins"
    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    keywords: Mapped[list[str]] = mapped_column(JSON)
    required_credentials: Mapped[list[str]] = mapped_column(JSON)
    permissions: Mapped[list[str]] = mapped_column(JSON)
    enabled: Mapped[bool] = mapped_column(default=True)  # "active"
    version: Mapped[str] = mapped_column(String(16))
    installed: Mapped[bool] = mapped_column(default=False)
    permissions_reviewed: Mapped[bool] = mapped_column(default=False)
    granted_permissions: Mapped[list[str]] = mapped_column(JSON, default=list)
    validated_at: Mapped[datetime | None] = mapped_column(default=None)
    validation_detail: Mapped[str | None] = mapped_column(String(120), default=None)


class PluginRun(Base):
    __tablename__ = "plugin_runs"
    run_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    thread_id: Mapped[str] = mapped_column(ForeignKey("sessions.thread_id"))
    plugin_name: Mapped[str] = mapped_column(ForeignKey("plugins.name"))
    stage: Mapped[str | None] = mapped_column(String(16), default=None)
    diagnosis_ref: Mapped[str | None] = mapped_column(default=None)
    fingerprint: Mapped[str | None] = mapped_column(default=None)


class ActionRow(Base):
    __tablename__ = "actions"
    action_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("plugin_runs.run_id"))
    description: Mapped[str]
    risk_level: Mapped[str] = mapped_column(String(8))
    resources: Mapped[list[str]] = mapped_column(JSON)
    revert_action: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    revertible: Mapped[bool] = mapped_column(default=True)
    status: Mapped[str] = mapped_column(String(16), default="proposed")
    __table_args__ = (Index("ix_actions_run", "run_id"),)


class ApprovalRow(Base):
    __tablename__ = "approvals"
    approval_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    action_id: Mapped[str] = mapped_column(ForeignKey("actions.action_id"))
    kind: Mapped[str] = mapped_column(String(8))  # execute | revert
    decision: Mapped[str] = mapped_column(String(8))  # approve | reject
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), default=None)
    decided_at: Mapped[datetime] = mapped_column(default=utcnow)
    __table_args__ = (UniqueConstraint("action_id", "kind", name="uq_approval_action_kind"),)


class AuditRow(Base):
    __tablename__ = "audit_log"
    log_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    thread_id: Mapped[str] = mapped_column(ForeignKey("sessions.thread_id"))
    action_id: Mapped[str | None] = mapped_column(ForeignKey("actions.action_id"), default=None)
    event: Mapped[str] = mapped_column(String(32))
    detail: Mapped[dict[str, Any]] = mapped_column(JSON)
    ts: Mapped[datetime] = mapped_column(default=utcnow)
    __table_args__ = (Index("ix_audit_thread_ts", "thread_id", "ts"),)
