from __future__ import annotations

from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from threading import RLock
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, ValidationError, field_validator

from core.paths import get_settings_path

logger = logging.getLogger(__name__)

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

    def __init__(self, path: Path | None = None) -> None:
        self.path = path if path is not None else get_settings_path()

    def _backup_corrupt_file(self) -> Path | None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        for idx in range(100):
            suffix = f".corrupt.{stamp}" if idx == 0 else f".corrupt.{stamp}.{idx}"
            candidate = self.path.with_name(self.path.name + suffix)
            if not candidate.exists():
                try:
                    os.replace(self.path, candidate)
                    return candidate
                except OSError:
                    return None
        return None

    def load(self) -> PetSettings:
        with self._lock:
            try:
                raw = self.path.read_text(encoding="utf-8")
            except FileNotFoundError:
                return PetSettings()
            except UnicodeDecodeError as exc:
                backup = self._backup_corrupt_file()
                logger.warning("Corrupt settings file %s backed up to %s (%s); using defaults", self.path, backup, exc)
                return PetSettings()
            try:
                return PetSettings.model_validate_json(raw)
            except (ValidationError, ValueError) as exc:
                backup = self._backup_corrupt_file()
                logger.warning("Invalid settings file %s backed up to %s (%s); using defaults", self.path, backup, exc)
                return PetSettings()

    def save(self, settings: PetSettings) -> PetSettings:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary_path: Path | None = None
            try:
                with NamedTemporaryFile(
                    mode="w", encoding="utf-8", dir=self.path.parent, delete=False
                ) as temporary:
                    temporary_path = Path(temporary.name)
                    temporary.write(settings.model_dump_json(indent=2) + "\n")
                    temporary.flush()
                    os.fsync(temporary.fileno())
                os.replace(temporary_path, self.path)
            finally:
                if temporary_path is not None:
                    temporary_path.unlink(missing_ok=True)
        return settings

    def preview_update(self, patch: dict[str, Any]) -> PetSettings:
        with self._lock:
            filtered = {
                key: value for key, value in patch.items()
                if key != "ai_api_key" or value is not None
            }
            merged = self.load().model_dump() | filtered
            return PetSettings.model_validate(merged)

    def update(self, patch: dict[str, Any]) -> PetSettings:
        with self._lock:
            return self.save(self.preview_update(patch))

    @staticmethod
    def public_dump(settings: PetSettings) -> dict[str, Any]:
        return settings.model_dump(exclude={"ai_api_key"}) | {
            "ai_api_key_set": bool(settings.ai_api_key or os.environ.get(settings.ai_api_key_env)),
        }
