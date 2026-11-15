"""WebSocket: one event stream per session. Auth via ?token=."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from aeops.api.auth import decode_token

router = APIRouter()


@router.websocket("/ws/sessions/{thread_id}")
async def session_events(ws: WebSocket, thread_id: str, token: str = "", since: int = 0) -> None:
    st = ws.app.state.aeops
    user = decode_token(st.settings.jwt_secret, token)
    if user is None:
        await ws.close(code=4401)
        return
    row = st.sessions.get(thread_id)
    if row is None or row.user_id != user["id"]:
        await ws.close(code=4403)
        return
    await ws.accept()
    q = st.hub.subscribe(thread_id)
    try:
        last = since
        for ev in st.hub.history(thread_id, since):
            await ws.send_json(ev)
            last = ev["seq"]
        while True:
            ev = await q.get()
            if ev["seq"] > last:
                await ws.send_json(ev)
                last = ev["seq"]
    except (WebSocketDisconnect, asyncio.CancelledError):
        pass
    finally:
        st.hub.unsubscribe(thread_id, q)
