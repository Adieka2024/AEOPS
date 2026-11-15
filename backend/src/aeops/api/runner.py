"""Runs the engine graph in the background, one active run per thread_id."""

from __future__ import annotations

import threading
from typing import Any

from langgraph.types import Command

from aeops.errors import AeopsError
from aeops.persistence.sessions import SessionRepo
from aeops.plugins.context import Runtime
from aeops.plugins.workspace import cleanup_session


class Busy(Exception):
    pass


class Runner:
    def __init__(self, graph: Any, rt: Runtime, sessions: SessionRepo) -> None:
        self.graph, self.rt, self.sessions = graph, rt, sessions
        self._active: set[str] = set()
        self._lock = threading.Lock()

    def claim(self, thread_id: str) -> None:
        with self._lock:
            if thread_id in self._active:
                raise Busy(thread_id)
            self._active.add(thread_id)

    def release(self, thread_id: str) -> None:
        with self._lock:
            self._active.discard(thread_id)

    def _cleanup(self, thread_id: str) -> None:
        """Only called when the whole session is terminal, never per plugin or while waiting."""
        try:
            cleanup_session(self.rt.artifacts_dir, thread_id)
        except OSError:
            self.rt.audit.append(thread_id, "cleanup_failed", {})

    def is_active(self, thread_id: str) -> bool:
        return thread_id in self._active

    def run(self, thread_id: str, payload: Any) -> None:
        """Call after claim(); always releases the claim."""
        cfg = {"configurable": {"thread_id": thread_id}}
        ev = self.rt.events
        try:
            self.sessions.set_status(thread_id, "running")
            result = self.graph.invoke(payload, cfg)
            pcx = result.get("plugin_context", {})
            fixed = any(v.get("mode") == "fix" for v in pcx.values())
            mode = "fix" if fixed or result.get("mode") == "fix" else None  # None: keep current
            usage = getattr(self.rt.llm, "token_usage", lambda: {})()
            if usage.get("input", 0) + usage.get("output", 0) > 0:
                self.rt.audit.append(thread_id, "token_usage", usage)
            if result.get("__interrupt__"):
                kinds = []
                for itr in result["__interrupt__"]:
                    p = itr.value
                    ev.emit(thread_id, p["type"], {k: v for k, v in p.items() if k != "type"})
                    kinds.append(p["type"])
                status = "waiting_approval" if "approval_required" in kinds else "waiting_followup"
                self.sessions.set_status(thread_id, status, mode)
            else:
                for text in result.get("replies", []):
                    ev.emit(thread_id, "reply", {"text": text})
                self.sessions.set_status(thread_id, "done", mode)
                self._cleanup(thread_id)
                ev.emit(thread_id, "closed", {"status": "done"})
        except AeopsError as exc:
            self.rt.audit.append(thread_id, "error", {"type": type(exc).__name__})
            ev.emit(thread_id, "error", {"code": type(exc).__name__, "message": str(exc)})
            self.sessions.set_status(thread_id, "failed")
            self._cleanup(thread_id)
            ev.emit(thread_id, "closed", {"status": "failed"})
        except Exception as exc:  # never leak internals or secrets to clients
            self.rt.audit.append(thread_id, "error", {"type": type(exc).__name__})
            ev.emit(thread_id, "error", {"code": "internal", "message": "internal error"})
            self.sessions.set_status(thread_id, "failed")
            self._cleanup(thread_id)
            ev.emit(thread_id, "closed", {"status": "failed"})
        finally:
            with self._lock:
                self._active.discard(thread_id)

    @staticmethod
    def resume_command(value: Any) -> Command[Any]:
        return Command(resume=value)
