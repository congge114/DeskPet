from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import logging
import math
import time
from typing import Any, Literal

from core.config import ConfigManager
from core.events import EventBus

PomodoroPhase = Literal["idle", "focus", "short_break", "long_break"]
logger = logging.getLogger(__name__)


class PomodoroManager:
    def __init__(
        self,
        config: ConfigManager,
        event_bus: EventBus,
        on_focus_complete: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self._config = config
        self._bus = event_bus
        self._on_focus_complete = on_focus_complete
        self._phase: PomodoroPhase = "idle"
        self._running = False
        self._paused = False
        self._total_sec = 25 * 60
        self._remaining_sec = 25 * 60
        self._ends_at: float | None = None
        self._completed_sessions = 0
        self._task_label = ""
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()

    def _duration_for(self, phase: PomodoroPhase) -> int:
        settings = self._config.load()
        if phase == "short_break":
            return settings.pomodoro_short_break_min * 60
        if phase == "long_break":
            return settings.pomodoro_long_break_min * 60
        return settings.pomodoro_focus_min * 60

    def _current_remaining(self, now: float | None = None) -> int:
        if not self._running or self._paused or self._ends_at is None:
            return max(0, int(self._remaining_sec))
        current = time.monotonic() if now is None else now
        return max(0, int(math.ceil(self._ends_at - current)))

    @property
    def is_focusing(self) -> bool:
        return self._running and not self._paused and self._phase == "focus"

    def status(self, now: float | None = None) -> dict[str, Any]:
        remaining = self._current_remaining(now)
        total = max(1, self._total_sec)
        progress = 0.0 if self._phase == "idle" else round(max(0.0, min(1.0, 1.0 - remaining / total)), 4)
        return {
            "phase": self._phase,
            "running": self._running,
            "paused": self._paused,
            "remaining_sec": remaining,
            "total_sec": self._total_sec,
            "progress": progress,
            "completed_sessions": self._completed_sessions,
            "task_label": self._task_label,
        }

    def _ensure_loop(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._ticker(), name="DeskPet pomodoro ticker")

    async def _ticker(self) -> None:
        try:
            while True:
                await asyncio.sleep(1.0)
                completed = await self.step()
                if not self._running or self._paused:
                    if not completed:
                        break
                    if not self._running:
                        break
        except asyncio.CancelledError:
            return

    async def step(self, now: float | None = None) -> bool:
        async with self._lock:
            if not self._running or self._paused or self._ends_at is None:
                return False
            remaining = self._current_remaining(now)
            self._remaining_sec = remaining
            if remaining > 0:
                await self._bus.publish("pomodoro.updated", self.status(now))
                return False
            finished_phase = self._phase
            settings = self._config.load()
            if finished_phase == "focus":
                self._completed_sessions += 1
                next_phase: PomodoroPhase = (
                    "long_break"
                    if self._completed_sessions % settings.pomodoro_long_break_interval == 0
                    else "short_break"
                )
            else:
                next_phase = "focus"
            self._phase = "idle"
            self._running = False
            self._paused = False
            self._ends_at = None
            self._total_sec = self._duration_for(next_phase)
            self._remaining_sec = self._total_sec
            snapshot = self.status(now)
            await self._bus.publish(
                "pomodoro.completed",
                {**snapshot, "finished_phase": finished_phase, "next_phase": next_phase},
            )
            await self._bus.publish("pomodoro.updated", snapshot)
            if finished_phase == "focus" and self._on_focus_complete is not None:
                try:
                    await self._on_focus_complete()
                except Exception:
                    logger.exception("Pomodoro focus completion callback failed")
            return True

    async def start(
        self,
        phase: PomodoroPhase = "focus",
        duration_min: int | None = None,
        task_label: str | None = None,
    ) -> dict[str, Any]:
        if phase == "idle":
            phase = "focus"
        async with self._lock:
            total = duration_min * 60 if duration_min is not None else self._duration_for(phase)
            self._phase = phase
            self._total_sec = max(1, total)
            self._remaining_sec = self._total_sec
            self._running = True
            self._paused = False
            self._ends_at = time.monotonic() + self._total_sec
            if task_label is not None:
                self._task_label = task_label.strip()[:60]
            self._ensure_loop()
            snapshot = self.status()
            await self._bus.publish("pomodoro.updated", snapshot)
            return snapshot

    async def pause(self) -> dict[str, Any]:
        async with self._lock:
            if self._running and not self._paused:
                self._remaining_sec = self._current_remaining()
                self._paused = True
                self._ends_at = None
            snapshot = self.status()
            await self._bus.publish("pomodoro.updated", snapshot)
            return snapshot

    async def resume(self) -> dict[str, Any]:
        async with self._lock:
            if self._running and self._paused and self._remaining_sec > 0:
                self._paused = False
                self._ends_at = time.monotonic() + self._remaining_sec
                self._ensure_loop()
            snapshot = self.status()
            await self._bus.publish("pomodoro.updated", snapshot)
            return snapshot

    async def skip(self) -> dict[str, Any]:
        async with self._lock:
            if self._phase == "focus":
                next_phase: PomodoroPhase = "short_break"
            else:
                next_phase = "focus"
            self._phase = "idle"
            self._running = False
            self._paused = False
            self._ends_at = None
            self._total_sec = self._duration_for(next_phase)
            self._remaining_sec = self._total_sec
            snapshot = self.status()
            await self._bus.publish("pomodoro.updated", snapshot)
            return snapshot

    async def reset(self) -> dict[str, Any]:
        async with self._lock:
            self._phase = "idle"
            self._running = False
            self._paused = False
            self._ends_at = None
            self._total_sec = self._duration_for("focus")
            self._remaining_sec = self._total_sec
            snapshot = self.status()
            await self._bus.publish("pomodoro.updated", snapshot)
            return snapshot

    async def on_config_updated(self) -> None:
        async with self._lock:
            if not self._running and self._phase == "idle":
                self._total_sec = self._duration_for("focus")
                self._remaining_sec = self._total_sec
                await self._bus.publish("pomodoro.updated", self.status())

    async def close(self) -> None:
        task = self._task
        self._task = None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
