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
    )


def main() -> None:
    ap = argparse.ArgumentParser(prog="aeops")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("chat")
    c.add_argument("--repo", required=True)
    c.add_argument("--message")
    args = ap.parse_args()
    if args.cmd == "chat":
        chat(args.repo, args.message)


if __name__ == "__main__":
    main()
