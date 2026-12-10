from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(UTC)


class EventEnvelope(BaseModel):
    seq: int = Field(ge=0)
    event: str
    timestamp: datetime
    payload: dict[str, Any] = Field(default_factory=dict)
    boot_id: str | None = None
