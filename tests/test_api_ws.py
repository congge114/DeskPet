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


def test_openapi_schema_and_character_create_required_idle(client: TestClient) -> None:
    resp = client.get("/openapi.json")
    assert resp.status_code == 200
    schema = resp.json()
    assert "openapi" in schema
    create_op = schema["paths"]["/api/characters/create"]["post"]
    body_ref = create_op["requestBody"]["content"]["multipart/form-data"]["schema"]["$ref"]
    model_name = body_ref.rsplit("/", 1)[-1]
    required_fields = schema["components"]["schemas"][model_name]["required"]
    assert {"pack_id", "name", "idle"}.issubset(set(required_fields))

    docs = client.get("/docs")
    assert docs.status_code == 200
    assert "/openapi.json" in docs.text

    # Omitting required idle file must still be rejected with 422
    missing_idle = client.post("/api/characters/create", data={"pack_id": "no_idle", "name": "NoIdle"})
    assert missing_idle.status_code == 422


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


def test_multi_instance_concurrent_config_updates_no_lost_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, directory_alias,
) -> None:
    import json
    import os
    import subprocess
    import sys
    import time

    from core.config import ConfigIOError, ConfigManager, lock_path_for, process_file_lock

    root = Path(__file__).resolve().parent.parent
    data_dir = tmp_path / "shared_data"
    data_dir.mkdir()
    settings_path = data_dir / "settings.json"
    link_dir = tmp_path / "linked_data"
    directory_alias(link_dir, data_dir)
    linked_settings = link_dir / "settings.json"

    tmp_a = tmp_path / "tmp_a"
    tmp_b = tmp_path / "tmp_b"
    tmp_a.mkdir()
    tmp_b.mkdir()
    monkeypatch.setenv("TMPDIR", str(tmp_a))
    lock_a = lock_path_for(settings_path)
    monkeypatch.setenv("TMPDIR", str(tmp_b))
    lock_b = lock_path_for(linked_settings)
    assert lock_a == lock_b == settings_path.resolve().with_name(".settings.json.lock")
    assert str(tmp_a) not in str(lock_a) and str(tmp_b) not in str(lock_b)

    env_a = os.environ | {"TMPDIR": str(tmp_a), "TEMP": str(tmp_a), "TMP": str(tmp_a)}
    env_b = os.environ | {"TMPDIR": str(tmp_b), "TEMP": str(tmp_b), "TMP": str(tmp_b)}

    worker = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from core.config import ConfigManager\n"
        "cfg = ConfigManager(Path(sys.argv[1]))\n"
        "key, val, go_at = sys.argv[2], sys.argv[3], float(sys.argv[4])\n"
        "delay = go_at - time.time()\n"
        "if delay > 0:\n"
        "    time.sleep(delay)\n"
        "cfg.update({key: val})\n"
    )

    preserved = 0
    for idx in range(30):
        theme = "dark" if idx % 2 == 0 else "light"
        size = "lg" if idx % 2 == 0 else "sm"
        baseline_theme = "light" if theme == "dark" else "dark"
        baseline_size = "sm" if size == "lg" else "lg"
        settings_path.write_text(json.dumps({"theme": baseline_theme, "pet_size": baseline_size}), encoding="utf-8")

        go_at = str(time.time() + 0.04)
        p1 = subprocess.Popen(
            [sys.executable, "-c", worker, str(settings_path), "theme", theme, go_at],
            cwd=root, env=env_a,
        )
        p2 = subprocess.Popen(
            [sys.executable, "-c", worker, str(linked_settings), "pet_size", size, go_at],
            cwd=root, env=env_b,
        )
        assert p1.wait(timeout=15) == 0
        assert p2.wait(timeout=15) == 0

        data = json.loads(settings_path.read_text(encoding="utf-8"))
        if data["theme"] == theme and data["pet_size"] == size:
            preserved += 1
    assert preserved == 30

    # Lock timeout must refuse to write and preserve existing bytes on disk
    before_bytes = settings_path.read_bytes()
    holder_script = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from core.config import lock_path_for, process_file_lock\n"
        "with process_file_lock(lock_path_for(Path(sys.argv[1]))):\n"
        "    print('LOCKED', flush=True)\n"
        "    time.sleep(2.0)\n"
    )
    holder = subprocess.Popen(
        [sys.executable, "-c", holder_script, str(settings_path)],
        cwd=root, env=env_a, stdout=subprocess.PIPE, text=True,
    )
    try:
        assert holder.stdout is not None and holder.stdout.readline().strip() == "LOCKED"
        contended = ConfigManager(linked_settings, lock_timeout_sec=0.08)
        with pytest.raises(ConfigIOError) as exc_info:
            contended.update({"theme": "system"})
        assert str(lock_a) in str(exc_info.value)
        assert settings_path.read_bytes() == before_bytes
    finally:
        holder.terminate()
        holder.wait(timeout=5)

    # Also verify two FastAPI instances sharing the same data_dir preserve both PUT /api/config fields
    from concurrent.futures import ThreadPoolExecutor

    with TestClient(create_app(data_dir=data_dir)) as client_a, TestClient(create_app(data_dir=data_dir)) as client_b:
        assert client_a.put("/api/config", json={"theme": "light", "pet_size": "sm"}).status_code == 200
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(client_a.put, "/api/config", json={"theme": "dark"})
            f2 = pool.submit(client_b.put, "/api/config", json={"pet_size": "lg"})
            assert f1.result().status_code == 200
            assert f2.result().status_code == 200
        final = client_a.get("/api/config").json()
        assert final["theme"] == "dark" and final["pet_size"] == "lg"


def test_settings_directory_cold_start_and_unwritable_dir_recovery(tmp_path: Path) -> None:
    import os

    # 1. settings.json is a directory on cold start -> backed up, no IsADirectoryError, recoverable
    dir_case = tmp_path / "dir_case"
    dir_case.mkdir()
    bad_dir = dir_case / "settings.json"
    bad_dir.mkdir()
    (bad_dir / "keep.txt").write_text("user-data", encoding="utf-8")

    with TestClient(create_app(data_dir=dir_case)) as test_client:
        cfg = test_client.get("/api/config")
        assert cfg.status_code == 200
        assert cfg.json()["theme"] == "light"
        saved = test_client.put("/api/config", json={"theme": "dark"})
        assert saved.status_code == 200 and saved.json()["theme"] == "dark"

    dir_backups = list(dir_case.glob("settings.json.dir-backup.*"))
    assert len(dir_backups) == 1 and dir_backups[0].is_dir()
    assert (dir_backups[0] / "keep.txt").read_text(encoding="utf-8") == "user-data"

    if os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0):
        return

    # 2. Unwritable config directory -> HTTP 503 with path & guidance, original bytes intact, retry succeeds after chmod
    ro_case = tmp_path / "ro_case"
    ro_case.mkdir()
    with TestClient(create_app(data_dir=ro_case)) as test_client:
        assert test_client.put("/api/config", json={"theme": "dark"}).status_code == 200
        original_bytes = (ro_case / "settings.json").read_bytes()
        os.chmod(ro_case, 0o555)
        try:
            assert test_client.get("/api/config").status_code == 200
            failed = test_client.put("/api/config", json={"theme": "light"})
            assert failed.status_code == 503
            body = failed.json()
            assert str(ro_case / "settings.json") in body["detail"]
            assert body["config_path"] == str(ro_case / "settings.json")
            assert (ro_case / "settings.json").read_bytes() == original_bytes
        finally:
            os.chmod(ro_case, 0o755)
        retried = test_client.put("/api/config", json={"theme": "light"})
        assert retried.status_code == 200 and retried.json()["theme"] == "light"

    # 3. Unmovable directory at settings.json (read-only parent) -> cold start survives, /api/config returns actionable 503
    ro_dir_case = tmp_path / "ro_dir_case"
    ro_dir_case.mkdir()
    stuck_dir = ro_dir_case / "settings.json"
    stuck_dir.mkdir()
    (stuck_dir / "keep.txt").write_text("keep", encoding="utf-8")
    os.chmod(ro_dir_case, 0o555)
    try:
        with TestClient(create_app(data_dir=ro_dir_case)) as test_client:
            assert test_client.get("/api/health").status_code == 200
            res_get = test_client.get("/api/config")
            assert res_get.status_code == 503
            assert str(stuck_dir) in res_get.json()["detail"]
            res_put = test_client.put("/api/config", json={"theme": "dark"})
            assert res_put.status_code == 503
            assert str(stuck_dir) in res_put.json()["detail"]
        assert stuck_dir.is_dir() and (stuck_dir / "keep.txt").read_text(encoding="utf-8") == "keep"
    finally:
        os.chmod(ro_dir_case, 0o755)
