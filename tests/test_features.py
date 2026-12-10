from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path
import shutil
import subprocess
import time
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from app import create_app

ROOT = Path(__file__).resolve().parent.parent

# Valid 1x1 transparent PNG bytes.
MINI_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc`\x00\x00"
    b"\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
)


@pytest.fixture
def client(tmp_path: Path):
    app = create_app(data_dir=tmp_path)
    with TestClient(app) as test_client:
        yield test_client


def test_pomodoro_lifecycle_and_completion(client: TestClient) -> None:
    initial = client.get("/api/pomodoro/status")
    assert initial.status_code == 200
    assert initial.json()["phase"] == "idle"
    assert initial.json()["running"] is False

    started = client.post("/api/pomodoro/start", json={"phase": "focus", "duration_min": 1, "task_label": "写代码"})
    assert started.status_code == 200
    body = started.json()
    assert body["phase"] == "focus"
    assert body["running"] is True
    assert body["total_sec"] == 60
    assert body["task_label"] == "写代码"

    paused = client.post("/api/pomodoro/pause")
    assert paused.status_code == 200
    assert paused.json()["paused"] is True

    resumed = client.post("/api/pomodoro/resume")
    assert resumed.status_code == 200
    assert resumed.json()["paused"] is False

    # Drive completion directly via PomodoroManager.step with a future timestamp.
    pomo = client.app.state.services.pomodoro
    cur_seq = client.app.state.services.event_bus._seq
    with client.websocket_connect(f"/ws/events?last_seq={cur_seq}") as ws:
        finished = asyncio.run(pomo.step(now=time.monotonic() + 120))
        assert finished is True
        event = ws.receive_json()
        assert event["event"] == "pomodoro.completed"
        assert event["payload"]["finished_phase"] == "focus"
        assert event["payload"]["next_phase"] == "short_break"
        assert event["payload"]["completed_sessions"] == 1

    reset = client.post("/api/pomodoro/reset")
    assert reset.status_code == 200
    assert reset.json()["phase"] == "idle"


def test_reminders_ack_snooze_trigger_and_focus_mute(client: TestClient) -> None:
    status = client.get("/api/reminders/status")
    assert status.status_code == 200
    assert status.json()["water_cups_today"] == 0
    assert status.json()["schedules"]["water"]["enabled"] is True

    with client.websocket_connect("/ws/events") as ws:
        triggered = client.post("/api/reminders/test", json={"kind": "water"})
        assert triggered.status_code == 200
        assert triggered.json()["kind"] == "water"
        ev = ws.receive_json()
        assert ev["event"] == "reminder.triggered"
        assert ev["payload"]["kind"] == "water"

    acked = client.post("/api/reminders/ack", json={"kind": "water"})
    assert acked.status_code == 200
    assert acked.json()["water_cups_today"] == 1
    assert acked.json()["active_reminder"] is None

    snoozed = client.post("/api/reminders/snooze", json={"kind": "water", "minutes": 15})
    assert snoozed.status_code == 200
    assert snoozed.json()["schedules"]["water"]["remaining_sec"] > 10 * 60

    # Enable focus mute and start focus: due reminder should be suppressed.
    assert client.put("/api/config", json={"reminder_mute_during_focus": True}).status_code == 200
    assert client.post("/api/pomodoro/start", json={"phase": "focus", "duration_min": 25}).status_code == 200
    reminders = client.app.state.services.reminders
    suppressed = asyncio.run(reminders.check_due(now=time.monotonic() + 99999))
    assert suppressed is None


def test_reminders_multi_instance_ack_and_corrupt_wellness_recovery(tmp_path: Path, directory_alias) -> None:
    from datetime import date
    import os
    import sys

    from core.config import ConfigIOError, ConfigManager
    from core.events import EventBus
    from core.reminders import ReminderManager

    # 1. Two independent instances sharing one data_dir sequentially ack water -> 1 -> 2
    shared = tmp_path / "shared"
    with TestClient(create_app(data_dir=shared)) as client_a, TestClient(create_app(data_dir=shared)) as client_b:
        r1 = client_a.post("/api/reminders/ack", json={"kind": "water"})
        assert r1.status_code == 200 and r1.json()["water_cups_today"] == 1
        r2 = client_b.post("/api/reminders/ack", json={"kind": "water"})
        assert r2.status_code == 200 and r2.json()["water_cups_today"] == 2
        assert client_a.get("/api/reminders/status").json()["water_cups_today"] == 2
        assert client_b.get("/api/reminders/status").json()["water_cups_today"] == 2
    disk = json.loads((shared / "wellness.json").read_text(encoding="utf-8"))
    assert disk["water_cups_today"] == 2

    # 2. Two real subprocesses with DIFFERENT TMPDIRs concurrently acking 1 cup each across 30 rounds -> 30/30 reach 2 cups
    proc_dir = tmp_path / "proc_shared"
    proc_dir.mkdir()
    link_dir = tmp_path / "proc_linked"
    directory_alias(link_dir, proc_dir)
    tmp_a = tmp_path / "rem_tmp_a"
    tmp_b = tmp_path / "rem_tmp_b"
    tmp_a.mkdir()
    tmp_b.mkdir()
    env_a = os.environ | {"TMPDIR": str(tmp_a), "TEMP": str(tmp_a), "TMP": str(tmp_a)}
    env_b = os.environ | {"TMPDIR": str(tmp_b), "TEMP": str(tmp_b), "TMP": str(tmp_b)}

    worker = (
        "import asyncio, sys, time\n"
        "from pathlib import Path\n"
        "from core.config import ConfigManager\n"
        "from core.events import EventBus\n"
        "from core.reminders import ReminderManager\n"
        "d = Path(sys.argv[1])\n"
        "go_at = float(sys.argv[2])\n"
        "mgr = ReminderManager(d, ConfigManager(d / 'settings.json'), EventBus())\n"
        "delay = go_at - time.time()\n"
        "if delay > 0:\n"
        "    time.sleep(delay)\n"
        "asyncio.run(mgr.ack('water'))\n"
    )
    today = date.today().isoformat()
    wellness_path = proc_dir / "wellness.json"
    rounds_ok = 0
    for _ in range(30):
        wellness_path.write_text(
            json.dumps({
                "date": today,
                "water_cups_today": 0,
                "eye_breaks_today": 0,
                "stretch_breaks_today": 0,
                "last_water_at": None,
            }),
            encoding="utf-8",
        )
        go_at = str(time.time() + 0.04)
        p1 = subprocess.Popen([sys.executable, "-c", worker, str(proc_dir), go_at], cwd=ROOT, env=env_a)
        p2 = subprocess.Popen([sys.executable, "-c", worker, str(link_dir), go_at], cwd=ROOT, env=env_b)
        assert p1.wait(timeout=15) == 0 and p2.wait(timeout=15) == 0
        if json.loads(wellness_path.read_text(encoding="utf-8"))["water_cups_today"] == 2:
            rounds_ok += 1
    assert rounds_ok == 30

    # Verify independent lock files & lock contention preserves existing wellness.json
    cfg_mgr = ConfigManager(proc_dir / "settings.json")
    rem_mgr = ReminderManager(link_dir, cfg_mgr, EventBus(), lock_timeout_sec=0.08)
    assert rem_mgr._lock_path == wellness_path.resolve().with_name(".wellness.json.lock")
    assert rem_mgr._lock_path != cfg_mgr._lock_path
    before_wellness = wellness_path.read_bytes()
    holder_script = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from core.config import lock_path_for, process_file_lock\n"
        "with process_file_lock(lock_path_for(Path(sys.argv[1]))):\n"
        "    print('LOCKED', flush=True)\n"
        "    time.sleep(2.0)\n"
    )
    holder = subprocess.Popen(
        [sys.executable, "-c", holder_script, str(wellness_path)],
        cwd=ROOT, env=env_a, stdout=subprocess.PIPE, text=True,
    )
    try:
        assert holder.stdout is not None and holder.stdout.readline().strip() == "LOCKED"
        with pytest.raises(ConfigIOError) as exc_info:
            asyncio.run(rem_mgr.ack("water"))
        assert str(rem_mgr._lock_path) in str(exc_info.value)
        assert wellness_path.read_bytes() == before_wellness
    finally:
        holder.terminate()
        holder.wait(timeout=5)

    # 3. Corrupt water_cups_today values (null, string, negative, bool) and normal 0
    for bad_value in (None, "abc", -5, True, 0):
        case_dir = tmp_path / f"case_{type(bad_value).__name__}_{bad_value}"
        case_dir.mkdir()
        (case_dir / "wellness.json").write_text(
            json.dumps({
                "date": today,
                "water_cups_today": bad_value,
                "eye_breaks_today": 4,
                "stretch_breaks_today": 2,
                "last_water_at": None,
            }),
            encoding="utf-8",
        )
        with TestClient(create_app(data_dir=case_dir)) as c:
            st = c.get("/api/reminders/status")
            assert st.status_code == 200
            body = st.json()
            assert body["water_cups_today"] == 0
            assert body["eye_breaks_today"] == 4
            assert body["stretch_breaks_today"] == 2

            acked = c.post("/api/reminders/ack", json={"kind": "water"})
            assert acked.status_code == 200
            ack_body = acked.json()
            assert ack_body["water_cups_today"] == 1
            assert ack_body["eye_breaks_today"] == 4
            assert ack_body["stretch_breaks_today"] == 2


def test_ai_chat_offline_and_key_redaction(client: TestClient) -> None:
    sent = client.post("/api/chat/send", json={"character_id": "codex", "message": "你好，今天写代码有点累"})
    assert sent.status_code == 200
    body = sent.json()
    assert body["provider"] == "offline"
    assert body["mood"] in {"pass", "stretch", "full", "hum", "thinking", "pat"}
    assert len(body["reply"]) > 5
    assert len(body["history"]) == 2

    hist = client.get("/api/chat/history", params={"character_id": "codex"})
    assert hist.status_code == 200
    assert len(hist.json()["history"]) == 2

    cleared = client.post("/api/chat/clear", json={"character_id": "codex"})
    assert cleared.status_code == 200
    assert cleared.json()["history"] == []

    # Save API key and confirm it is never echoed back in public config.
    cfg = client.put("/api/config", json={
        "ai_provider": "openai_compat",
        "ai_base_url": "https://api.example.com/v1",
        "ai_model": "gpt-4o-mini",
        "ai_api_key": "sk-secret-test-key",
    })
    assert cfg.status_code == 200
    assert "ai_api_key" not in cfg.json()
    assert cfg.json()["ai_api_key_set"] is True

    # Missing key check after clearing.
    cleared_cfg = client.put("/api/config", json={"ai_api_key": ""})
    assert cleared_cfg.status_code == 200
    assert cleared_cfg.json()["ai_api_key_set"] is False
    assert client.post("/api/chat/send", json={"message": "hello"}).status_code == 422


def test_ai_chat_remote_openai_compat_mood_parsing(client: TestClient, monkeypatch) -> None:
    assert client.put("/api/config", json={
        "ai_provider": "openai_compat",
        "ai_base_url": "https://mock.local/v1",
        "ai_model": "mock-gpt",
        "ai_api_key": "sk-mock",
    }).status_code == 200

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url, **kwargs):
            req = httpx.Request("POST", url)
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "[mood:full] 太棒啦，今天状态满血！"}}]},
                request=req,
            )

    monkeypatch.setattr("core.ai_chat.httpx.AsyncClient", FakeAsyncClient)
    resp = client.post("/api/chat/send", json={"character_id": "gemini", "message": "我写完功能啦"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["mood"] == "full"
    assert data["reply"] == "太棒啦，今天状态满血！"


def test_custom_character_pack_create_zip_import_security_and_delete(client: TestClient) -> None:
    tpl = client.get("/api/characters/template")
    assert tpl.status_code == 200
    assert tpl.json()["id"] == "my_cat"

    # Quick create via uploaded PNG sprite.
    created = client.post(
        "/api/characters/create",
        data={
            "pack_id": "orange_cat",
            "name": "橘猫酱",
            "personality": "慵懒可爱",
            "accent": "#F59E0B",
            "greeting": "喵～今天也要加油哦！",
        },
        files={"idle": ("idle.png", MINI_PNG, "image/png")},
    )
    assert created.status_code == 201
    pack = created.json()
    assert pack["id"] == "orange_cat"
    assert pack["sprite_urls"]["idle"] == "/custom-pets/orange_cat/idle.png"

    # Sprite serves safely with image/png.
    sprite_resp = client.get("/custom-pets/orange_cat/idle.png")
    assert sprite_resp.status_code == 200
    assert sprite_resp.content == MINI_PNG

    # Switch active character to custom pack, then delete it and verify automatic fallback to codex.
    switched = client.put("/api/config", json={"pet_character": "orange_cat"})
    assert switched.status_code == 200
    assert switched.json()["pet_character"] == "orange_cat"

    deleted = client.delete("/api/characters/orange_cat")
    assert deleted.status_code == 200
    assert client.get("/api/config").json()["pet_character"] == "codex"
    assert client.get("/custom-pets/orange_cat/idle.png").status_code == 404

    # Security guards: reserved builtin ID, #FF0000 accent, invalid image bytes.
    assert client.post(
        "/api/characters/create",
        data={"pack_id": "codex", "name": "冒充"},
        files={"idle": ("idle.png", MINI_PNG, "image/png")},
    ).status_code == 422
    assert client.post(
        "/api/characters/create",
        data={"pack_id": "red_pet", "name": "禁色", "accent": "#FF0000"},
        files={"idle": ("idle.png", MINI_PNG, "image/png")},
    ).status_code == 422
    assert client.post(
        "/api/characters/create",
        data={"pack_id": "bad_img", "name": "坏图"},
        files={"idle": ("idle.png", b"not-a-png", "image/png")},
    ).status_code == 422

    # Valid ZIP import with nested directory.
    good_zip = io.BytesIO()
    with zipfile.ZipFile(good_zip, "w") as zf:
        zf.writestr("shiba/manifest.json", json.dumps({"id": "shiba", "name": "柴犬酱", "accent": "#D97706"}))
        zf.writestr("shiba/idle.png", MINI_PNG)
        zf.writestr("shiba/pat.png", MINI_PNG)
    imported = client.post(
        "/api/characters/import",
        files={"file": ("shiba.zip", good_zip.getvalue(), "application/zip")},
    )
    assert imported.status_code == 201
    assert imported.json()["id"] == "shiba"
    assert set(imported.json()["sprites"].keys()) == {"idle", "pat"}

    # Zip Slip attack rejected.
    evil_zip = io.BytesIO()
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../escape.png", MINI_PNG)
    assert client.post(
        "/api/characters/import",
        files={"file": ("evil.zip", evil_zip.getvalue(), "application/zip")},
    ).status_code == 422


def test_frontend_custom_pack_registration_with_node() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    script = r"""
    const art = require('./static/pet-art.js');
    art.registerCustomCharacters([{
        id: 'mochi_cat',
        name: '麻薯猫',
        title: '麻薯猫 · 自定义',
        personality: '软乎乎',
        accent: '#EC4899',
        has_blink: false,
        sprite_urls: { idle: '/custom-pets/mochi_cat/idle.png', pat: '/custom-pets/mochi_cat/pat.png' },
        lines: { greeting: ['喵呜，麻薯猫上线啦！'] },
    }]);
    const idleUrl = art.getPetSpriteUrl('mochi_cat', 'idle');
    const fallbackUrl = art.getPetSpriteUrl('mochi_cat', 'full');
    const patUrl = art.getPetSpriteUrl('mochi_cat', 'pat');
    const line = art.buildSpeechLine('mochi_cat', 'greeting', 0);
    console.log(JSON.stringify({ idleUrl, fallbackUrl, patUrl, line, isCustom: Boolean(art.PET_CHARACTERS.mochi_cat?.isCustom) }));
    """
    proc = subprocess.run([node, "-e", script], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True)
    data = json.loads(proc.stdout)
    assert data["isCustom"] is True
    assert data["idleUrl"] == "/custom-pets/mochi_cat/idle.png"
    assert data["fallbackUrl"] == "/custom-pets/mochi_cat/idle.png"
    assert data["patUrl"] == "/custom-pets/mochi_cat/pat.png"
    assert data["line"] == "喵呜，麻薯猫上线啦！"
