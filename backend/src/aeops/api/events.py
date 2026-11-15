"""In-process event hub: engine events -> WebSocket subscribers (with replay buffer)."""

from __future__ import annotations

import asyncio
import threading
from datetime import UTC, datetime
from typing import Any


class EventHub:
    def __init__(self, buffer_size: int = 500) -> None:
        self._buf: dict[str, list[dict[str, Any]]] = {}
        self._subs: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}
        self._seq: dict[str, int] = {}
        self._lock = threading.Lock()
        self._size = buffer_size
        self.loop: asyncio.AbstractEventLoop | None = None

    def emit(self, thread_id: str, type: str, data: dict[str, Any]) -> None:
        with self._lock:
            seq = self._seq.get(thread_id, 0) + 1
            self._seq[thread_id] = seq
            ev = {
                "seq": seq,
                "type": type,
                "thread_id": thread_id,
                "ts": datetime.now(UTC).isoformat(),
                "data": data,
            }
            buf = self._buf.setdefault(thread_id, [])
            buf.append(ev)
            del buf[: -self._size]
            subs = list(self._subs.get(thread_id, ()))
        for q in subs:
            if self.loop is not None:
                self.loop.call_soon_threadsafe(q.put_nowait, ev)

    def subscribe(self, thread_id: str) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        with self._lock:
            self._subs.setdefault(thread_id, set()).add(q)
        return q

    def unsubscribe(self, thread_id: str, q: asyncio.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._subs.get(thread_id, set()).discard(q)

    def history(self, thread_id: str, since: int = 0) -> list[dict[str, Any]]:
        with self._lock:
            return [e for e in self._buf.get(thread_id, []) if e["seq"] > since]
