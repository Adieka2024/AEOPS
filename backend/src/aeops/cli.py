"""Terminal client: ``aeops chat --repo PATH``."""

from __future__ import annotations

import argparse
import uuid
from collections.abc import Callable
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from aeops.app import build_runtime
from aeops.core.engine import build_engine
from aeops.plugins.workspace import cleanup_session


def render_card(p: dict[str, Any]) -> str:
    lines = [
        "=" * 60,
        f"APPROVAL REQUIRED ({p['kind']}) - plugin: {p['plugin']}",
        f"Action : {p['description']}",
        f"Reason : {p['reason']}",
        f"Risk   : {p['risk_level']}   Revertible: "
        + ("yes" if p["revertible"] else "NO (not_revertible)"),
        f"Touches: {', '.join(p['resources']) or '-'}",
        "-" * 60,
        p["diff_or_command"].rstrip(),
        "=" * 60,
    ]
    return "\n".join(lines)


def drive(
    graph: Any,
    thread_id: str,
    first: dict[str, Any],
    ask: Callable[[str], str],
    say: Callable[[str], None],
    user_id: int = 1,
    cleanup: Callable[[str], Any] | None = None,
) -> dict[str, Any]:
    cfg = {"configurable": {"thread_id": thread_id}}
    result = graph.invoke(first, cfg)
    while result.get("__interrupt__"):
        resume: dict[str, Any] = {}
        for itr in result["__interrupt__"]:
            p = itr.value
            if p["type"] == "followup_required":
                say(f"[{p['plugin']}] {p['question']}")
                resume[itr.id] = ask("you> ")
            else:
                say(render_card(p))
                ans = ask("Approve? [y/N] ").strip().lower()
                resume[itr.id] = {
                    "decision": "approve" if ans in ("y", "yes") else "reject",
                    "decided_by": user_id,
                }
        result = graph.invoke(Command(resume=resume), cfg)
    for line in result.get("replies", []):
        say(line)
    if cleanup is not None:
        cleanup(thread_id)  # the run is over: delete the workspace copies, keep patch and logs
    return result


def chat(repo: str, message: str | None = None) -> None:
    rt = build_runtime()
    graph = build_engine(rt, InMemorySaver())
    text = message or input("Describe the problem> ")
    tid = uuid.uuid4().hex
    drive(
        graph,
        tid,
        {
            "thread_id": tid,
            "user_id": 1,
            "user_input": text,
            "target": {"repo": repo},
            "plugin_context": {},
            "replies": [],
        },
        ask=input,
        say=print,
        cleanup=lambda t: cleanup_session(rt.artifacts_dir, t),
    )


def create_user(username: str, password: str, role: str = "user", settings: Any = None) -> int:
    """Create a login. There is deliberately no public sign-up endpoint."""
    from aeops.api.auth import hash_password
    from aeops.config import get_settings
    from aeops.persistence.db import make_engine, make_session_factory, migrate
    from aeops.persistence.repos import UserRepo

    s = settings or get_settings()
    if role not in ("user", "admin"):
        raise ValueError("role must be user or admin")
    if len(password) < 10:
        raise ValueError("password must be at least 10 characters")
    migrate(s.database_url)
    repo = UserRepo(make_session_factory(make_engine(s.database_url)))
    if repo.by_username(username) is not None:
        raise ValueError(f"user {username!r} already exists")
    return repo.create(username, hash_password(password, s.bcrypt_rounds), role)


def main() -> None:
    ap = argparse.ArgumentParser(prog="aeops")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("chat")
    c.add_argument("--repo", required=True)
    c.add_argument("--message")
    u = sub.add_parser("create-user", help="create a login (prompts for the password)")
    u.add_argument("username")
    u.add_argument("--admin", action="store_true")
    args = ap.parse_args()
    if args.cmd == "create-user":
        import getpass

        pw = getpass.getpass("Password (min 10 chars): ")
        if pw != getpass.getpass("Repeat: "):
            raise SystemExit("passwords differ")
        try:
            uid = create_user(args.username, pw, "admin" if args.admin else "user")
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        print(f"created user {args.username!r} (id {uid})")
        return
    if args.cmd == "chat":
        chat(args.repo, args.message)


if __name__ == "__main__":
    main()
