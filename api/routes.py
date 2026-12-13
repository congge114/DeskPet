from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import signal
import webbrowser
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile
import httpx
from pydantic import BaseModel, Field, ValidationError

from core.ai_chat import AIChatService
from core.autostart import AutoStartError, AutoStartManager
from core.character_packs import BUILTIN_CHARACTER_IDS, CharacterPackManager, MAX_SINGLE_IMAGE_BYTES, MAX_ZIP_BYTES
from core.config import ConfigIOError, ConfigManager, PetSettings
from core.events import EventBus
from core.pomodoro import PomodoroManager, PomodoroPhase
from core.reminders import ReminderKind, ReminderManager
from core.updater import AppUpdater, UpdateStatus, _is_allowed_update_url
from core.version import APP_NAME, APP_VERSION, GITHUB_RELEASES_WEB

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

VALID_PET_ACTIONS = {
    "idle", "chat", "full", "pass", "degraded", "error",
    "stretch", "yawn", "hum", "pat", "thinking", "running",
    "codex_outline", "codex_slacking", "codex_praise", "codex_coffee", "codex_ppt",
    "gemini_levitate", "gemini_banana", "gemini_vision", "gemini_magic", "gemini_spin",
    "claude_clawd", "claude_right", "claude_read", "claude_tea", "claude_clawd_cheer",
    "edge_walk", "edge_leave", "interact",
}

_CATALOG_ACTIONS = frozenset({
    # Shared actions (20)
    "u_wave", "u_nod", "u_headshake", "u_shy", "u_heart",
    "u_dance", "u_spin", "u_cheer", "u_clap", "u_peekaboo",
    "u_sneeze", "u_hiccup", "u_shiver", "u_sweat", "u_sulk",
    "u_wonder", "u_idea", "u_stargaze", "u_meditate", "u_doze",
    # Exclusive actions (30)
    "codex_typing", "codex_meeting", "codex_deadline", "codex_review", "codex_debug",
    "codex_kpi", "codex_overtime", "codex_payday", "codex_email", "codex_donut",
    "gemini_hat", "gemini_cards", "gemini_prism", "gemini_teleport", "gemini_mirror",
    "gemini_comet", "gemini_catpaw", "gemini_rainbow", "gemini_translate", "gemini_dream",
    "claude_write", "claude_garden", "claude_knit", "claude_clawd_dance", "claude_poem",
    "claude_deep", "claude_sorry", "claude_hug", "claude_stars", "claude_cookie",
    # Extended moods (18)
    "happy", "excited", "shy", "proud", "love", "calm", "focused", "curious", "zen",
    "sleepy", "bored", "confused", "sad", "angry", "scared", "cold", "hot", "sick",
    # Context states (32)
    "s_drag_panic", "s_dizzy", "s_splat", "s_surprise", "s_tickle", "s_hold", "s_stare",
    "s_pat_shy", "s_pat_melt", "s_chat_typing", "s_chat_answer", "s_chat_error",
    "s_focus_start", "s_focus_loop", "s_focus_sprint", "s_focus_paused",
    "s_short_break", "s_nap", "s_session_done",
    "s_remind_water", "s_remind_eye", "s_remind_stretch",
    "s_bored", "s_sleepy", "s_asleep", "s_wake", "s_late_night",
    "s_gift", "s_downloading", "s_offline", "s_enter", "s_hello",
})
_ALL_VALID_PET_ACTIONS = VALID_PET_ACTIONS | _CATALOG_ACTIONS


class PetActionRequest(BaseModel):
    action: str = Field(min_length=1, max_length=64)
    speech: str | None = Field(default=None, max_length=240)


class PomodoroStartRequest(BaseModel):
    phase: PomodoroPhase = "focus"
    duration_min: int | None = Field(default=None, ge=1, le=180)
    task_label: str | None = Field(default=None, max_length=60)


class ReminderAckRequest(BaseModel):
    kind: ReminderKind = "water"


class ReminderSnoozeRequest(BaseModel):
    kind: ReminderKind = "water"
    minutes: int = Field(default=10, ge=1, le=120)


class ChatSendRequest(BaseModel):
    character_id: str | None = Field(default=None, max_length=32)
    message: str = Field(min_length=1, max_length=1000)


class ChatClearRequest(BaseModel):
    character_id: str | None = Field(default=None, max_length=32)


class UpdateCheckRequest(BaseModel):
    force: bool = False


class UpdateIgnoreRequest(BaseModel):
    version: str | None = Field(default=None, max_length=64)


class AppServices:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.config = ConfigManager(data_dir / "settings.json")
        self.event_bus = EventBus()
        self.updater = AppUpdater(data_dir, self.config, self.event_bus)
        self.autostart = AutoStartManager()
        self.config_update_lock = asyncio.Lock()
        self.character_packs = CharacterPackManager(data_dir)
        self.pomodoro = PomodoroManager(self.config, self.event_bus)
        self.reminders = ReminderManager(
            data_dir, self.config, self.event_bus, is_focusing=lambda: self.pomodoro.is_focusing,
        )
        self.chat = AIChatService(data_dir, self.config, self.event_bus)

    async def initialize(self) -> None:
        await asyncio.to_thread(self.data_dir.mkdir, parents=True, exist_ok=True)
        try:
            settings = await asyncio.to_thread(self.config.load)
            await asyncio.to_thread(self.autostart.sync_if_enabled, settings.launch_at_login)
        except Exception:
            logger.debug("Could not refresh login autostart entry on startup", exc_info=True)
        await self.reminders.start()

    async def close(self) -> None:
        await self.updater.close()
        await self.pomodoro.close()
        await self.reminders.close()


def _services(request: Request) -> AppServices:
    return request.app.state.services


def _same_origin_guard(request: Request, detail: str = "Desktop controls require a same-origin request") -> None:
    origin = request.headers.get("origin")
    if request.headers.get("sec-fetch-site") == "cross-site" or (
        origin is not None and origin != str(request.base_url).rstrip("/")
    ):
        raise HTTPException(403, detail)


def _desktop_shell(request: Request) -> Any:
    _same_origin_guard(request)
    shell = getattr(request.app.state, "desktop_shell", None)
    if shell is None:
        raise HTTPException(501, "Desktop controls require desktop mode")
    return shell


@router.get("/health")
async def health() -> dict[str, Any]:
    return {"status": "ok", "app": APP_NAME, "version": APP_VERSION}


def _config_payload(services: AppServices, settings: PetSettings, *, sync_autostart: bool = False) -> dict[str, Any]:
    autostart_state = services.autostart.status()
    payload = ConfigManager.public_dump(settings)
    if sync_autostart and autostart_state.supported:
        payload["launch_at_login"] = autostart_state.enabled
    payload["launch_at_login_supported"] = autostart_state.supported
    payload["launch_at_login_reason"] = autostart_state.reason
    return payload


@router.get("/config")
async def get_config(request: Request, response: Response) -> dict[str, Any]:
    services = _services(request)
    settings = await asyncio.to_thread(services.config.load)
    response.headers["Cache-Control"] = "no-store"
    return await asyncio.to_thread(_config_payload, services, settings, sync_autostart=True)


@router.put("/config")
async def update_config(request: Request, response: Response, patch: dict[str, Any]) -> dict[str, Any]:
    services = _services(request)
    async with services.config_update_lock:
        if "pet_character" in patch and isinstance(patch["pet_character"], str):
            requested_char = patch["pet_character"].strip().lower()
            if requested_char not in BUILTIN_CHARACTER_IDS and services.character_packs.get_pack(requested_char) is None:
                raise HTTPException(422, f"Unknown pet_character: {requested_char}")
        try:
            validated = await asyncio.to_thread(services.config.preview_update, patch)
        except ValidationError as exc:
            raise HTTPException(
                422, exc.errors(include_url=False, include_input=False, include_context=False),
            ) from None
        if "launch_at_login" in patch:
            try:
                await asyncio.to_thread(services.autostart.set_enabled, validated.launch_at_login)
            except AutoStartError as exc:
                raise HTTPException(400, str(exc)) from None
        try:
            settings = await asyncio.to_thread(services.config.update, patch)
        except ValidationError as exc:
            raise HTTPException(
                422, exc.errors(include_url=False, include_input=False, include_context=False),
            ) from None
        public = await asyncio.to_thread(_config_payload, services, settings)
        await services.event_bus.publish("config.updated", public)
        await services.pomodoro.on_config_updated()
        await services.reminders.on_config_updated(settings)
        if shell := getattr(request.app.state, "desktop_shell", None):
            try:
                await asyncio.to_thread(shell.on_config_updated, settings)
            except Exception:
                logger.warning("Could not apply desktop companion settings")
    response.headers["Cache-Control"] = "no-store"
    return public


@router.get("/update/status")
async def update_status(request: Request, response: Response) -> UpdateStatus:
    response.headers["Cache-Control"] = "no-store"
    return _services(request).updater.get_status()


@router.post("/update/check")
async def check_update(request: Request, args: UpdateCheckRequest | None = None) -> UpdateStatus:
    _same_origin_guard(request)
    return await _services(request).updater.check_for_updates(force=args.force if args else False)


@router.post("/update/open-release")
async def open_update_release(request: Request) -> dict[str, bool]:
    _same_origin_guard(request)
    url = _services(request).updater.get_status().release_url or GITHUB_RELEASES_WEB
    if not _is_allowed_update_url(url):
        raise HTTPException(400, "更新地址不受信任")
    return {"opened": await asyncio.to_thread(webbrowser.open, url)}


@router.post("/update/install")
async def install_update(request: Request) -> UpdateStatus:
    _same_origin_guard(request)
    services = _services(request)
    shell = getattr(request.app.state, "desktop_shell", None)

    def restart() -> None:
        if shell is not None:
            shell.quit_app()
        else:
            os.kill(os.getpid(), signal.SIGTERM)

    try:
        return await services.updater.start_install(restart)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.post("/update/ignore")
async def ignore_update(request: Request, args: UpdateIgnoreRequest) -> UpdateStatus:
    _same_origin_guard(request)
    services = _services(request)
    async with services.config_update_lock:
        try:
            return await services.updater.set_ignored_version(args.version)
        except ValidationError as exc:
            raise HTTPException(
                422, exc.errors(include_url=False, include_input=False, include_context=False),
            ) from None


@router.post("/pet/action")
async def trigger_pet_action(request: Request, body: PetActionRequest) -> dict[str, Any]:
    _same_origin_guard(request, "Pet actions require a same-origin request")
    if body.action not in _ALL_VALID_PET_ACTIONS:
        raise HTTPException(422, f"Unsupported pet action: {body.action}")
    payload: dict[str, Any] = {"action": body.action}
    if body.speech is not None and body.speech.strip():
        payload["speech"] = body.speech.strip()
    envelope = await _services(request).event_bus.publish("pet.action", payload)
    return {"ok": True, "seq": envelope.seq, **payload}


# --- Pomodoro ---

@router.get("/pomodoro/status")
async def pomodoro_status(request: Request, response: Response) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return _services(request).pomodoro.status()


@router.post("/pomodoro/start")
async def pomodoro_start(request: Request, body: PomodoroStartRequest | None = None) -> dict[str, Any]:
    _same_origin_guard(request)
    req = body or PomodoroStartRequest()
    return await _services(request).pomodoro.start(req.phase, req.duration_min, req.task_label)


@router.post("/pomodoro/pause")
async def pomodoro_pause(request: Request) -> dict[str, Any]:
    _same_origin_guard(request)
    return await _services(request).pomodoro.pause()


@router.post("/pomodoro/resume")
async def pomodoro_resume(request: Request) -> dict[str, Any]:
    _same_origin_guard(request)
    return await _services(request).pomodoro.resume()


@router.post("/pomodoro/skip")
async def pomodoro_skip(request: Request) -> dict[str, Any]:
    _same_origin_guard(request)
    return await _services(request).pomodoro.skip()


@router.post("/pomodoro/reset")
async def pomodoro_reset(request: Request) -> dict[str, Any]:
    _same_origin_guard(request)
    return await _services(request).pomodoro.reset()


# --- Wellness Reminders ---

@router.get("/reminders/status")
async def reminders_status(request: Request, response: Response) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return _services(request).reminders.status()


@router.post("/reminders/ack")
async def reminders_ack(request: Request, body: ReminderAckRequest | None = None) -> dict[str, Any]:
    _same_origin_guard(request)
    return await _services(request).reminders.ack((body or ReminderAckRequest()).kind)


@router.post("/reminders/snooze")
async def reminders_snooze(request: Request, body: ReminderSnoozeRequest | None = None) -> dict[str, Any]:
    _same_origin_guard(request)
    req = body or ReminderSnoozeRequest()
    return await _services(request).reminders.snooze(req.kind, req.minutes)


@router.post("/reminders/test")
async def reminders_test(request: Request, body: ReminderAckRequest | None = None) -> dict[str, Any]:
    _same_origin_guard(request)
    return await _services(request).reminders.trigger_now((body or ReminderAckRequest()).kind)


# --- AI Companion Chat ---

@router.get("/chat/history")
async def chat_history(
    request: Request,
    response: Response,
    character_id: Annotated[str | None, Query(max_length=32)] = None,
) -> dict[str, Any]:
    services = _services(request)
    cid = (character_id or services.config.load().pet_character).strip().lower()
    response.headers["Cache-Control"] = "no-store"
    return {"character_id": cid, "history": services.chat.get_history(cid)}


@router.post("/chat/send")
async def chat_send(request: Request, body: ChatSendRequest) -> dict[str, Any]:
    _same_origin_guard(request)
    services = _services(request)
    cid = (body.character_id or services.config.load().pet_character).strip().lower()
    pack = services.character_packs.get_pack(cid)
    try:
        return await services.chat.send_message(
            cid,
            body.message,
            custom_prompt=pack.get("system_prompt") if pack else None,
            custom_name=pack.get("name") if pack else None,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, f"AI 接口返回 HTTP {exc.response.status_code}") from None
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"无法连接 AI 接口：{exc.__class__.__name__}") from None


@router.post("/chat/clear")
async def chat_clear(request: Request, body: ChatClearRequest | None = None) -> dict[str, Any]:
    _same_origin_guard(request)
    services = _services(request)
    cid = ((body.character_id if body else None) or services.config.load().pet_character).strip().lower()
    await services.chat.clear_history(cid)
    return {"ok": True, "character_id": cid, "history": []}


@router.post("/chat/test")
async def chat_test(request: Request) -> dict[str, Any]:
    _same_origin_guard(request)
    try:
        return await _services(request).chat.test_connection()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, f"AI 接口返回 HTTP {exc.response.status_code}") from None
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"无法连接 AI 接口：{exc.__class__.__name__}") from None


# --- Custom Character Packs ---

@router.get("/characters")
async def list_characters(request: Request, response: Response) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    packs = await asyncio.to_thread(_services(request).character_packs.list_packs)
    return {"custom_packs": packs}


@router.get("/characters/template")
async def character_template() -> Response:
    payload = json.dumps(CharacterPackManager.template_manifest(), ensure_ascii=False, indent=2) + "\n"
    return Response(
        payload.encode("utf-8"),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="manifest.json"'},
    )


@router.get("/characters/template.zip")
async def character_template_zip() -> Response:
    payload = await asyncio.to_thread(CharacterPackManager.build_template_zip)
    return Response(
        payload,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="deskpet-character-template.zip"'},
    )


@router.post("/characters/create", status_code=201)
async def create_character_pack(
    request: Request,
    pack_id: Annotated[str, Form()],
    name: Annotated[str, Form()],
    title: Annotated[str, Form()] = "",
    personality: Annotated[str, Form()] = "",
    accent: Annotated[str, Form()] = "#5B8DEF",
    system_prompt: Annotated[str, Form()] = "",
    greeting: Annotated[str, Form()] = "",
    idle: Annotated[UploadFile, File()] = ...,
    full: Annotated[UploadFile | None, File()] = None,
    pat: Annotated[UploadFile | None, File()] = None,
    degraded: Annotated[UploadFile | None, File()] = None,
) -> dict[str, Any]:
    _same_origin_guard(request)
    services = _services(request)
    uploads: dict[str, bytes] = {}
    for pose, upload in (("idle", idle), ("full", full), ("pat", pat), ("degraded", degraded)):
        if upload is None:
            continue
        try:
            data = await upload.read(MAX_SINGLE_IMAGE_BYTES + 1)
        finally:
            await upload.close()
        if len(data) > MAX_SINGLE_IMAGE_BYTES:
            raise HTTPException(413, f"图片 {pose} 超过 8 MB 大小限制")
        if data:
            uploads[pose] = data
    try:
        pack = await asyncio.to_thread(
            services.character_packs.create_from_uploads,
            pack_id=pack_id,
            name=name,
            title=title,
            personality=personality,
            accent=accent,
            system_prompt=system_prompt,
            greeting=greeting,
            sprites=uploads,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except (OSError, TimeoutError) as exc:
        raise ConfigIOError(f"无法保存自定义角色包：{exc}", services.character_packs.root) from None
    packs = await asyncio.to_thread(services.character_packs.list_packs)
    await services.event_bus.publish("characters.updated", {"custom_packs": packs})
    return pack


@router.post("/characters/import", status_code=201)
async def import_character_pack(
    request: Request,
    file: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    _same_origin_guard(request)
    services = _services(request)
    try:
        content = await file.read(MAX_ZIP_BYTES + 1)
    finally:
        await file.close()
    if len(content) > MAX_ZIP_BYTES:
        raise HTTPException(413, "角色包超过 20 MB 大小限制")
    try:
        pack = await asyncio.to_thread(services.character_packs.import_zip, file.filename or "pack.zip", content)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except (OSError, TimeoutError) as exc:
        raise ConfigIOError(f"无法导入自定义角色包：{exc}", services.character_packs.root) from None
    packs = await asyncio.to_thread(services.character_packs.list_packs)
    await services.event_bus.publish("characters.updated", {"custom_packs": packs})
    return pack


@router.delete("/characters/{pack_id}")
async def delete_character_pack(request: Request, pack_id: str) -> dict[str, Any]:
    _same_origin_guard(request)
    services = _services(request)
    try:
        deleted = await asyncio.to_thread(services.character_packs.delete_pack, pack_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except (OSError, TimeoutError) as exc:
        raise ConfigIOError(f"无法删除自定义角色包：{exc}", services.character_packs.root) from None
    if not deleted:
        raise HTTPException(404, "Character pack not found")
    async with services.config_update_lock:
        current = await asyncio.to_thread(services.config.load)
        if current.pet_character == pack_id.strip().lower():
            reverted = await asyncio.to_thread(services.config.update, {"pet_character": "codex"})
            await services.event_bus.publish("config.updated", ConfigManager.public_dump(reverted))
    packs = await asyncio.to_thread(services.character_packs.list_packs)
    await services.event_bus.publish("characters.updated", {"custom_packs": packs})
    return {"ok": True, "deleted": pack_id, "custom_packs": packs}


# --- Desktop Shell ---

@router.get("/desktop/status")
async def desktop_status(request: Request) -> dict[str, Any]:
    shell = getattr(request.app.state, "desktop_shell", None)
    if shell is not None:
        return await asyncio.to_thread(shell.status)
    return {
        "desktop_mode": False,
        "settings_visible": True,
        "companion_visible": False,
        "expanded_mode": "collapsed",
    }


@router.post("/desktop/companion")
async def show_desktop_companion(request: Request) -> dict[str, Any]:
    return await asyncio.to_thread(_desktop_shell(request).show_companion, True)


@router.post("/desktop/companion/hide")
async def hide_desktop_companion(request: Request) -> dict[str, Any]:
    return await asyncio.to_thread(_desktop_shell(request).hide_companion)


@router.post("/desktop/settings")
async def open_desktop_settings(request: Request) -> dict[str, Any]:
    return await asyncio.to_thread(_desktop_shell(request).open_settings_window, False)


@router.post("/desktop/quit")
async def quit_desktop(request: Request) -> dict[str, Any]:
    return await asyncio.to_thread(_desktop_shell(request).quit_app)
