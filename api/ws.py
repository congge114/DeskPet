from __future__ import annotations

import asyncio
from typing import Annotated

from anyio import CancelScope
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from core.events import EventBus
from core.models import EventEnvelope, utc_now

router = APIRouter()
_HEARTBEAT_SECONDS = 15


@router.websocket("/ws/events")
async def events(
    websocket: WebSocket, last_seq: Annotated[int, Query(ge=0)] = 0,
) -> None:
    origin = websocket.headers.get("origin")
    sec_fetch_site = websocket.headers.get("sec-fetch-site")
    expected_scheme = "https" if websocket.url.scheme == "wss" else "http"
    expected_origin = f"{expected_scheme}://{websocket.url.netloc}"
    if sec_fetch_site == "cross-site" or (
        origin is not None and origin.rstrip("/") != expected_origin
    ):
        await websocket.close(code=1008)
        return
    bus: EventBus = websocket.app.state.services.event_bus
    await websocket.accept()
    stream = bus.subscribe(last_seq=last_seq)
    pending_event = asyncio.ensure_future(anext(stream))
    pending_receive = asyncio.create_task(websocket.receive())
    last_sent = last_seq
    try:
        while True:
            done, _ = await asyncio.wait(
                {pending_event, pending_receive}, timeout=_HEARTBEAT_SECONDS,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if pending_receive in done:
                message = pending_receive.result()
                if message["type"] == "websocket.disconnect":
                    break
                pending_receive = asyncio.create_task(websocket.receive())
            if pending_event in done:
                envelope = pending_event.result()
                await websocket.send_json(envelope.model_dump(mode="json"))
                last_sent = envelope.seq
                pending_event = asyncio.ensure_future(anext(stream))
            if not done:
                heartbeat = EventEnvelope(
                    seq=last_sent, event="heartbeat", timestamp=utc_now(), payload={}, boot_id=bus.boot_id,
                )
                await websocket.send_json(heartbeat.model_dump(mode="json"))
    except (WebSocketDisconnect, OSError, asyncio.CancelledError):
        pass
    finally:
        pending_event.cancel()
        pending_receive.cancel()
        with CancelScope(shield=True):
            await asyncio.gather(pending_event, pending_receive, return_exceptions=True)
            await stream.aclose()
