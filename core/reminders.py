from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
import json
import logging
from pathlib import Path
import time
from typing import Any, Callable, Literal

from core.config import ConfigIOError, ConfigManager, PetSettings, lock_path_for, process_file_lock
from core.events import EventBus
from core.fs_atomic import atomic_write_text

logger = logging.getLogger(__name__)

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
        lock_timeout_sec: float = 15.0,
    ) -> None:
        self._path = data_dir / "wellness.json"
        self._snapshot = data_dir / "wellness.last-good.json"
        self._config = config
        self._bus = event_bus
        self._is_focusing = is_focusing or (lambda: False)
        self.lock_timeout_sec = lock_timeout_sec
        self._lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._cached_settings: PetSettings | None = None
        self._cached_config_bytes: bytes | None = None
        self._stats = self._default_stats()
        self._stats = self._load_stats()
        self._next_due: dict[ReminderKind, float | None] = {kind: None for kind in REMINDER_KINDS}
        self._active_reminder: dict[str, Any] | None = None
        self._sync_schedule(self._safe_load_config(), reset_missing=True)

    @property
    def _lock_path(self) -> Path:
        return lock_path_for(self._path)

    def _safe_load_config(self) -> PetSettings:
        # Even an in-place edit can preserve all portable stat fields.
        try:
            content = self._config.path.read_bytes()
        except FileNotFoundError:
            content = b""
        except OSError:
            content = None
        if content is not None and self._cached_settings is not None and content == self._cached_config_bytes:
            return self._cached_settings
        try:
            loaded = self._config.load()
        except ConfigIOError:
            return self._cached_settings if self._cached_settings is not None else PetSettings()
        self._cached_settings = loaded
        self._cached_config_bytes = content
        self._sync_schedule(loaded)
        return loaded

    def _default_stats(self) -> dict[str, Any]:
        return {
            "date": _today_str(),
            "water_cups_today": 0,
            "eye_breaks_today": 0,
            "stretch_breaks_today": 0,
            "last_water_at": None,
        }

    @staticmethod
    def _valid_non_negative_int(value: Any) -> int | None:
        if type(value) is int and value >= 0:
            return value
        return None

    def _sanitize_stats(self, raw: Any) -> dict[str, Any]:
        defaults = self._default_stats()
        if not isinstance(raw, dict) or raw.get("date") != defaults["date"]:
            return defaults
        sanitized = dict(defaults)
        for key in ("water_cups_today", "eye_breaks_today", "stretch_breaks_today"):
            valid = self._valid_non_negative_int(raw.get(key))
            sanitized[key] = valid if valid is not None else 0
        last_water = raw.get("last_water_at")
        sanitized["last_water_at"] = last_water if isinstance(last_water, str) and last_water.strip() else None
        return sanitized

    def _backup_corrupt_file(self) -> None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        data = self._path.read_bytes()
        for idx in range(100):
            suffix = f".corrupt.{stamp}" if idx == 0 else f".corrupt.{stamp}.{idx}"
            candidate = self._path.with_name(self._path.name + suffix)
            try:
                with candidate.open("xb") as backup:
                    backup.write(data)
                return
            except FileExistsError:
                continue
        raise FileExistsError("无法备份损坏的健康统计文件")

    def _load_stats(self, *, strict: bool = False, backup_corrupt: bool = False) -> dict[str, Any]:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return self._default_stats()
        except ValueError:
            if backup_corrupt:
                self._backup_corrupt_file()
            fallback = self._sanitize_stats(self._stats)
            try:
                saved = self._sanitize_stats(json.loads(self._snapshot.read_text(encoding="utf-8")))
            except (FileNotFoundError, ValueError):
                return fallback
            except OSError:
                if strict:
                    raise
                return fallback
            for key in ("water_cups_today", "eye_breaks_today", "stretch_breaks_today"):
                saved[key] = max(saved[key], fallback[key])
            return saved
        except OSError:
            if strict:
                raise
            return self._sanitize_stats(self._stats)
        return self._sanitize_stats(raw)

    def _ensure_today(self) -> None:
        self._stats = self._load_stats(strict=False, backup_corrupt=False)

    def _save_stats(self, stats: dict[str, Any]) -> None:
        content = json.dumps(stats, ensure_ascii=False, indent=2) + "\n"
        atomic_write_text(self._path, content)
        try:
            atomic_write_text(self._snapshot, content)
        except OSError:
            # The increment already committed. Reporting failure would invite a duplicate retry.
            logger.warning("Could not refresh wellness snapshot %s", self._snapshot, exc_info=True)

    def _increment_stat_locked(self, kind: ReminderKind) -> dict[str, Any]:
        try:
            with process_file_lock(self._lock_path, timeout_sec=self.lock_timeout_sec):
                stats = self._load_stats(strict=True, backup_corrupt=True)
                if kind == "water":
                    stats["water_cups_today"] = stats["water_cups_today"] + 1
                    stats["last_water_at"] = _iso_now()
                elif kind == "eye":
                    stats["eye_breaks_today"] = stats["eye_breaks_today"] + 1
                elif kind == "stretch":
                    stats["stretch_breaks_today"] = stats["stretch_breaks_today"] + 1
                self._save_stats(stats)
                return stats
        except TimeoutError:
            raise ConfigIOError(
                f"无法获取健康统计锁 {self._lock_path}（等待超时，可能正被另一实例占用）。"
                f"已终止本次写入，原有统计 {self._path} 保持不变，请稍后重试。",
                self._path,
            ) from None
        except OSError as exc:
            raise ConfigIOError(
                f"无法读写健康统计文件 {self._path} 或锁文件 {self._lock_path}（{exc.strerror or exc.__class__.__name__}）。"
                f"请检查文件及目录 {self._path.parent} 的读写权限后重试，原有统计保持不变，无需重装。",
                self._path,
            ) from None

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
        settings = self._safe_load_config()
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
            settings = self._safe_load_config()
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
            settings = self._safe_load_config()
            return await self._emit_trigger(kind, settings.pet_character)

    async def ack(self, kind: ReminderKind = "water") -> dict[str, Any]:
        async with self._lock:
            self._stats = await asyncio.to_thread(self._increment_stat_locked, kind)
            settings = self._safe_load_config()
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
            self._cached_settings = settings
            self._cached_config_bytes = None
            self._sync_schedule(settings, reset_missing=False)
            await self._bus.publish("reminder.updated", self.status())
