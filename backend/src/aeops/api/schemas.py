from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str
    password: str


class LoginOut(BaseModel):
    token: str
    role: str


class SessionIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    target: dict[str, Any] | None = None


class MessageIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class DecisionIn(BaseModel):
    action_id: str
    kind: Literal["execute", "revert"]
    decision: Literal["approve", "reject"]
    confirm: str | None = None  # high-risk approvals: last 6 characters of action_id
