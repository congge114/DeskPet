from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
import errno
import logging
import os
from pathlib import Path
import re
from threading import RLock
import time
from typing import Any, Literal
from urllib.parse import urlsplit

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None  # type: ignore[assignment]

try:
    import msvcrt
except ImportError:  # pragma: no cover - POSIX
    msvcrt = None  # type: ignore[assignment]

from pydantic import BaseModel, Field, ValidationError, field_validator

from core.fs_atomic import atomic_replace, atomic_write_text
from core.paths import get_settings_path

logger = logging.getLogger(__name__)


class ConfigIOError(RuntimeError):
    """Actionable configuration I/O error that preserves existing data on disk."""

    def __init__(self, message: str, path: Path) -> None:
        super().__init__(message)
        self.path = path


def lock_path_for(target: Path) -> Path:
    """Derive a stable lock file beside the canonical target path (independent of TMPDIR)."""
    resolved = target.resolve(strict=False)
    return resolved.with_name(f".{resolved.name}.lock")


@contextmanager
def process_file_lock(lock_path: Path, timeout_sec: float = 15.0) -> Iterator[None]:
    """Cross-process advisory exclusive file lock (POSIX flock / Windows msvcrt)."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+b") as handle:
        if fcntl is not None:
            deadline = time.monotonic() + timeout_sec
            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError as exc:
                    if exc.errno not in {errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK}:
                        raise
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Timed out waiting for file lock: {lock_path}") from None
                    time.sleep(0.002)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        elif msvcrt is not None:  # pragma: no cover - Windows
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            deadline = time.monotonic() + timeout_sec
            while True:
                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLOCK}:
                        raise
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Timed out waiting for file lock: {lock_path}") from None
                    time.sleep(0.002)
            try:
                yield
            finally:
                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
        else:  # pragma: no cover - fallback
            yield

AIProvider = Literal["offline", "openai_compat", "anthropic", "gemini", "ollama"]
_CHARACTER_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,31}$")


class PetSettings(BaseModel):
    theme: Literal["light", "dark", "system"] = "light"
    companion_mode: Literal["pet", "floating"] = "pet"
    pet_character: str = "codex"
    pet_size: Literal["sm", "md", "lg"] = "md"
    companion_on_top: bool = True
    companion_hide_taskbar: bool = True
    companion_surface: Literal["glass", "solid", "high_contrast"] = "glass"
    launch_at_login: bool = False
    auto_check_updates: bool = True
    ignored_update_version: str | None = Field(default=None, max_length=64)
    pet_edge_cling_enabled: bool = True
    pet_edge_cling_delay_sec: int = Field(default=35, ge=10, le=600)
    pet_chatter_enabled: bool = True
    pet_liveliness: Literal["calm", "normal", "lively"] = "normal"
    pet_auto_sleep: bool = True
    pet_time_aware: bool = True
    sound_enabled: bool = False
    sound_volume: float = Field(default=0.35, ge=0.0, le=1.0)
    pet_roam_enabled: bool = False
    pet_wake_greeting_enabled: bool = True
    pet_accessory_visible: bool = True

    # Pomodoro focus settings
    pomodoro_focus_min: int = Field(default=25, ge=5, le=120)
    pomodoro_short_break_min: int = Field(default=5, ge=1, le=60)
    pomodoro_long_break_min: int = Field(default=15, ge=5, le=90)
    pomodoro_long_break_interval: int = Field(default=4, ge=2, le=8)

    # Wellness reminder settings
    water_reminder_enabled: bool = True
    water_reminder_interval_min: int = Field(default=45, ge=5, le=240)
    eye_reminder_enabled: bool = False
    eye_reminder_interval_min: int = Field(default=20, ge=5, le=180)
    stretch_reminder_enabled: bool = False
    stretch_reminder_interval_min: int = Field(default=60, ge=10, le=240)
    reminder_mute_during_focus: bool = False

    # AI chat settings
    ai_provider: AIProvider = "offline"
    ai_base_url: str = "https://api.openai.com/v1"
    ai_model: str = ""
    ai_api_key_env: str = Field(default="DESKPET_AI_API_KEY", pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    ai_api_key: str | None = Field(default=None, repr=False)
    ai_system_prompt: str | None = Field(default=None, max_length=1200)

    @field_validator("ignored_update_version", mode="before")
    @classmethod
    def validate_ignored_update_version(cls, value: str | None) -> str | None:
        if not isinstance(value, str):
            return value
        value = value.strip()
        if any(not 33 <= ord(char) <= 126 for char in value):
            raise ValueError("版本号只能包含可见 ASCII 字符")
        return value or None

    @field_validator("pet_character")
    @classmethod
    def validate_pet_character(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _CHARACTER_ID_RE.match(cleaned):
            raise ValueError("Invalid pet_character identifier")
        return cleaned

    @field_validator("ai_base_url")
    @classmethod
    def validate_ai_base_url(cls, value: str) -> str:
        cleaned = value.strip()
        parsed = urlsplit(cleaned)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.query
            or parsed.fragment
            or any(char.isspace() for char in cleaned)
        ):
            raise ValueError("Expected an HTTP(S) base URL without credentials, query, or fragment")
        _ = parsed.port
        return cleaned.rstrip("/")

    @field_validator("ai_api_key")
    @classmethod
    def validate_ai_api_key(cls, value: str | None) -> str | None:
        if value and (not value.isascii() or not value.isprintable() or any(char.isspace() for char in value)):
            raise ValueError("Invalid API key format")
        return value or None


class ConfigManager:
    _lock = RLock()

    def __init__(self, path: Path | None = None, *, lock_timeout_sec: float = 15.0) -> None:
        self.path = path if path is not None else get_settings_path()
        self.lock_timeout_sec = lock_timeout_sec

    @property
    def _lock_path(self) -> Path:
        return lock_path_for(self.path)

    def _backup_corrupt_file(self, tag: str = "corrupt") -> Path | None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        for idx in range(100):
            suffix = f".{tag}.{stamp}" if idx == 0 else f".{tag}.{stamp}.{idx}"
            candidate = self.path.with_name(self.path.name + suffix)
            if not candidate.exists():
                try:
                    if self.path.is_dir():
                        self.path.rename(candidate)
                    else:
                        atomic_replace(self.path, candidate)
                    return candidate
                except OSError:
                    return None
        return None

    def _directory_error(self) -> ConfigIOError:
        return ConfigIOError(
            f"配置路径 {self.path} 当前是一个同名目录，且无法自动备份迁移。"
            f"请手动将该目录移走或重命名，并确认目录 {self.path.parent} 可读写后重试，原有内容已保留，无需重装。",
            self.path,
        )

    def _read_error(self, exc: OSError) -> ConfigIOError:
        return ConfigIOError(
            f"无法读取配置文件 {self.path}（{exc.strerror or exc.__class__.__name__}）。"
            f"请检查该文件及目录 {self.path.parent} 的读取权限后重试，原有配置未被修改，无需重装。",
            self.path,
        )

    def _write_error(self, exc: OSError) -> ConfigIOError:
        return ConfigIOError(
            f"无法写入配置文件 {self.path}（{exc.strerror or exc.__class__.__name__}）。"
            f"请检查目录 {self.path.parent} 的写入权限或解除文件占用后重试保存，原有配置未被修改，无需重装。",
            self.path,
        )

    def _lock_error(self, exc: BaseException) -> ConfigIOError:
        if isinstance(exc, TimeoutError):
            return ConfigIOError(
                f"无法获取配置锁 {self._lock_path}（等待超时，可能正被另一实例占用）。"
                f"已取消本次写入，原有配置 {self.path} 保持不变，请稍后重试。",
                self.path,
            )
        detail = exc.strerror if isinstance(exc, OSError) and exc.strerror else exc.__class__.__name__
        return ConfigIOError(
            f"无法打开配置锁 {self._lock_path}（{detail}）。"
            f"请检查目录 {self.path.parent} 的写入权限后重试，原有配置 {self.path} 未被修改，无需重装。",
            self.path,
        )

    def _recover_corrupt_under_lock(self, *, is_dir: bool = False) -> PetSettings:
        try:
            with process_file_lock(self._lock_path, timeout_sec=self.lock_timeout_sec):
                return self._load_unlocked(locked=True)
        except ConfigIOError:
            raise
        except TimeoutError as exc:
            raise self._lock_error(exc) from None
        except OSError as exc:
            if is_dir:
                raise self._directory_error() from None
            raise self._lock_error(exc) from None

    def _load_unlocked(self, *, locked: bool = False) -> PetSettings:
        if self.path.is_dir():
            if not locked:
                return self._recover_corrupt_under_lock(is_dir=True)
            backup = self._backup_corrupt_file("dir-backup")
            if backup is not None:
                logger.warning(
                    "Settings path %s was a directory; preserved as %s and fell back to defaults",
                    self.path, backup,
                )
                return PetSettings()
            raise self._directory_error()
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return PetSettings()
        except IsADirectoryError:
            if not locked:
                return self._recover_corrupt_under_lock(is_dir=True)
            backup = self._backup_corrupt_file("dir-backup")
            if backup is not None:
                logger.warning(
                    "Settings path %s was a directory; preserved as %s and fell back to defaults",
                    self.path, backup,
                )
                return PetSettings()
            raise self._directory_error() from None
        except UnicodeDecodeError as exc:
            if not locked:
                return self._recover_corrupt_under_lock()
            backup = self._backup_corrupt_file()
            if backup is None:
                raise ConfigIOError(f"无法备份损坏的配置文件 {self.path}，已保留原文件。", self.path) from None
            logger.warning("Corrupt settings file %s backed up to %s (%s); using defaults", self.path, backup, exc)
            return PetSettings()
        except OSError as exc:
            raise self._read_error(exc) from None
        try:
            return PetSettings.model_validate_json(raw)
        except (ValidationError, ValueError) as exc:
            if not locked:
                return self._recover_corrupt_under_lock()
            backup = self._backup_corrupt_file()
            if backup is None:
                raise ConfigIOError(f"无法备份损坏的配置文件 {self.path}，已保留原文件。", self.path) from None
            logger.warning("Invalid settings file %s backed up to %s (%s); using defaults", self.path, backup, exc)
            return PetSettings()

    def _save_unlocked(self, settings: PetSettings) -> PetSettings:
        if self.path.is_dir():
            backup = self._backup_corrupt_file("dir-backup")
            if backup is None:
                raise self._directory_error()
            logger.warning("Settings path %s was a directory; preserved as %s before saving", self.path, backup)
        try:
            atomic_write_text(self.path, settings.model_dump_json(indent=2) + "\n")
        except OSError as exc:
            raise self._write_error(exc) from None
        return settings

    def _preview_update_unlocked(self, patch: dict[str, Any], *, locked: bool = False) -> PetSettings:
        filtered = {
            key: value for key, value in patch.items()
            if key != "ai_api_key" or value is not None
        }
        merged = self._load_unlocked(locked=locked).model_dump() | filtered
        return PetSettings.model_validate(merged)

    def load(self) -> PetSettings:
        with self._lock:
            return self._load_unlocked()

    def save(self, settings: PetSettings) -> PetSettings:
        with self._lock:
            try:
                with process_file_lock(self._lock_path, timeout_sec=self.lock_timeout_sec):
                    return self._save_unlocked(settings)
            except ConfigIOError:
                raise
            except TimeoutError as exc:
                raise self._lock_error(exc) from None
            except OSError as exc:
                raise self._lock_error(exc) from None

    def preview_update(self, patch: dict[str, Any]) -> PetSettings:
        with self._lock:
            return self._preview_update_unlocked(patch, locked=False)

    def update(self, patch: dict[str, Any]) -> PetSettings:
        with self._lock:
            try:
                with process_file_lock(self._lock_path, timeout_sec=self.lock_timeout_sec):
                    updated = self._preview_update_unlocked(patch, locked=True)
                    return self._save_unlocked(updated)
            except (ConfigIOError, ValidationError):
                raise
            except TimeoutError as exc:
                raise self._lock_error(exc) from None
            except OSError as exc:
                raise self._lock_error(exc) from None

    @staticmethod
    def public_dump(settings: PetSettings) -> dict[str, Any]:
        return settings.model_dump(exclude={"ai_api_key"}) | {
            "ai_api_key_set": bool(settings.ai_api_key or os.environ.get(settings.ai_api_key_env)),
        }
