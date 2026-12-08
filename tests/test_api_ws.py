from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app import create_app
from core.version import APP_NAME, APP_VERSION


@pytest.fixture
def client(tmp_path: Path):
    app = create_app(data_dir=tmp_path)
    with TestClient(app) as test_client:
        yield test_client


def test_health_and_pages_offline(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "app": APP_NAME, "version": APP_VERSION}

    for path in ("/", "/companion"):
        resp = client.get(path)
        assert resp.status_code == 200
        body = resp.text
        assert "cdn.jsdelivr.net" not in body.casefold()
        assert "#ff0000" not in body.casefold()
        assert "/static/vendor/alpine.min.js" in body


def test_config_roundtrip_validation_and_ws_sync(client: TestClient) -> None:
    initial = client.get("/api/config")
    assert initial.status_code == 200
    data = initial.json()
    assert data["companion_mode"] == "pet"
    assert data["pet_character"] == "codex"
    assert data["pet_size"] == "md"
    assert data["pet_edge_cling_enabled"] is True
    assert data["pet_edge_cling_delay_sec"] == 35
    assert data["pet_chatter_enabled"] is True
    assert data["companion_hide_taskbar"] is True
    assert data["companion_surface"] == "glass"
    assert "launch_at_login" in data
    assert "launch_at_login_supported" in data

    with client.websocket_connect("/ws/events") as ws:
        updated = client.put("/api/config", json={
            "pet_character": "gemini",
            "pet_size": "lg",
            "theme": "dark",
            "companion_surface": "high_contrast",
            "companion_hide_taskbar": False,
            "pet_edge_cling_delay_sec": 60,
            "pet_chatter_enabled": False,
        })
        assert updated.status_code == 200
        assert updated.json()["pet_character"] == "gemini"
        assert updated.json()["companion_surface"] == "high_contrast"
        assert updated.json()["companion_hide_taskbar"] is False
        event = ws.receive_json()
        assert event["event"] == "config.updated"
        assert event["payload"]["pet_character"] == "gemini"
        assert event["payload"]["pet_size"] == "lg"
        assert event["payload"]["companion_surface"] == "high_contrast"
        assert event["payload"]["pet_chatter_enabled"] is False

    for bad_patch in (
        {"companion_mode": "off"},
        {"companion_surface": "neon"},
        {"pet_character": "unknown"},
        {"pet_size": "xxl"},
        {"pet_edge_cling_delay_sec": 5},
        {"pet_edge_cling_delay_sec": 999},
    ):
        assert client.put("/api/config", json=bad_patch).status_code == 422


def test_config_save_survives_shell_failure(client: TestClient) -> None:
    broken_shell = MagicMock()
    broken_shell.on_config_updated.side_effect = RuntimeError("window closed")
    client.app.state.desktop_shell = broken_shell
    resp = client.put("/api/config", json={"pet_character": "claude"})
    assert resp.status_code == 200
    assert resp.json()["pet_character"] == "claude"
    broken_shell.on_config_updated.assert_called_once()


def test_pet_action_broadcast_and_guards(client: TestClient) -> None:
    with client.websocket_connect("/ws/events") as ws:
        resp = client.post("/api/pet/action", json={"action": "gemini_banana", "speech": "接住香蕉画笔！"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert body["action"] == "gemini_banana"
        frame = ws.receive_json()
        assert frame["event"] == "pet.action"
        assert frame["payload"] == {"action": "gemini_banana", "speech": "接住香蕉画笔！"}

    assert client.post("/api/pet/action", json={"action": "not_a_real_pose"}).status_code == 422
    assert client.post(
        "/api/pet/action",
        json={"action": "full"},
        headers={"Origin": "https://evil.example"},
    ).status_code == 403


def test_desktop_api_bridge_and_origin_guard(client: TestClient) -> None:
    status = client.get("/api/desktop/status")
    assert status.status_code == 200
    assert status.json()["desktop_mode"] is False
    assert client.post("/api/desktop/settings").status_code == 501

    shell = MagicMock()
    shell.status.return_value = {"desktop_mode": True, "settings_visible": False, "companion_visible": True, "expanded_mode": "collapsed"}
    shell.open_settings_window.return_value = {"ok": True, "settings_visible": True, "companion_visible": True}
    shell.show_companion.return_value = {"ok": True, "settings_visible": False, "companion_visible": True}
    shell.hide_companion.return_value = {"ok": True, "settings_visible": False, "companion_visible": False}
    shell.quit_app.return_value = {"ok": True, "quitting": True}
    client.app.state.desktop_shell = shell

    assert client.get("/api/desktop/status").json()["desktop_mode"] is True
    assert client.post("/api/desktop/settings", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/desktop/settings", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.post("/api/desktop/settings").json()["settings_visible"] is True
    shell.open_settings_window.assert_called_once_with(False)
    assert client.post("/api/desktop/companion").json()["companion_visible"] is True
    shell.show_companion.assert_called_once_with(True)
    assert client.post("/api/desktop/companion/hide").json()["companion_visible"] is False
    shell.hide_companion.assert_called_once_with()
    assert client.post("/api/desktop/quit").json()["quitting"] is True
    shell.quit_app.assert_called_once_with()


def test_corrupt_settings_json_recovers_with_backup_and_qa_guards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import main as launcher

    bad_file = tmp_path / "settings.json"
    bad_file.write_text('{"theme":', encoding="utf-8")

    with TestClient(create_app(data_dir=tmp_path)) as test_client:
        cfg = test_client.get("/api/config")
        assert cfg.status_code == 200
        assert cfg.json()["theme"] == "light"
        saved = test_client.put("/api/config", json={"theme": "dark"})
        assert saved.status_code == 200 and saved.json()["theme"] == "dark"

    backups = list(tmp_path.glob("settings.json.corrupt.*"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == '{"theme":'

    # Companion panel x-show element must NOT carry :style string that clobbers display:none
    root = Path(__file__).resolve().parent.parent
    comp_html = (root / "static" / "companion.html").read_text(encoding="utf-8")
    comp_css = (root / "static" / "companion.css").read_text(encoding="utf-8")
    panel_tag = comp_html.split('id="companion-panel"', 1)[1].split(">", 1)[0]
    assert ":style=" not in panel_tag
    assert "@media (max-width: 440px)" in comp_css

    # SIGINT (KeyboardInterrupt) in --no-browser mode exits cleanly without raising
    monkeypatch.setattr(launcher.asyncio, "run", lambda coro: (coro.close(), (_ for _ in ()).throw(KeyboardInterrupt()))[1])
    launcher.main(["--no-browser", "--port", "0"])
