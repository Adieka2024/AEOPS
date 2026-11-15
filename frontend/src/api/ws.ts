import { useEffect, useRef, useState } from "react";
import type { WsEvent } from "../types";
import { auth } from "./client";

/** One WebSocket per session. Reconnects with backoff; `onResync` refetches REST state. */
export function useSessionEvents(threadId: string | null, onResync: () => void) {
  const [events, setEvents] = useState<WsEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const last = useRef(0);
  const resync = useRef(onResync);
  resync.current = onResync;

  useEffect(() => {
    setEvents([]);
    last.current = 0;
    if (!threadId) return;
    let ws: WebSocket | null = null;
    let closed = false;
    let retry = 500;
    let timer: ReturnType<typeof setTimeout>;

    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(
        `${proto}://${location.host}/api/ws/sessions/${threadId}?token=${auth.token}&since=${last.current}`,
      );
      ws.onopen = () => {
        setConnected(true);
        retry = 500;
        resync.current(); // reconnect: GET /sessions/{id} restores any pending approval
      };
      ws.onmessage = (m) => {
        const ev = JSON.parse(m.data) as WsEvent;
        if (ev.seq <= last.current) return;
        last.current = ev.seq;
        setEvents((prev) => [...prev, ev]);
        resync.current();
      };
      ws.onclose = () => {
        setConnected(false);
        if (!closed) {
          timer = setTimeout(connect, retry);
          retry = Math.min(retry * 2, 8000);
        }
      };
    };
    connect();
    return () => {
      closed = true;
      clearTimeout(timer);
      ws?.close();
    };
  }, [threadId]);

  return { events, connected };
}
