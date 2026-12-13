from __future__ import annotations

import asyncio
from datetime import date
import io
import json
import os
from pathlib import Path
import subprocess
import time
from unittest.mock import AsyncMock, Mock
import zipfile

import pytest
from fastapi.testclient import TestClient

import app as app_module
from app import create_app
from core import config as config_module
from core import fs_atomic
from core import updater
from core.ai_chat import AIChatService
from core.character_packs import CharacterPackManager
from core.config import ConfigIOError, ConfigManager, PetSettings
from core.events import EventBus
from core.reminders import ReminderManager
from core.updater import AppUpdater, InstallTarget, UpdateStatus

MINI_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc`\x00\x00"
    b"\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _win_oserror(winerror: int, msg: str = "sharing violation") -> OSError:
    err = OSError(13, msg)
    err.winerror = winerror  # type: ignore[attr-defined]
    return err


# --- 1. Shared atomic write + Windows transient retry ---


@pytest.mark.parametrize("code", [5, 32, 33])
def test_atomic_write_retries_only_on_windows_transient_errors(
    code,
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "data.json"
    real_replace = os.replace
    sleeps: list[float] = []
    attempts = 0

    def flaky_replace(src, dst):
        nonlocal attempts
        attempts += 1
        if attempts <= 2:
            raise _win_oserror(code)
        return real_replace(src, dst)

    monkeypatch.setattr(fs_atomic.sys, "platform", "win32")
    monkeypatch.setattr(fs_atomic.os, "replace", flaky_replace)
    monkeypatch.setattr(fs_atomic.time, "sleep", sleeps.append)

    fs_atomic.atomic_write_text(target, '{"ok": true}\n')
    assert target.read_text(encoding="utf-8") == '{"ok": true}\n'
    assert attempts == 3
    assert sleeps == [0.03, 0.08]
    assert list(tmp_path.iterdir()) == [target]


def test_atomic_write_no_retry_on_non_windows_or_non_transient_and_cleanup_does_not_mask(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Non-Windows never retries even if winerror is set.
    sleeps: list[float] = []
    calls = 0

    def fail_replace(src, dst):
        nonlocal calls
        calls += 1
        raise _win_oserror(32, "replace failed")

    monkeypatch.setattr(fs_atomic.sys, "platform", "darwin")
    monkeypatch.setattr(fs_atomic.os, "replace", fail_replace)
    monkeypatch.setattr(fs_atomic.time, "sleep", sleeps.append)

    with pytest.raises(OSError, match="replace failed"):
        fs_atomic.atomic_write_text(tmp_path / "a.json", "hello")
    assert calls == 1
    assert sleeps == []
    assert list(tmp_path.iterdir()) == []

    # Windows with non-transient winerror (e.g., 2) also does not retry.
    monkeypatch.setattr(fs_atomic.sys, "platform", "win32")
    calls = 0

    def fail_non_transient(src, dst):
        nonlocal calls
        calls += 1
        raise _win_oserror(2, "not found")

    monkeypatch.setattr(fs_atomic.os, "replace", fail_non_transient)
    with pytest.raises(OSError, match="not found"):
        fs_atomic.atomic_write_text(tmp_path / "b.json", "hello")
    assert calls == 1
    assert sleeps == []

    # Cleanup unlink failure must never mask the original write/replace error.
    orig_unlink = Path.unlink

    def broken_unlink(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError("cleanup blocked")

    monkeypatch.setattr(Path, "unlink", broken_unlink)
    try:
        with pytest.raises(OSError, match="not found"):
            fs_atomic.atomic_write_text(tmp_path / "c.json", "hello")
    finally:
        monkeypatch.setattr(Path, "unlink", orig_unlink)


# --- 2. Config corrupt-recovery cross-process lock ---


def test_config_valid_reads_skip_lock_and_corrupt_rechecks_under_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings_path = tmp_path / "settings.json"
    cfg = ConfigManager(settings_path)
    cfg.save(PetSettings(theme="dark"))

    # Normal valid load() and preview_update() must NOT acquire cross-process lock.
    real_lock = config_module.process_file_lock

    def forbid_lock(*args, **kwargs):
        raise AssertionError("Valid reads should not acquire cross-process file lock")

    monkeypatch.setattr(config_module, "process_file_lock", forbid_lock)
    assert cfg.load().theme == "dark"
    assert cfg.preview_update({"pet_size": "lg"}).pet_size == "lg"

    # Corrupt file that gets repaired by another writer before we enter the lock:
    # must re-read under lock, return repaired settings, and NOT create a .corrupt backup.
    settings_path.write_text("{corrupt", encoding="utf-8")
    lock_entries = 0

    from contextlib import contextmanager

    @contextmanager
    def repairing_lock(lock_path: Path, timeout_sec: float = 15.0):
        nonlocal lock_entries
        lock_entries += 1
        with real_lock(lock_path, timeout_sec=timeout_sec):
            settings_path.write_text(PetSettings(theme="system").model_dump_json(), encoding="utf-8")
            yield

    monkeypatch.setattr(config_module, "process_file_lock", repairing_lock)
    loaded = cfg.load()
    assert loaded.theme == "system"
    assert lock_entries == 1
    assert list(tmp_path.glob("settings.json.corrupt.*")) == []

    # Corrupt file that remains corrupt under lock IS backed up once;
    # update() on corrupt file acquires the process lock only once (locked=True).
    settings_path.write_text("{still-corrupt", encoding="utf-8")
    lock_entries = 0

    @contextmanager
    def counting_lock(lock_path: Path, timeout_sec: float = 15.0):
        nonlocal lock_entries
        lock_entries += 1
        with real_lock(lock_path, timeout_sec=timeout_sec):
            yield

    monkeypatch.setattr(config_module, "process_file_lock", counting_lock)
    updated = cfg.update({"theme": "dark"})
    assert updated.theme == "dark"
    assert lock_entries == 1
    backups = list(tmp_path.glob("settings.json.corrupt.*"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == "{still-corrupt"


# --- 3. Transactional custom character pack import ---


def test_character_pack_transactional_rollback_on_staging_and_swap_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    mgr = CharacterPackManager(tmp_path)
    original = mgr.create_from_uploads(
        pack_id="mochi",
        name="旧麻薯",
        accent="#5B8DEF",
        sprites={"idle": MINI_PNG},
    )
    assert original["name"] == "旧麻薯"
    pack_dir = mgr.root / "mochi"
    orig_manifest_bytes = (pack_dir / "manifest.json").read_bytes()
    orig_idle_bytes = (pack_dir / "idle.png").read_bytes()

    # 1. Failure while writing manifest into staging leaves existing pack untouched and cleans staging.
    real_write_manifest = CharacterPackManager._write_manifest

    def boom_manifest(self, target_dir: Path, manifest: dict):
        raise OSError("simulated disk full")

    monkeypatch.setattr(CharacterPackManager, "_write_manifest", boom_manifest)
    with pytest.raises(OSError, match="simulated disk full"):
        mgr.create_from_uploads(pack_id="mochi", name="新麻薯", sprites={"idle": MINI_PNG})

    monkeypatch.setattr(CharacterPackManager, "_write_manifest", real_write_manifest)
    assert (pack_dir / "manifest.json").read_bytes() == orig_manifest_bytes
    assert (pack_dir / "idle.png").read_bytes() == orig_idle_bytes
    assert not list(mgr.root.glob(".mochi.staging-*"))
    assert not list(mgr.root.glob(".mochi.backup-*"))

    # 2. Failure during swap (after pack_dir -> backup_dir, before staging -> pack_dir) rolls back backup -> pack_dir.
    from core import character_packs as cp_module

    real_replace = cp_module.atomic_replace
    replace_calls = 0

    def fail_second_replace(src, dst, **kwargs):
        nonlocal replace_calls
        replace_calls += 1
        if replace_calls == 2:
            raise OSError("simulated swap failure")
        return real_replace(src, dst, **kwargs)

    monkeypatch.setattr(cp_module, "atomic_replace", fail_second_replace)
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w") as zf:
        zf.writestr("mochi/manifest.json", json.dumps({"id": "mochi", "name": "ZIP新麻薯"}))
        zf.writestr("mochi/idle.png", MINI_PNG)

    with pytest.raises(OSError, match="simulated swap failure"):
        mgr.import_zip("mochi.zip", zip_buf.getvalue())

    assert replace_calls == 3  # pack->backup, staging->pack (failed), backup->pack (rollback)
    assert (pack_dir / "manifest.json").read_bytes() == orig_manifest_bytes
    assert (pack_dir / "idle.png").read_bytes() == orig_idle_bytes
    assert mgr.get_pack("mochi")["name"] == "旧麻薯"
    assert not list(mgr.root.glob(".mochi.staging-*"))
    assert not list(mgr.root.glob(".mochi.backup-*"))


    # 3. HTTP route returns 503 with config_path on OSError and keeps existing pack intact.
    monkeypatch.setattr(cp_module, "atomic_replace", real_replace)
    with TestClient(create_app(data_dir=tmp_path)) as client:
        monkeypatch.setattr(CharacterPackManager, "_write_manifest", boom_manifest)
        resp = client.post(
            "/api/characters/create",
            data={"pack_id": "mochi", "name": "HTTP失败"},
            files={"idle": ("idle.png", MINI_PNG, "image/png")},
        )
        assert resp.status_code == 503
        assert resp.json()["config_path"] == str(mgr.root)
        monkeypatch.setattr(CharacterPackManager, "_write_manifest", real_write_manifest)
        assert mgr.get_pack("mochi")["name"] == "旧麻薯"


# --- 4. Wellness stats read-failure protection & polling IO reduction ---


def test_wellness_oserror_preserves_counts_and_corrupt_json_backs_up_on_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    today = date.today().isoformat()
    wellness_path = tmp_path / "wellness.json"
    initial_payload = json.dumps({
        "date": today,
        "water_cups_today": 5,
        "eye_breaks_today": 2,
        "stretch_breaks_today": 1,
        "last_water_at": None,
    })
    wellness_path.write_text(initial_payload, encoding="utf-8")

    with TestClient(create_app(data_dir=tmp_path)) as client:
        assert client.get("/api/reminders/status").json()["water_cups_today"] == 5

        # Simulate non-ENOENT OSError when reading wellness.json
        real_read_text = Path.read_text

        def flaky_read_text(self: Path, *args, **kwargs) -> str:
            if self == wellness_path:
                raise PermissionError(13, "Permission denied", str(self))
            return real_read_text(self, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", flaky_read_text)

        # Read-only status() stays resilient without overwriting disk.
        st = client.get("/api/reminders/status")
        assert st.status_code == 200
        assert st.json()["water_cups_today"] == 5

        # Write path ack() MUST fail with 503 ConfigIOError and preserve existing counts on disk!
        ack_resp = client.post("/api/reminders/ack", json={"kind": "water"})
        assert ack_resp.status_code == 503
        assert ack_resp.json()["config_path"] == str(wellness_path)

        monkeypatch.setattr(Path, "read_text", real_read_text)
        assert json.loads(wellness_path.read_text(encoding="utf-8"))["water_cups_today"] == 5

        # Corrupt JSON: status() keeps known counts without mutating disk; ack() backs up & recovers.
        wellness_path.write_text("{broken-wellness", encoding="utf-8")
        st_corrupt = client.get("/api/reminders/status")
        assert st_corrupt.status_code == 200
        assert st_corrupt.json()["water_cups_today"] == 5
        assert list(tmp_path.glob("wellness.json.corrupt.*")) == []
        assert wellness_path.read_text(encoding="utf-8") == "{broken-wellness"

        ack_recovered = client.post("/api/reminders/ack", json={"kind": "water"})
        assert ack_recovered.status_code == 200
        assert ack_recovered.json()["water_cups_today"] == 6
        backups = list(tmp_path.glob("wellness.json.corrupt.*"))
        assert len(backups) == 1
        assert backups[0].read_text(encoding="utf-8") == "{broken-wellness"


def test_reminders_check_due_caches_config_and_skips_wellness_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = ConfigManager(tmp_path / "settings.json")
    cfg.save(PetSettings(water_reminder_enabled=True, water_reminder_interval_min=45))
    mgr = ReminderManager(tmp_path, cfg, EventBus())

    config_loads = 0
    stats_loads = 0
    real_cfg_load = cfg.load
    real_stats_load = mgr._load_stats

    def spy_cfg_load():
        nonlocal config_loads
        config_loads += 1
        return real_cfg_load()

    def spy_stats_load(*args, **kwargs):
        nonlocal stats_loads
        stats_loads += 1
        return real_stats_load(*args, **kwargs)

    monkeypatch.setattr(cfg, "load", spy_cfg_load)
    monkeypatch.setattr(mgr, "_load_stats", spy_stats_load)

    now = time.monotonic()
    for _ in range(5):
        assert asyncio.run(mgr.check_due(now=now)) is None
    assert config_loads == 0
    assert stats_loads == 0

    # External edit to settings.json is detected cleanly on the next check_due().
    cfg.save(PetSettings(water_reminder_enabled=True, reminder_mute_during_focus=True))
    assert asyncio.run(mgr.check_due(now=now)) is None
    assert config_loads == 1
    assert stats_loads == 0

    # Subsequent tick hits cache again.
    assert asyncio.run(mgr.check_due(now=now)) is None
    assert config_loads == 1


# --- 5. AI chat history multi-instance lock & clear race ---


def test_ai_chat_clear_during_inflight_remote_call_does_not_resurrect_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = ConfigManager(tmp_path / "settings.json")
    cfg.save(PetSettings(ai_provider="openai_compat", ai_api_key="sk-test"))
    chat = AIChatService(tmp_path, cfg, EventBus())

    # Seed history for both codex and gemini.
    cfg.save(PetSettings(ai_provider="offline"))
    asyncio.run(chat.send_message("codex", "旧消息"))
    asyncio.run(chat.send_message("gemini", "另一角色的旧消息"))
    cfg.save(PetSettings(ai_provider="openai_compat", ai_api_key="sk-test"))

    async def exercise() -> None:
        started = asyncio.Event()
        release = asyncio.Event()

        async def slow_remote(settings, system_prompt, messages):
            started.set()
            await release.wait()
            return "[mood:happy] 迟到的回复"

        monkeypatch.setattr(chat, "_call_remote", slow_remote)

        send_task = asyncio.create_task(chat.send_message("codex", "清空前发出的消息"))
        await started.wait()
        await chat.clear_history("codex")
        release.set()

        result = await send_task
        assert result["reply"] == "迟到的回复"
        assert result["history"] == []
        assert chat.get_history("codex") == []
        # Unrelated character history remains intact on disk.
        assert len(chat.get_history("gemini")) == 2
        disk = json.loads((tmp_path / "chat_history.json").read_text(encoding="utf-8"))
        assert "codex" not in disk
        assert len(disk["gemini"]) == 2

    asyncio.run(exercise())


def test_ai_chat_multi_instance_preserves_concurrent_history(tmp_path: Path) -> None:
    cfg_a = ConfigManager(tmp_path / "settings.json")
    cfg_b = ConfigManager(tmp_path / "settings.json")
    chat_a = AIChatService(tmp_path, cfg_a, EventBus())
    chat_b = AIChatService(tmp_path, cfg_b, EventBus())

    asyncio.run(chat_a.send_message("codex", "来自实例 A"))
    asyncio.run(chat_b.send_message("gemini", "来自实例 B"))
    asyncio.run(chat_b.send_message("codex", "实例 B 补充"))

    assert len(chat_a.get_history("codex")) == 4
    assert len(chat_a.get_history("gemini")) == 2
    assert len(chat_b.get_history("codex")) == 4


# --- 6. Updater helper shutdown & macOS trap cleanup ---


def test_updater_install_waits_for_helper_and_skips_rmtree_if_still_alive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = ConfigManager(tmp_path / "settings.json")
    target = InstallTarget(True, "macos", tmp_path / "DeskPet.app", tmp_path / "DeskPet.app/Contents/MacOS/DeskPet", True, None)

    def make_service() -> AppUpdater:
        svc = AppUpdater(tmp_path, cfg, current_version="1.0.0")
        monkeypatch.setattr(svc, "_download", AsyncMock())
        return svc

    # Case 1: Helper exits during wait(5) after terminate() -> staging IS cleaned up after wait.
    svc1 = make_service()
    events: list[str] = []
    created_stagings: list[Path] = []
    real_rmtree = updater.shutil.rmtree

    def spy_rmtree(path, ignore_errors=False):
        events.append("rmtree")
        return real_rmtree(path, ignore_errors=ignore_errors)

    monkeypatch.setattr(updater.shutil, "rmtree", spy_rmtree)

    helper1 = Mock()
    exited = {"done": False}
    helper1.poll.side_effect = lambda: 0 if exited["done"] else None

    def h1_terminate():
        events.append("terminate")

    def h1_wait(timeout=None):
        events.append(f"wait:{timeout}")
        exited["done"] = True
        return 0

    helper1.terminate.side_effect = h1_terminate
    helper1.wait.side_effect = h1_wait

    def fake_launch_1(_target, _extracted, staging):
        created_stagings.append(Path(staging))
        return helper1

    monkeypatch.setattr(updater, "extract_verified_archive", Mock(return_value=tmp_path / "extracted"))
    monkeypatch.setattr(updater, "launch_update_helper", fake_launch_1)

    def failing_cb():
        raise RuntimeError("quit failed")

    asyncio.run(svc1._install(UpdateStatus(), target, failing_cb))
    assert svc1.get_status().state == "error"
    assert events == ["terminate", "wait:5.0", "rmtree"]
    helper1.kill.assert_not_called()
    assert not created_stagings[-1].exists()

    # Case 2: Helper ignores terminate, dies on kill() + wait(5) -> staging IS cleaned up.
    svc2 = make_service()
    events.clear()
    killed = {"done": False}
    helper2 = Mock()
    helper2.poll.side_effect = lambda: -9 if killed["done"] else None
    helper2.terminate.side_effect = lambda: events.append("terminate")

    def h2_kill():
        events.append("kill")
        killed["done"] = True

    def h2_wait(timeout=None):
        events.append(f"wait:{timeout}")
        if not killed["done"]:
            raise subprocess.TimeoutExpired(cmd="helper", timeout=timeout)
        return -9

    helper2.kill.side_effect = h2_kill
    helper2.wait.side_effect = h2_wait
    monkeypatch.setattr(updater, "launch_update_helper", lambda _t, _e, s: (created_stagings.append(Path(s)), helper2)[1])

    asyncio.run(svc2._install(UpdateStatus(), target, failing_cb))
    assert events == ["terminate", "wait:5.0", "kill", "wait:5.0", "rmtree"]
    assert not created_stagings[-1].exists()

    # Case 3: Helper stays alive even after kill() + wait(5) -> skip rmtree to avoid deleting under live process.
    svc3 = make_service()
    events.clear()
    helper3 = Mock()
    helper3.poll.return_value = None
    helper3.terminate.side_effect = lambda: events.append("terminate")
    helper3.kill.side_effect = lambda: events.append("kill")
    helper3.wait.side_effect = subprocess.TimeoutExpired(cmd="helper", timeout=5.0)
    monkeypatch.setattr(updater, "launch_update_helper", lambda _t, _e, s: (created_stagings.append(Path(s)), helper3)[1])

    asyncio.run(svc3._install(UpdateStatus(), target, failing_cb))
    assert events == ["terminate", "kill"]
    assert created_stagings[-1].exists()
    real_rmtree(created_stagings[-1], ignore_errors=True)


def test_macos_updater_script_exit_trap_cleans_staging_without_touching_backup(tmp_path: Path) -> None:
    target_app = tmp_path / "Apps" / "DeskPet.app"
    target_app.mkdir(parents=True)
    (target_app / "marker.txt").write_text("existing-app", encoding="utf-8")
    staging = tmp_path / "update-staging"
    staging.mkdir()
    (staging / "update.zip").write_bytes(b"zip")
    missing_source = staging / "missing-extracted" / "DeskPet.app"

    script_text = updater.build_macos_updater_script(target_app, missing_source, staging, 999999)
    subprocess.run(["sh", "-n"], input=script_text, text=True, check=True, capture_output=True)

    trap_lines = [line for line in script_text.splitlines() if line.startswith("trap ")]
    assert len(trap_lines) == 2
    assert all('"$STAGING"' in line for line in trap_lines)
    assert all("BACKUP" not in line for line in trap_lines)

    # Execute on macOS/POSIX where ditto fails because missing_source doesn't exist:
    # EXIT trap must clean up staging and the script itself while leaving target_app intact.
    if os.name == "posix" and Path("/usr/bin/ditto").is_file():
        script_file = tmp_path / "apply-test.sh"
        script_file.write_text(script_text, encoding="utf-8")
        proc = subprocess.run(["/bin/sh", str(script_file)], capture_output=True, text=True)
        assert proc.returncode != 0
        assert not staging.exists()
        assert not script_file.exists()
        assert (target_app / "marker.txt").read_text(encoding="utf-8") == "existing-app"


# --- 7. /favicon.ico route ---


def test_favicon_route_returns_200_png_or_204_when_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Default static_dir contains favicon.png -> 200 image/png
    with TestClient(create_app(data_dir=tmp_path / "with_icon")) as client:
        resp = client.get("/favicon.ico")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("image/png")
        expected = (Path(__file__).resolve().parent.parent / "static" / "favicon.png").read_bytes()
        assert resp.content == expected

    # Empty static_dir without favicon.png -> 204 No Content
    empty_static = tmp_path / "empty_static"
    empty_static.mkdir()
    monkeypatch.setattr(app_module, "get_static_dir", lambda: empty_static)
    with TestClient(create_app(data_dir=tmp_path / "without_icon")) as client:
        resp = client.get("/favicon.ico")
        assert resp.status_code == 204
        assert resp.content == b""


def test_config_backup_failure_preserves_original(tmp_path, monkeypatch):
    cfg = ConfigManager(tmp_path / "settings.json")
    cfg.path.write_bytes(b"{")
    monkeypatch.setattr(cfg, "_backup_corrupt_file", lambda: None)
    with pytest.raises(ConfigIOError):
        cfg.update({"water_reminder_enabled": True})
    assert cfg.path.read_bytes() == b"{"


def test_config_process_recheck_and_timeout(tmp_path):
    import sys
    cfg = ConfigManager(tmp_path / "settings.json", lock_timeout_sec=.05)
    worker = """
import sys
from pathlib import Path
from core.config import ConfigManager, process_file_lock
cfg = ConfigManager(Path(sys.argv[1]))
with process_file_lock(cfg._lock_path):
    cfg.path.write_text('{', encoding='utf-8')
    print('ready', flush=True)
    input()
    cfg.path.write_text('{"water_reminder_interval_min": 37}', encoding='utf-8')
"""
    with subprocess.Popen([sys.executable, "-c", worker, str(cfg.path)], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as proc:
        assert proc.stdout.readline().strip() == "ready"
        with pytest.raises(ConfigIOError):
            cfg.load()
        assert cfg.path.read_text(encoding="utf-8") == "{"
        cfg.lock_timeout_sec = 5
        proc.stdin.write("\n")
        proc.stdin.flush()
        assert cfg.load().water_reminder_interval_min == 37
        assert proc.wait(timeout=5) == 0
    assert not list(tmp_path.glob("*.corrupt.*"))


@pytest.mark.parametrize("bad", [b"{", b"\xff"])
def test_wellness_recovery_concurrent(tmp_path, bad):
    cfg = ConfigManager(tmp_path / "settings.json")
    mgr = ReminderManager(tmp_path, cfg, EventBus())
    asyncio.run(mgr.ack())
    mgr._path.write_bytes(bad)
    assert mgr.status()["water_cups_today"] == 1

    async def burst():
        await asyncio.gather(*(ReminderManager(tmp_path, cfg, EventBus()).ack() for _ in range(12)))

    asyncio.run(burst())
    assert mgr.status()["water_cups_today"] == 13
    assert [p.read_bytes() for p in tmp_path.glob("wellness.json.corrupt.*")] == [bad]


def test_same_timestamp_external_edit_reschedules(tmp_path):
    cfg = ConfigManager(tmp_path / "settings.json")
    cfg.save(PetSettings(water_reminder_enabled=True, water_reminder_interval_min=45))
    st = cfg.path.stat()
    mgr = ReminderManager(tmp_path, cfg, EventBus())
    cfg.path.write_text(cfg.path.read_text(encoding="utf-8").replace('"water_reminder_interval_min": 45',
                                                     '"water_reminder_interval_min": 15'), encoding="utf-8")
    os.utime(cfg.path, ns=(st.st_atime_ns, st.st_mtime_ns))
    now = time.monotonic()
    asyncio.run(mgr.check_due(now))
    water = mgr.status(now)["schedules"]["water"]
    assert water["interval_min"] == 15
    assert water["remaining_sec"] == 900


def test_chat_cross_instance_clear_then_new_turn(tmp_path, monkeypatch):
    cfg = ConfigManager(tmp_path / "settings.json")
    cfg.save(PetSettings(ai_provider="openai_compat", ai_api_key="fake"))
    old = AIChatService(tmp_path, cfg, EventBus())
    other = AIChatService(tmp_path, cfg, EventBus())

    async def remote(*args):
        await other.clear_history("codex")
        cfg.save(PetSettings(ai_provider="offline"))
        await other.send_message("codex", "new")
        return "late"

    monkeypatch.setattr(old, "_call_remote", remote)
    result = asyncio.run(old.send_message("codex", "old"))
    assert result["history"] == other.get_history("codex")
    assert [m["content"] for m in result["history"][::2]] == ["new"]


@pytest.mark.parametrize("bad", [b"{", b"\xff", None])
def test_chat_read_failure_never_overwrites(tmp_path, monkeypatch, bad):
    chat = AIChatService(tmp_path, ConfigManager(tmp_path / "settings.json"), EventBus())
    asyncio.run(chat.send_message("gemini", "saved"))
    if bad is not None:
        chat._path.write_bytes(bad)
    else:
        read = Path.read_text
        def flaky(path, *args, **kwargs):
            if path == chat._path:
                raise PermissionError()
            return read(path, *args, **kwargs)
        monkeypatch.setattr(Path, "read_text", flaky)
    before = chat._path.read_bytes()
    with pytest.raises(ConfigIOError):
        asyncio.run(chat.send_message("codex", "new"))
    assert chat._path.read_bytes() == before


def test_chat_process_burst(tmp_path):
    import sys
    from concurrent.futures import ThreadPoolExecutor
    worker = """
import asyncio, sys
from pathlib import Path
from core.config import ConfigManager
from core.ai_chat import AIChatService
from core.events import EventBus
root = Path(sys.argv[1])
chat = AIChatService(root, ConfigManager(root / 'settings.json'), EventBus())
asyncio.run(chat.send_message('codex', sys.argv[2]))
"""
    def send(i):
        subprocess.run([sys.executable, "-c", worker, str(tmp_path), str(i)], check=True, timeout=25)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(send, range(8)))
    turns = json.loads((tmp_path / "chat_history.json").read_text(encoding="utf-8"))["codex"]
    assert sorted(m["content"] for m in turns[::2]) == list("01234567")


def _pack_zip(i):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifest.json", json.dumps({"id": "mochi", "name": str(i)}))
        z.writestr("idle.png", MINI_PNG)
    return buf.getvalue()


def test_import_delete_burst(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    def mutate(i):
        mgr = CharacterPackManager(tmp_path)
        if i % 4 == 0:
            mgr.delete_pack("mochi")
        else:
            assert mgr.import_zip("pet.zip", _pack_zip(i))["name"] == str(i)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(mutate, range(80)))
    root = tmp_path / "characters"
    assert not list(root.glob(".mochi.*-*"))
    if (root / "mochi").exists():
        assert (root / "mochi/idle.png").read_bytes() == MINI_PNG
        assert CharacterPackManager(tmp_path).get_pack("mochi")


def test_favicon_head_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "get_static_dir", lambda: tmp_path)
    with TestClient(create_app(tmp_path)) as client:
        icon = tmp_path / "favicon.png"
        for state in ("missing", "directory", "file"):
            if state == "directory":
                icon.mkdir()
            elif state == "file":
                icon.rmdir()
                icon.write_bytes(MINI_PNG)
            head = client.head("/favicon.ico")
            assert head.status_code == client.get("/favicon.ico").status_code == (200 if icon.is_file() else 204)
            assert not head.content


def test_pack_collision_does_not_remove_existing_backup(tmp_path, monkeypatch):
    from core import character_packs
    mgr = CharacterPackManager(tmp_path)
    mgr.import_zip("old.zip", _pack_zip(1))
    existing = mgr.root / ".mochi.backup-12345678"
    existing.mkdir()
    (existing / "old").write_text("keep", encoding="utf-8")
    monkeypatch.setattr(character_packs, "uuid4", lambda: Mock(hex="12345678"))
    with pytest.raises(OSError):
        mgr.import_zip("new.zip", _pack_zip(2))
    assert (existing / "old").read_text(encoding="utf-8") == "keep"
    assert mgr.get_pack("mochi")["name"] == "1"
    assert not list(mgr.root.glob(".mochi.staging-*"))


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX permissions")
def test_readonly_and_directory_errors(tmp_path):
    cfg = ConfigManager(tmp_path / "settings.json")
    cfg.path.mkdir()
    (cfg.path / "marker").touch()
    cfg.load()
    assert len(list(tmp_path.glob("settings.json.dir-backup.*/marker"))) == 1
    cfg.save(PetSettings(ai_provider="offline"))
    chat = AIChatService(tmp_path, cfg, EventBus())
    mgr = ReminderManager(tmp_path, cfg, EventBus())
    for path in [chat._path, mgr._path]:
        path.mkdir()
    with pytest.raises(ConfigIOError):
        asyncio.run(chat.send_message("codex", "msg"))
    with pytest.raises(ConfigIOError):
        asyncio.run(mgr.ack())
    assert mgr.status()["water_cups_today"] == 0
    chat._path.rmdir()
    mgr._path.rmdir()
    with TestClient(create_app(tmp_path)) as client:
        root = tmp_path / "characters"
        tmp_path.chmod(0o555)
        root.chmod(0o555)
        try:
            if os.access(root, os.W_OK):
                pytest.skip("permission override")
            assert client.post("/api/characters/import", files={"file": ("p.zip", _pack_zip(2))}).status_code == 503
            assert client.post("/api/reminders/ack", json={"kind": "water"}).status_code == 503
            with pytest.raises(ConfigIOError):
                cfg.update({"theme": "dark"})
            with pytest.raises(ConfigIOError):
                asyncio.run(chat.send_message("codex", "msg"))
        finally:
            tmp_path.chmod(0o755)
            root.chmod(0o755)


@pytest.mark.skipif(not Path("/usr/bin/ditto").is_file(), reason="macOS ditto")
@pytest.mark.parametrize("fault", ["move", "launch", "rollback", "collision", "success"])
def test_mac_update_rollback(tmp_path, fault):
    base = tmp_path / "A b '$ & 中文"
    target = base / "DeskPet.app"
    staging = base / "stage $ '"
    source = staging / "new.app"
    for folder, mark in [(target, "old"), (source, "new")]:
        folder.mkdir(parents=True)
        (folder / "marker").write_text(mark, encoding="utf-8")
    text = updater.build_macos_updater_script(target, source, staging, 999999)
    text = text.replace("/usr/bin/open", "false" if fault == "launch" else "true")
    if fault in {"move", "rollback"}:
        text = text.replace('mv -- "$WORK/DeskPet.app"', 'false "$WORK/DeskPet.app"')
    if fault == "rollback":
        text = text.replace('mv -- "$BACKUP"', 'false "$BACKUP"')
    if fault == "collision":
        text = text.replace("WORK=$(mktemp", 'mkdir "$BACKUP"\necho keep > "$BACKUP/marker"\nWORK=$(mktemp')
    script = base / "apply '.sh"
    script.write_text(text, encoding="utf-8")
    proc = subprocess.run(["/bin/sh", str(script)], timeout=10)
    assert (proc.returncode == 0) == (fault == "success")
    assert not staging.exists() and not script.exists() and not list(base.glob(".deskpet-update.*"))
    backups = list(base.glob(".deskpet-backup.*"))
    if fault == "rollback":
        assert (backups[0] / "marker").read_text(encoding="utf-8") == "old"
    else:
        assert (target / "marker").read_text(encoding="utf-8") == ("new" if fault == "success" else "old")
        assert [p.joinpath("marker").read_text(encoding="utf-8").strip() for p in backups] == (["keep"] if fault == "collision" else [])


def test_wellness_concurrent_io_errors(tmp_path, monkeypatch):
    cfg = ConfigManager(tmp_path / "settings.json")
    managers = [ReminderManager(tmp_path, cfg, EventBus()) for _ in range(6)]
    mgr = managers[0]
    asyncio.run(mgr.ack())
    read = Path.read_text
    attempts = 0

    def faulty(path, *args, **kwargs):
        nonlocal attempts
        if path == mgr._path:
            attempts += 1
            if attempts % 3 == 0:
                raise OSError(5, "I/O error")
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", faulty)

    async def run():
        return await asyncio.gather(*(m.ack() for _ in range(8) for m in managers), return_exceptions=True)

    results = asyncio.run(run())
    errors = sum(isinstance(r, ConfigIOError) for r in results)
    assert 0 < errors < len(results)
    assert json.loads(read(mgr._path))["water_cups_today"] == 1 + len(results) - errors


@pytest.mark.skipif(os.name != "posix", reason="POSIX SIGTERM")
def test_stop_real_unresponsive_helper(tmp_path):
    import sys
    service = AppUpdater(tmp_path, ConfigManager(tmp_path / "settings.json"), current_version="1.0.0")
    program = "import signal,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); print('ready',flush=True); time.sleep(20)"
    with subprocess.Popen([sys.executable, "-c", program], cwd=tmp_path, stdout=subprocess.PIPE) as proc:
        try:
            assert proc.stdout.readline() == b"ready\n"
            assert asyncio.run(service._stop_helper(proc, timeout=.5))
            assert proc.returncode == -9
        finally:
            if proc.poll() is None:
                proc.kill()


def test_pack_limit_and_disk_full(tmp_path, monkeypatch):
    from core.character_packs import MAX_ZIP_BYTES
    mgr = CharacterPackManager(tmp_path)
    mgr.import_zip("old.zip", _pack_zip(1))
    with pytest.raises(ValueError):
        mgr.import_zip("oversized.zip", bytes(MAX_ZIP_BYTES + 1))
    root = mgr.root / "mochi"
    original = {f.name: f.read_bytes() for f in root.iterdir()}
    with TestClient(create_app(tmp_path)) as client:
        with monkeypatch.context() as patch:
            patch.setattr(os, "fsync", Mock(side_effect=OSError(28, "disk full")))
            response = client.post("/api/characters/import", files={"file": ("new.zip", _pack_zip(2))})
        assert response.status_code == 503
    assert {f.name: f.read_bytes() for f in root.iterdir()} == original
    assert not list(mgr.root.glob(".mochi.*-*"))
