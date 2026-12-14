from __future__ import annotations

from datetime import date, datetime, timedelta
import json
import math
from pathlib import Path
import re
from threading import RLock
from typing import Any
from uuid import uuid4

from core.config import lock_path_for, process_file_lock
from core.events import EventBus
from core.fs_atomic import atomic_write_text


ACCESSORY_CATALOG = [
    {"id": "sprout", "label": "小嫩芽", "icon": "🌱", "unlock_level": 1},
    {"id": "bow", "label": "蝴蝶结", "icon": "🎀", "unlock_level": 2},
    {"id": "headphones", "label": "发光耳机", "icon": "🎧", "unlock_level": 3},
    {"id": "crown", "label": "小金冠", "icon": "👑", "unlock_level": 4},
    {"id": "sunglasses", "label": "酷炫墨镜", "icon": "🕶️", "unlock_level": 5},
    {"id": "halo", "label": "天使光环", "icon": "😇", "unlock_level": 6},
    {"id": "scarf", "label": "冬日围巾", "icon": "🧣", "unlock_level": 7},
    {"id": "moon_charm", "label": "星月挂饰", "icon": "🌙", "unlock_level": 8},
]
BOND_TITLES = (
    "初次相伴", "熟悉桌友", "默契搭档", "贴心小伴", "桌边挚友",
    "心有灵犀", "专属守护", "灵魂共鸣", "星辰同行", "永恒羁绊",
)
EVENT_XP = {
    "pat": 3, "action": 4, "toy": 5, "chat": 6, "water": 8,
    "eye": 8, "stretch": 8, "todo_done": 12, "pomodoro": 25, "goodnight": 10,
}
MAX_ACTIVE_TODOS = 5
MAX_STORED_TODOS = 12
MAX_DIARY_DAYS = 14
_DAILY_COUNTERS = {
    "pat": "pats", "action": "actions", "toy": "toys", "chat": "chats",
    "pomodoro": "pomodoros", "water": "water_cups", "eye": "eye_breaks",
    "stretch": "stretch_breaks", "todo_done": "todos_done",
}
_CHARACTER_ID = re.compile(r"^[a-z][a-z0-9_-]{1,31}$")
_BUILTIN_CHARACTERS = ("codex", "gemini", "claude")


def _default_state() -> dict[str, Any]:
    return {"bonds": {}, "daily": {}, "todos": [], "goodnight": None}


def _level(xp: int) -> int:
    return min(10, 1 + math.isqrt(max(0, xp) // 25))


def _unlocked(level: int) -> list[str]:
    return [item["id"] for item in ACCESSORY_CATALOG if item["unlock_level"] <= level]


def _validate_character(character_id: str) -> None:
    if not _CHARACTER_ID.fullmatch(character_id):
        raise ValueError("无效的角色 ID")


def _bond(state: dict, character_id: str) -> dict:
    return state["bonds"].setdefault(character_id, {"xp": 0, "equipped_accessory": "none"})


def _award_event(state: dict, kind: str, character_id: str, day: str, amount: int = 1) -> int:
    xp_per_event = EVENT_XP[kind]
    gained = xp_per_event * amount
    if kind == "goodnight":
        bookmark = state["goodnight"]
        last_date = state.get("last_goodnight_xp_date", bookmark["date"] if bookmark else None)
        if last_date == day:
            return 0
        state["last_goodnight_xp_date"] = day
    else:
        counts = state["daily"].setdefault(day, dict.fromkeys(_DAILY_COUNTERS.values(), 0))
        counter = _DAILY_COUNTERS[kind]
        previous = counts.get(counter, 0)
        counts[counter] = previous + amount
        if kind in {"pat", "action", "toy"}:
            gained = min(gained, max(0, 180 - previous * xp_per_event))
    _bond(state, character_id)["xp"] += gained
    return gained


class CompanionStateManager:
    def __init__(self, data_dir: Path, event_bus: EventBus) -> None:
        self._path = data_dir / "companion_state.json"
        self._lock_path = lock_path_for(self._path)
        self._lock = RLock()
        self._bus = event_bus

    def _load(self) -> dict:
        try:
            state = json.loads(self._path.read_text(encoding="utf-8"))
            if (
                not isinstance(state, dict)
                or not isinstance(state.get("bonds"), dict)
                or not isinstance(state.get("daily"), dict)
                or not isinstance(state.get("todos"), list)
                or (state.get("goodnight") is not None and not isinstance(state["goodnight"], dict))
            ):
                raise ValueError("Invalid companion state")
            state.setdefault("goodnight", None)
            return state
        except FileNotFoundError:
            return _default_state()
        except ValueError:
            backup = self._path.with_name(
                f"{self._path.name}.corrupt-{datetime.now():%Y%m%dT%H%M%S%f}"
            )
            try:
                self._path.replace(backup)
            except OSError:
                pass
            return _default_state()

    def _save(self, state: dict) -> None:
        for day in sorted(state["daily"], reverse=True)[MAX_DIARY_DAYS:]:
            del state["daily"][day]
        atomic_write_text(self._path, json.dumps(state, ensure_ascii=False, indent=2) + "\n")

    def _snapshot(self, state: dict, today: date, character_id: str | None = None) -> dict:
        def diary(day: str) -> dict:
            counts = state["daily"].get(day, {})
            return {"date": day, **{key: counts.get(key, 0) for key in _DAILY_COUNTERS.values()}}

        characters = dict.fromkeys((*_BUILTIN_CHARACTERS, *state["bonds"]))
        if character_id and _CHARACTER_ID.fullmatch(character_id):
            characters[character_id] = None
        bonds = {}
        for cid in characters:
            bond = state["bonds"].get(cid, {})
            xp = bond.get("xp", 0)
            level = _level(xp)
            bonds[cid] = {
                "xp": xp,
                "level": level,
                "title": BOND_TITLES[level - 1],
                "next_level_xp": None if level == 10 else level ** 2 * 25,
                "unlocked_accessories": _unlocked(level),
                "equipped_accessory": bond.get("equipped_accessory", "none"),
            }

        today_key = today.isoformat()
        cutoff = (today - timedelta(days=6)).isoformat()
        return {
            "bonds": bonds,
            "accessory_catalog": [item.copy() for item in ACCESSORY_CATALOG],
            "today": diary(today_key),
            "recent_days": [
                diary(day) for day in sorted(state["daily"], reverse=True)
                if cutoff <= day <= today_key
            ],
            "todos": state["todos"],
            "goodnight": state["goodnight"],
        }

    def snapshot(self, character_id: str | None = None) -> dict:
        with self._lock, process_file_lock(self._lock_path):
            return self._snapshot(self._load(), date.today(), character_id)

    async def record_event(self, kind: str, character_id: str, *, amount: int = 1) -> dict:
        if kind not in EVENT_XP:
            raise ValueError("无效的互动事件")
        if type(amount) is not int or amount < 1:
            raise ValueError("互动次数必须为正整数")
        _validate_character(character_id)
        with self._lock, process_file_lock(self._lock_path):
            today = date.today()
            state = self._load()
            previous_level = _level(_bond(state, character_id)["xp"])
            gained = _award_event(state, kind, character_id, today.isoformat(), amount)
            self._save(state)
            snapshot = self._snapshot(state, today, character_id)
        await self._bus.publish("companion.state", snapshot)
        bond = snapshot["bonds"][character_id]
        unlocked_before = _unlocked(previous_level)
        return {
            "state": snapshot,
            "xp_gained": gained,
            "leveled_up": bond["level"] > previous_level,
            "new_level": bond["level"],
            "newly_unlocked": [item for item in bond["unlocked_accessories"] if item not in unlocked_before],
        }

    async def equip_accessory(self, character_id: str, accessory_id: str) -> dict:
        _validate_character(character_id)
        with self._lock, process_file_lock(self._lock_path):
            state = self._load()
            bond = _bond(state, character_id)
            if accessory_id != "none" and accessory_id not in _unlocked(_level(bond["xp"])):
                raise ValueError("该头饰尚未解锁或不存在")
            bond["equipped_accessory"] = accessory_id
            self._save(state)
            snapshot = self._snapshot(state, date.today(), character_id)
        await self._bus.publish("companion.state", snapshot)
        return snapshot

    async def add_todo(self, text: str) -> dict:
        text = text.strip()
        if not 1 <= len(text) <= 60:
            raise ValueError("待办事项须包含 1 到 60 个字符")
        with self._lock, process_file_lock(self._lock_path):
            state = self._load()
            todos = state["todos"]
            if sum(not todo["done"] for todo in todos) >= MAX_ACTIVE_TODOS:
                raise ValueError("最多同时保留 5 条待办事项")
            now = datetime.now().astimezone()
            item = {
                "id": uuid4().hex[:10], "text": text, "done": False,
                "created_at": now.isoformat(), "done_at": None,
            }
            todos.append(item)
            if len(todos) > MAX_STORED_TODOS:
                oldest_done = next(i for i, todo in enumerate(todos) if todo["done"])
                del todos[oldest_done]
            self._save(state)
            snapshot = self._snapshot(state, now.date())
        await self._bus.publish("companion.state", snapshot)
        return {"todo": item, "state": snapshot}

    async def toggle_todo(self, todo_id: str, done: bool, character_id: str) -> dict:
        _validate_character(character_id)
        with self._lock, process_file_lock(self._lock_path):
            state = self._load()
            todos = state["todos"]
            item = next((todo for todo in todos if todo["id"] == todo_id), None)
            if item is None:
                raise KeyError(todo_id)
            now = datetime.now().astimezone()
            awarded = done and not item["done"]
            if done != item["done"]:
                if not done and sum(not todo["done"] for todo in todos) >= MAX_ACTIVE_TODOS:
                    raise ValueError("最多同时保留 5 条待办事项")
                item["done"] = done
                item["done_at"] = now.isoformat() if done else None
                if awarded:
                    _award_event(state, "todo_done", character_id, now.date().isoformat())
            self._save(state)
            snapshot = self._snapshot(state, now.date(), character_id)
        await self._bus.publish("companion.state", snapshot)
        return {"todo": item, "awarded": awarded, "state": snapshot}

    async def delete_todo(self, todo_id: str) -> dict:
        with self._lock, process_file_lock(self._lock_path):
            state = self._load()
            todos = state["todos"]
            index = next((i for i, todo in enumerate(todos) if todo["id"] == todo_id), None)
            if index is None:
                raise KeyError(todo_id)
            del todos[index]
            self._save(state)
            snapshot = self._snapshot(state, date.today())
        await self._bus.publish("companion.state", snapshot)
        return {"ok": True, "state": snapshot}

    async def save_goodnight(self, character_id: str, pose: str = "s_asleep", note: str = "") -> dict:
        _validate_character(character_id)
        with self._lock, process_file_lock(self._lock_path):
            now = datetime.now().astimezone()
            state = self._load()
            day = now.date().isoformat()
            _award_event(state, "goodnight", character_id, day)
            bookmark = {
                "active": True, "character_id": character_id, "pose": pose, "note": note,
                "saved_at": now.isoformat(), "date": day,
            }
            state["goodnight"] = bookmark
            self._save(state)
            snapshot = self._snapshot(state, now.date(), character_id)
        await self._bus.publish("companion.state", snapshot)
        return {"goodnight": bookmark, "state": snapshot}

    async def consume_goodnight(self, *, force: bool = False, now: datetime | None = None) -> dict:
        with self._lock, process_file_lock(self._lock_path):
            state = self._load()
            now = now if now is not None else datetime.now().astimezone()
            today = now.date()
            bookmark = state["goodnight"]
            if not bookmark or not bookmark["active"] or not (
                force or today.isoformat() != bookmark["date"]
                or now.timestamp() - datetime.fromisoformat(bookmark["saved_at"]).timestamp() >= 4 * 3600
            ):
                return {"consumed": False, "bookmark": None, "state": self._snapshot(state, today)}
            state.setdefault("last_goodnight_xp_date", bookmark["date"])
            state["goodnight"] = None
            self._save(state)
            snapshot = self._snapshot(state, today, bookmark["character_id"])
        await self._bus.publish("companion.state", snapshot)
        return {"consumed": True, "bookmark": bookmark, "state": snapshot}
