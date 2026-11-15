"""Password hashing and JWT helpers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt


def hash_password(password: str, rounds: int = 12) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds)).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


def make_token(secret: str, user_id: int, role: str, hours: int = 12) -> str:
    exp = datetime.now(UTC) + timedelta(hours=hours)
    return jwt.encode({"sub": str(user_id), "role": role, "exp": exp}, secret, algorithm="HS256")


def decode_token(secret: str, token: str) -> dict[str, Any] | None:
    try:
        data = jwt.decode(token, secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    return {"id": int(data["sub"]), "role": data["role"]}
