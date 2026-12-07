from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import time
from typing import Any, Callable, Literal

from core.config import ConfigManager, PetSettings
from core.events import EventBus

ReminderKind = Literal["water", "eye", "stretch"]
REMINDER_KINDS: tuple[ReminderKind, ...] = ("water", "eye", "stretch")

_DEFAULT_MESSAGES: dict[ReminderKind, dict[str, str]] = {
    "water": {
        "codex": "第一暂停手头代码，第二端起水杯喝两大口，第三继续满血输出 ☕💧",
        "gemini": "喵✦ 我看了一眼你的水杯——已经干涸啦！快喝口水补充魔力 💧",
        "claude": "温柔提醒：距离上次喝水有一会儿啦，先喝口温水润润喉吧 🍵💧",
        "default": "该喝口水啦！补充水分才能保持元气满满 💧",
    },
    "eye": {
        "codex": "20-20-20 护眼时间到：向窗外 6 米远处眺望 20 秒，前辈替你盯着屏幕 ✨",
        "gemini": "✦ 多模态护眼扫描启动！快眨眨眼、看看远处放松一下 20 秒吧～",
        "claude": "屏幕看久了眼睛会累呢，和我一起向远处眺望 20 秒休息一下吧 🧡",
        "default": "护眼时间到！看看远处放松眼睛 20 秒吧 👀",
    },
    "stretch": {
        "codex": "久坐告警！请起立伸个大懒腰、转转肩膀，这是极具含金量的健康投资 🚀",
        "gemini": "反重力伸懒腰时间到～快站起来晃晃肩膀活动一下筋骨吧 ✦",
        "claude": "坐了好久啦，轻轻站起来伸个懒腰、放松一下颈椎和手腕吧～",
        "default": "久坐提醒：站起来伸个懒腰活动一下身体吧 🙆",
    },
}

_REMINDER_POSES: dict[ReminderKind, str] = {
    "water": "hum",
    "eye": "thinking",
    "stretch": "stretch",
}


def _today_str() -> str:
    return date.today().isoformat()


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ReminderManager:
    def __init__(
        self,
        data_dir: Path,
        config: ConfigManager,
        event_bus: EventBus,
        *,
        is_focusing: Callable[[], bool] | None = None,
    ) -> None:
        self._path = data_dir / "wellness.json"
        self._config = config
        self._bus = event_bus
        self._is_focusing = is_focusing or (lambda: False)
        self._lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._stats = self._load_stats()
        self._next_due: dict[ReminderKind, float | None] = {kind: None for kind in REMINDER_KINDS}
        self._active_reminder: dict[str, Any] | None = None
        self._sync_schedule(self._config.load(), reset_missing=True)

    def _default_stats(self) -> dict[str, Any]:
        return {
            "date": _today_str(),
            "water_cups_today": 0,
            "eye_breaks_today": 0,
            "stretch_breaks_today": 0,
            "last_water_at": None,
        }

    def _load_stats(self) -> dict[str, Any]:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("date") == _today_str():
                return self._default_stats() | raw
        except (OSError, ValueError):
            pass
        return self._default_stats()

    def _ensure_today(self) -> None:
        today = _today_str()
        if self._stats.get("date") != today:
            self._stats = self._default_stats()
            self._save_stats()

    def _save_stats(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path: Path | None = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self._path.parent, delete=False) as tmp:
                tmp_path = Path(tmp.name)
                json.dump(self._stats, tmp, ensure_ascii=False, indent=2)
                tmp.write("\n")
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp_path, self._path)
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)

    @staticmethod
    def _rule_config(settings: PetSettings, kind: ReminderKind) -> tuple[bool, int]:
        if kind == "water":
            return settings.water_reminder_enabled, settings.water_reminder_interval_min * 60
        if kind == "eye":
            return settings.eye_reminder_enabled, settings.eye_reminder_interval_min * 60
        return settings.stretch_reminder_enabled, settings.stretch_reminder_interval_min * 60

    def _sync_schedule(self, settings: PetSettings, *, reset_missing: bool = False, now: float | None = None) -> None:
        current = time.monotonic() if now is None else now
        for kind in REMINDER_KINDS:
            enabled, interval_sec = self._rule_config(settings, kind)
            if not enabled:
                self._next_due[kind] = None
            elif self._next_due[kind] is None or reset_missing:
                self._next_due[kind] = current + interval_sec
            else:
                # Cap remaining time if user shortened the interval.
                self._next_due[kind] = min(self._next_due[kind], current + interval_sec)

    async def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop(), name="DeskPet reminders")

    async def close(self) -> None:
        task = self._task
        self._task = None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(5.0)
                await self.check_due()
        except asyncio.CancelledError:
            return

    def _message_for(self, kind: ReminderKind, character_id: str) -> str:
        table = _DEFAULT_MESSAGES[kind]
        return table.get(character_id, table["default"])

    def status(self, now: float | None = None) -> dict[str, Any]:
        self._ensure_today()
        settings = self._config.load()
        current = time.monotonic() if now is None else now
        schedules: dict[str, Any] = {}
        for kind in REMINDER_KINDS:
            enabled, interval_sec = self._rule_config(settings, kind)
            due = self._next_due[kind]
            remaining = max(0, int(round(due - current))) if enabled and due is not None else None
            schedules[kind] = {
                "enabled": enabled,
                "interval_min": interval_sec // 60,
                "remaining_sec": remaining,
            }
        return {
            **self._stats,
            "active_reminder": self._active_reminder,
            "schedules": schedules,
        }

    async def check_due(self, now: float | None = None) -> dict[str, Any] | None:
        async with self._lock:
            self._ensure_today()
            settings = self._config.load()
            current = time.monotonic() if now is None else now
            if settings.reminder_mute_during_focus and self._is_focusing():
                return None
            for kind in REMINDER_KINDS:
                enabled, interval_sec = self._rule_config(settings, kind)
                due = self._next_due[kind]
                if enabled and due is not None and current >= due:
                    self._next_due[kind] = current + interval_sec
                    return await self._emit_trigger(kind, settings.pet_character)
            return None

    async def _emit_trigger(self, kind: ReminderKind, character_id: str) -> dict[str, Any]:
        payload = {
            "kind": kind,
            "pose": _REMINDER_POSES[kind],
            "message": self._message_for(kind, character_id),
            "triggered_at": _iso_now(),
        }
        self._active_reminder = payload
        await self._bus.publish("reminder.triggered", payload)
        await self._bus.publish("reminder.updated", self.status())
        return payload

    async def trigger_now(self, kind: ReminderKind = "water") -> dict[str, Any]:
        async with self._lock:
            self._ensure_today()
            settings = self._config.load()
            return await self._emit_trigger(kind, settings.pet_character)

    async def ack(self, kind: ReminderKind = "water") -> dict[str, Any]:
        async with self._lock:
            self._ensure_today()
            if kind == "water":
                self._stats["water_cups_today"] = int(self._stats.get("water_cups_today", 0)) + 1
                self._stats["last_water_at"] = _iso_now()
            elif kind == "eye":
                self._stats["eye_breaks_today"] = int(self._stats.get("eye_breaks_today", 0)) + 1
            elif kind == "stretch":
                self._stats["stretch_breaks_today"] = int(self._stats.get("stretch_breaks_today", 0)) + 1
            self._save_stats()
            settings = self._config.load()
            enabled, interval_sec = self._rule_config(settings, kind)
            self._next_due[kind] = (time.monotonic() + interval_sec) if enabled else None
            if self._active_reminder and self._active_reminder.get("kind") == kind:
                self._active_reminder = None
            snapshot = self.status()
            await self._bus.publish("reminder.updated", snapshot)
            return snapshot

    async def snooze(self, kind: ReminderKind = "water", minutes: int = 10) -> dict[str, Any]:
        async with self._lock:
            self._ensure_today()
            self._next_due[kind] = time.monotonic() + max(1, min(minutes, 120)) * 60
            if self._active_reminder and self._active_reminder.get("kind") == kind:
                self._active_reminder = None
            snapshot = self.status()
            await self._bus.publish("reminder.updated", snapshot)
            return snapshot

    async def on_config_updated(self, settings: PetSettings) -> None:
        async with self._lock:
            self._sync_schedule(settings, reset_missing=False)
            await self._bus.publish("reminder.updated", self.status())
