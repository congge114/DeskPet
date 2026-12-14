from __future__ import annotations

import asyncio
import logging
import time

from core.config import ConfigManager
from core.events import EventBus

logger = logging.getLogger(__name__)


class WakeMonitor:
    def __init__(
        self, config_manager: ConfigManager, event_bus: EventBus, *,
        poll_interval_sec=30.0, drift_threshold_sec=120.0, cooldown_sec=180.0,
        wall_clock=time.time, mono_clock=time.monotonic,
    ) -> None:
        self._config_manager = config_manager
        self._event_bus = event_bus
        self._poll_interval_sec = poll_interval_sec
        self._drift_threshold_sec = drift_threshold_sec
        self._cooldown_sec = cooldown_sec
        self._wall_clock = wall_clock
        self._mono_clock = mono_clock
        self._prev_wall = wall_clock()
        self._prev_mono = mono_clock()
        self._last_wake: float | None = None
        self._publish_lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._task is None or self._task.done():
            self._prev_wall = self._wall_clock()
            self._prev_mono = self._mono_clock()
            self._task = asyncio.create_task(self._poll())

    async def close(self) -> None:
        task = self._task
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        finally:
            if self._task is task:
                self._task = None

    def check_once(self) -> int | None:
        wall, mono = self._wall_clock(), self._mono_clock()
        drift = (wall - self._prev_wall) - (mono - self._prev_mono)
        self._prev_wall, self._prev_mono = wall, mono
        return int(drift) if drift >= self._drift_threshold_sec else None

    async def trigger_wake(
        self, slept_sec: int, *, source: str = "sleep_resume", force: bool = False,
    ) -> bool:
        async with self._publish_lock:
            now = self._mono_clock()
            if self._last_wake is not None and now - self._last_wake < self._cooldown_sec:
                return False
            if not force and not self._config_manager.load().pet_wake_greeting_enabled:
                return False
            await self._event_bus.publish("system.wake", {
                "slept_sec": max(0, int(slept_sec)),
                "source": source,
            })
            self._last_wake = now
            return True

    async def _poll(self) -> None:
        while True:
            await asyncio.sleep(self._poll_interval_sec)
            try:
                slept_sec = self.check_once()
                if slept_sec is not None:
                    await self.trigger_wake(slept_sec)
            except Exception:
                logger.exception("Could not check for system wake")
