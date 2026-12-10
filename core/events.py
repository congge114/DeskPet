from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import AsyncIterator
from typing import Any
import uuid

from core.models import EventEnvelope, utc_now


class EventBus:
    """In-memory event replay and fanout within one asyncio event loop."""

    def __init__(self) -> None:
        self.boot_id = uuid.uuid4().hex[:12]
        self._seq = 0
        self._history: deque[EventEnvelope] = deque(maxlen=200)
        self._subscribers: set[asyncio.Queue[EventEnvelope]] = set()

    async def publish(self, event: str, payload: dict[str, Any]) -> EventEnvelope:
        self._seq += 1
        envelope = EventEnvelope(
            seq=self._seq, event=event, timestamp=utc_now(), payload=payload, boot_id=self.boot_id,
        )
        self._history.append(envelope)
        for queue in list(self._subscribers):
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(envelope)
        return envelope

    async def subscribe(self, last_seq: int = 0) -> AsyncIterator[EventEnvelope]:
        queue: asyncio.Queue[EventEnvelope] = asyncio.Queue(maxsize=200)
        last_seen_seq = last_seq
        replay = list(self._history)
        self._subscribers.add(queue)
        try:
            for envelope in replay:
                if envelope.seq > last_seen_seq:
                    last_seen_seq = envelope.seq
                    yield envelope
            while True:
                envelope = await queue.get()
                if envelope.seq > last_seen_seq:
                    last_seen_seq = envelope.seq
                    yield envelope
        finally:
            self._subscribers.discard(queue)
