from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import time

from fastapi.testclient import TestClient
import pytest

from app import create_app
from core.companion_state import CompanionStateManager
from core.events import EventBus


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path)) as test_client:
        yield test_client


def test_companion_config_round_trip(client):
    defaults = {
        "sound_enabled": False,
        "sound_volume": 0.35,
        "pet_roam_enabled": False,
        "pet_wake_greeting_enabled": True,
        "pet_accessory_visible": True,
    }
    updated = {
        "sound_enabled": True,
        "sound_volume": 0.65,
        "pet_roam_enabled": True,
        "pet_wake_greeting_enabled": False,
        "pet_accessory_visible": False,
    }
    initial = client.get("/api/config").json()
    assert {key: initial[key] for key in defaults} == defaults
    response = client.put("/api/config", json=updated)
    assert response.status_code == 200
    assert client.put("/api/config", json={"sound_volume": 2.0}).status_code == 422
    current = client.get("/api/config").json()
    assert {key: current[key] for key in updated} == updated


def test_corrupt_state_recovery(client, tmp_path):
    path = tmp_path / "companion_state.json"
    original = '{"损坏":'
    path.write_text(original, encoding="utf-8")
    response = client.get("/api/companion-state", params={"character_id": "custom_pet"})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert set(response.json()["bonds"]) == {"codex", "gemini", "claude", "custom_pet"}
    assert response.json()["bonds"]["codex"]["xp"] == 0
    backup, = tmp_path.glob("companion_state.json.corrupt-*")
    assert backup.read_text(encoding="utf-8") == original
    assert client.post("/api/companion-state/event", json={"kind": "pat"}).status_code == 200
    assert client.get("/api/companion-state").json()["today"]["pats"] == 1


def test_xp_and_accessory_unlocks(client):
    accessory_url = "/api/companion-state/accessory"
    event_url = "/api/companion-state/event"
    assert client.post(accessory_url, json={"accessory_id": "bow"}).status_code == 422
    assert client.post(event_url, json={"kind": "unknown"}).status_code == 422
    response = client.post(event_url, json={"kind": "pomodoro"})
    assert response.status_code == 200
    result = response.json()
    assert result["xp_gained"] == 25
    assert result["leveled_up"] is True
    assert result["new_level"] == 2
    assert result["newly_unlocked"] == ["bow"]
    assert result["state"]["bonds"]["codex"]["next_level_xp"] == 100

    response = client.post(accessory_url, json={"accessory_id": "bow"})
    assert response.status_code == 200
    assert response.json()["bonds"]["codex"]["equipped_accessory"] == "bow"
    assert client.post(accessory_url, json={"accessory_id": "none"}).status_code == 200


def test_daily_event_xp_cap_survives_reload(tmp_path):
    async def exercise():
        bus = EventBus()
        manager = CompanionStateManager(tmp_path, bus)
        first = await manager.record_event("toy", "codex", amount=35)
        reloaded = CompanionStateManager(tmp_path, bus)
        second = await reloaded.record_event("toy", "claude", amount=3)
        assert first["xp_gained"] == 175
        assert second["xp_gained"] == 5
        assert second["state"]["today"]["toys"] == 38
        assert (await reloaded.record_event("toy", "codex"))["xp_gained"] == 0
        assert (await reloaded.record_event("pat", "codex"))["xp_gained"] == 3

    asyncio.run(exercise())


def test_todo_crud_and_xp(client):
    assert client.post("/api/todos", json={"text": "   "}).status_code == 422
    assert client.post("/api/todos", json={"text": "读" * 61}).status_code == 422
    first = client.post("/api/todos", json={"text": "  喝水  "})
    assert first.status_code == 201
    todo = first.json()["todo"]
    assert todo["text"] == "喝水"
    url = f"/api/todos/{todo['id']}"
    for index in range(4):
        assert client.post("/api/todos", json={"text": f"待办 {index}"}).status_code == 201
    assert client.post("/api/todos", json={"text": "第六条"}).status_code == 422

    response = client.patch(url, json={"done": True, "character_id": "gemini"})
    assert response.status_code == 200
    result = response.json()
    assert result["todo"]["done_at"]
    assert result["awarded"] is True
    assert result["state"]["today"]["todos_done"] == 1
    assert result["state"]["bonds"]["gemini"]["xp"] == 12
    assert client.patch(url, json={"done": True}).json()["awarded"] is False

    reopened = client.patch(url, json={"done": False}).json()
    assert reopened["todo"]["done_at"] is None
    assert reopened["awarded"] is False
    assert reopened["state"]["bonds"]["gemini"]["xp"] == 12
    assert client.delete(url).json()["ok"] is True
    assert client.delete(url).status_code == 404
    assert client.patch(url, json={"done": True}).status_code == 404


def test_goodnight_bookmark(client):
    response = client.post("/api/goodnight", json={"character_id": "claude", "note": "晚安"})
    assert response.status_code == 200
    result = response.json()
    bookmark = result["goodnight"]
    assert bookmark["active"] is True
    assert bookmark["pose"] == "s_asleep"
    assert bookmark["note"] == "晚安"
    assert result["state"]["bonds"]["claude"]["xp"] == 10

    immediate = client.post("/api/goodnight/consume").json()
    assert immediate["consumed"] is False
    assert immediate["state"]["goodnight"] == bookmark
    forced = client.post("/api/goodnight/consume", json={"force": True}).json()
    assert forced["consumed"] is True
    assert forced["bookmark"] == bookmark
    assert forced["state"]["goodnight"] is None
    saved_again = client.post("/api/goodnight", json={"character_id": "claude"}).json()
    assert saved_again["state"]["bonds"]["claude"]["xp"] == 10


def test_goodnight_expires_after_four_hours(tmp_path):
    async def exercise():
        manager = CompanionStateManager(tmp_path, EventBus())
        result = await manager.save_goodnight("codex")
        bookmark = result["goodnight"]
        later = datetime.fromisoformat(bookmark["saved_at"]) + timedelta(hours=5)
        consumed = await manager.consume_goodnight(now=later)
        assert consumed["consumed"] is True
        assert consumed["bookmark"] == bookmark
        assert consumed["state"]["goodnight"] is None

    asyncio.run(exercise())


def test_reminders_chat_and_pomodoro_record_events(client):
    for kind in ("water", "eye", "stretch"):
        response = client.post("/api/reminders/ack", json={"kind": kind})
        assert response.status_code == 200
    assert client.post("/api/chat/send", json={"message": "你好"}).status_code == 200

    services = client.app.state.services
    assert client.post("/api/pomodoro/start", json={"duration_min": 1}).status_code == 200
    assert client.portal.call(services.pomodoro.step, time.monotonic() + 61) is True

    state = client.get("/api/companion-state").json()
    for counter in ("water_cups", "eye_breaks", "stretch_breaks", "chats", "pomodoros"):
        assert state["today"][counter] == 1
    assert state["bonds"]["codex"]["xp"] == 55


@pytest.mark.parametrize(("method", "path", "body"), [
    ("POST", "/api/companion-state/event", {"kind": "pat"}),
    ("POST", "/api/companion-state/accessory", {"accessory_id": "sprout"}),
    ("POST", "/api/todos", {"text": "喝水"}),
    ("PATCH", "/api/todos/missing", {"done": True}),
    ("DELETE", "/api/todos/missing", None),
    ("POST", "/api/goodnight", {}),
    ("POST", "/api/goodnight/consume", {"force": True}),
])
def test_companion_mutations_require_same_origin(client, method, path, body):
    response = client.request(method, path, json=body, headers={"Origin": "https://other.example"})
    assert response.status_code == 403
