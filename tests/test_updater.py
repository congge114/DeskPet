import asyncio
import hashlib
import os
from pathlib import Path
import stat
import subprocess
from unittest.mock import AsyncMock, Mock
from zipfile import ZipFile, ZipInfo

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api import routes
from api.routes import AppServices, router
from core import updater
from core.config import ConfigManager, PetSettings
from core.updater import AppUpdater, UpdateStatus
from core.version import GITHUB_RELEASES_WEB, is_newer_version, normalize_version, parse_version


def test_semver():
    assert normalize_version("v1.2.3") == "1.2.3"
    assert parse_version("1.2.3") is not None
    assert parse_version("not-a-version") is None
    assert is_newer_version("1.10.0", "1.9.9")
    assert not is_newer_version("1.2.3", "1.2.3")


@pytest.mark.parametrize(("url", "allowed"), [
    ("https://github.com/owner/repo/releases/latest", True),
    ("https://api.github.com/repos/owner/repo/releases/latest", True),
    ("http://github.com/owner/repo", False),
    ("https://github.com.example.org/owner/repo", False),
    ("https://github.com@evil.example/file", False),
])
def test_url_allowlist(url, allowed):
    assert updater._is_allowed_update_url(url) is allowed


def test_expected_assets():
    mac = updater.expected_asset_name("Darwin", "arm64")
    windows = updater.expected_asset_name("Windows", "AMD64")
    assert mac.endswith(".zip") and "arm64" in mac.lower()
    assert windows.endswith(".zip") and windows != mac


def test_install_targets(tmp_path, monkeypatch):
    app = tmp_path / "DeskPet.app"
    mac = app / "Contents" / "MacOS" / "DeskPet"
    windows = tmp_path / "DeskPet.exe"
    mac.parent.mkdir(parents=True)
    mac.touch()
    windows.touch()
    monkeypatch.setattr(updater, "_is_writable", lambda _: True)
    assert not updater.detect_install_target(mac, False, "Darwin").supported
    assert updater.detect_install_target(mac, True, "Darwin").kind == "macos"
    assert updater.detect_install_target(windows, True, "Windows").kind == "windows"
    translocated = tmp_path / "AppTranslocation" / "UUID" / "d" / mac.relative_to(tmp_path)
    translocated.parent.mkdir(parents=True)
    translocated.touch()
    assert not updater.detect_install_target(translocated, True, "Darwin").supported
    monkeypatch.setattr(updater, "_is_writable", lambda _: False)
    assert not updater.detect_install_target(windows, True, "Windows").supported


def test_ignored_version():
    assert PetSettings().ignored_update_version is None
    assert PetSettings(ignored_update_version="2.0.0").ignored_update_version == "2.0.0"
    with pytest.raises(ValidationError):
        PetSettings(ignored_update_version="x" * 65)


REPO = "owner/DeskPet"
LATEST = f"https://github.com/{REPO}/releases/latest"
RELEASE_URL = f"https://github.com/{REPO}/releases/tag/v2.0.0"
ASSET = "DeskPet-test.zip"
ASSET_URL = f"https://github.com/{REPO}/releases/download/v2.0.0/{ASSET}"
SUMS_URL = f"https://github.com/{REPO}/releases/download/v2.0.0/SHA256SUMS.txt"
PAYLOAD = b"archive bytes"
DIGEST = hashlib.sha256(PAYLOAD).hexdigest()


@pytest.fixture
def mock_updater(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "expected_asset_name", lambda *args, **kwargs: ASSET)
    monkeypatch.setattr(updater, "detect_install_target", lambda *args, **kwargs: updater.InstallTarget(
        True, "windows", tmp_path / "DeskPet.exe", tmp_path / "DeskPet.exe", True, None,
    ))

    def make(handler):
        return AppUpdater(
            tmp_path, ConfigManager(tmp_path / "settings.json"), current_version="1.0.0", repo=REPO,
            client_factory=lambda **kwargs: httpx.AsyncClient(transport=httpx.MockTransport(handler), **kwargs),
        )

    return make


def release(**changes):
    data = {
        "tag_name": "v2.0.0", "name": "DeskPet 2.0.0", "html_url": RELEASE_URL,
        "body": "Release notes", "draft": False, "prerelease": False,
        "assets": [{
            "name": ASSET, "browser_download_url": ASSET_URL,
            "size": len(PAYLOAD), "digest": f"sha256:{DIGEST}",
        }],
    }
    return {**data, **changes}


def test_release_digest_cache_and_ignore(mock_updater, monkeypatch):
    handler = Mock(return_value=httpx.Response(200, json=release()))
    service = mock_updater(handler)
    now = 1000
    monkeypatch.setattr(updater, "time", Mock(wraps=updater.time, monotonic=lambda: now))

    async def exercise():
        status = await service.check_for_updates()
        assert status.update_available and status.asset_sha256 == DIGEST
        await service.check_for_updates()
        assert handler.call_count == 1
        ignored = await service.set_ignored_version("2.0.0")
        assert ignored.ignored
        assert not (await service.set_ignored_version(None)).ignored
        nonlocal now
        now += 301
        await service.check_for_updates()
        assert handler.call_count == 2

    asyncio.run(exercise())


def test_sha256sums_fallback(mock_updater):
    data = release()
    data["assets"][0].pop("digest")
    data["assets"].append({"name": "SHA256SUMS.txt", "browser_download_url": SUMS_URL})

    def handler(request):
        if str(request.url) == SUMS_URL:
            return httpx.Response(200, text=f"{DIGEST}  {ASSET}\n")
        return httpx.Response(200, json=data)

    status = asyncio.run(mock_updater(handler).check_for_updates(force=True))
    assert status.asset_sha256 == DIGEST


@pytest.mark.parametrize("code", [403, 429])
def test_web_fallback(mock_updater, monkeypatch, code):
    monkeypatch.setattr(updater, "GITHUB_RELEASES_WEB", f"https://github.com/{REPO}/releases")
    calls = []

    def handler(request):
        calls.append(request.url)
        if request.url.host == "api.github.com":
            return httpx.Response(code)
        if request.url.path.endswith("/latest"):
            return httpx.Response(302, headers={"location": RELEASE_URL})
        return httpx.Response(200, text="")

    status = asyncio.run(mock_updater(handler).check_for_updates(force=True))
    assert any(url.host == "github.com" and url.path.endswith("/latest") for url in calls)
    assert status.latest_version == "2.0.0"


@pytest.mark.parametrize("flag", ["draft", "prerelease"])
def test_unpublished_release(mock_updater, flag):
    service = mock_updater(lambda _: httpx.Response(200, json=release(**{flag: True})))
    assert not asyncio.run(service.check_for_updates(force=True)).update_available


def test_untrusted_redirect(mock_updater):
    handler = Mock(return_value=httpx.Response(302, headers={"location": "https://evil.example/file"}))
    status = asyncio.run(mock_updater(handler).check_for_updates(force=True))
    assert status.state == "error"
    assert handler.call_count == 1


def test_error_redaction(mock_updater, monkeypatch):
    proxy = "http://proxy-user:proxy-password@proxy.example:8080"
    key = "secret-api-key-for-updater-test"
    monkeypatch.setenv("HTTPS_PROXY", proxy)

    def handler(request):
        raise httpx.ConnectError(f"Request failed with {proxy} and {key}", request=request)

    service = mock_updater(handler)
    service._config.save(PetSettings(ai_api_key=key))
    status = asyncio.run(service.check_for_updates(force=True))
    assert status.state == "error"
    assert "proxy-password" not in status.error and key not in status.error


class DownloadStream(httpx.AsyncByteStream):
    async def __aiter__(self):
        yield PAYLOAD[:5]
        yield PAYLOAD[5:]


def test_download_and_checksum_mismatch(mock_updater, tmp_path):
    service = mock_updater(lambda _: httpx.Response(200, stream=DownloadStream()))
    status = UpdateStatus(asset_url=ASSET_URL, asset_sha256=DIGEST, asset_size=len(PAYLOAD))
    archive = tmp_path / ASSET
    asyncio.run(service._download(status, archive))
    assert archive.read_bytes() == PAYLOAD
    mismatch = status.model_copy(update={"asset_sha256": "0" * 64})
    with pytest.raises(ValueError):
        asyncio.run(service._download(mismatch, tmp_path / "mismatch.zip"))


@pytest.mark.parametrize("case", ["traversal", "symlink", "size"])
def test_unsafe_archives(tmp_path, monkeypatch, case):
    archive = tmp_path / "unsafe.zip"
    with ZipFile(archive, "w") as zf:
        if case == "traversal":
            zf.writestr("../escaped.txt", "unsafe")
        elif case == "symlink":
            link = ZipInfo("DeskPet.app/escape")
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(link, "../../escaped.txt")
        else:
            monkeypatch.setattr(updater, "MAX_EXTRACTED_BYTES", 4)
            zf.writestr("DeskPet.exe", "too large")
    with pytest.raises(ValueError):
        updater.validate_zip_archive(archive, allow_symlinks=True)


def test_windows_extract(tmp_path):
    archive = tmp_path / ASSET
    with ZipFile(archive, "w") as zf:
        zf.writestr("DeskPet/DeskPet.exe", PAYLOAD)
        zf.writestr("DeskPet/_internal/python312.dll", b"dll")
        zf.writestr("DeskPet/DeskPet.exe.config", b"<configuration/>")
    output = tmp_path / "output"
    extracted = updater.extract_verified_archive(archive, output, target_kind="windows")
    assert (extracted / "DeskPet.exe").read_bytes() == PAYLOAD
    assert (extracted / "DeskPet.exe.config").is_file()


def test_helper_scripts(tmp_path):
    staging = tmp_path / "staging dir"
    mac = updater.build_macos_updater_script(tmp_path / "DeskPet.app", staging / "DeskPet.app", staging, 123)
    subprocess.run(["sh", "-n"], input=mac, text=True, check=True, capture_output=True)
    windows = updater.build_windows_updater_script(tmp_path / "DeskPet.exe", staging / "DeskPet.exe", staging, 123)
    assert "DeskPet.exe" in windows and "123" in windows
    assert "Start-Process" in windows and "Move-Item" in windows


def test_windows_helper_script_with_localized_paths():
    target = r"C:\Users\测试 用户\Desktop\DeskPet"
    staging = r"C:\Users\测试 用户\AppData\Local\DeskPet\update-staging"
    source = staging + r"\extracted\DeskPet"
    script = updater.build_windows_updater_script(target, source, staging, 123)
    assert f"$target = '{target}'" in script
    assert f"$source = '{source}'" in script
    assert f"$staging = '{staging}'" in script
    assert "Wait-Process -Id $oldPid -Timeout 30" in script
    assert "for ($attempt = 1; $attempt -le 5; $attempt++)" in script
    assert "Start-Sleep -Milliseconds 600" in script
    assert script.index("Set-Location -LiteralPath $staging") < script.index(
        "Move-Item -LiteralPath $target -Destination $backup"
    )
    assert "robocopy.exe $from $to /E /XJ /R:3 /W:1 | Out-Host" in script
    assert "$LASTEXITCODE -ge 8" in script
    assert "$backup = Join-Path $target $backupName" in script
    assert "Move-Item -LiteralPath $backup -Destination $target" in script
    assert "Move-Item -LiteralPath $_.FullName -Destination $target" in script
    assert "Start-Process -FilePath (Join-Path $target 'DeskPet.exe') -WorkingDirectory $target" in script
    cleanup = script.split("finally {", 1)[1]
    assert cleanup.index("Set-Location") < cleanup.index("Remove-Item -LiteralPath $staging")
    assert "Remove-Item -LiteralPath $PSCommandPath" in cleanup


def test_windows_launch_update_helper(tmp_path, monkeypatch):
    group_flag = 0x200
    no_window_flag = 0x08000000
    detached_flag = 0x8
    monkeypatch.setattr(subprocess, "CREATE_NEW_PROCESS_GROUP", group_flag, raising=False)
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", no_window_flag, raising=False)
    monkeypatch.setattr(subprocess, "DETACHED_PROCESS", detached_flag, raising=False)
    popen = Mock()
    monkeypatch.setattr(subprocess, "Popen", popen)
    staging = tmp_path / "测试 用户" / "staging"
    staging.mkdir(parents=True)
    target_path = tmp_path / "测试 用户" / "DeskPet"
    target = updater.InstallTarget(True, "windows", target_path, target_path / "DeskPet.exe", True, None)
    updater.launch_update_helper(target, staging / "extracted", staging / ".." / "staging")

    command, = popen.call_args.args
    assert command[0] == "powershell.exe"
    script_path = Path(command[-1])
    assert script_path == staging.parent.resolve() / "apply-staging.ps1"
    assert script_path.read_bytes().startswith(b"\xef\xbb\xbf")
    assert str(target_path.resolve()) in script_path.read_text(encoding="utf-8-sig")
    flags = popen.call_args.kwargs["creationflags"]
    assert flags == group_flag | no_window_flag
    assert not flags & detached_flag


def test_sync_restart_callback_leaves_event_loop_running(mock_updater, monkeypatch):
    service = mock_updater(lambda _: pytest.fail("Unexpected network request"))
    target = updater.detect_install_target()
    monkeypatch.setattr(service, "_download", AsyncMock())
    monkeypatch.setattr(updater, "extract_verified_archive", Mock(return_value=target.target_path))
    helper = Mock()
    helper.poll.return_value = None
    monkeypatch.setattr(updater, "launch_update_helper", Mock(return_value=helper))
    callback_completed = []

    async def install():
        loop = asyncio.get_running_loop()

        async def heartbeat():
            return True

        def restart():
            callback_completed.append(asyncio.run_coroutine_threadsafe(heartbeat(), loop).result(timeout=2))

        await service._install(UpdateStatus(), target, restart)

    asyncio.run(install())
    assert callback_completed == [True]
    assert service.get_status().state == "installing"


def test_open_update_release(tmp_path, monkeypatch):
    app = FastAPI()
    app.state.services = AppServices(tmp_path)
    app.include_router(router)
    status = UpdateStatus(release_url=RELEASE_URL)
    monkeypatch.setattr(app.state.services.updater, "get_status", lambda: status)
    open_browser = Mock(return_value=True)
    monkeypatch.setattr(routes.webbrowser, "open", open_browser)

    with TestClient(app) as client:
        url = "/api/update/open-release"
        assert client.post(url, headers={"Origin": "https://evil.example"}).status_code == 403
        assert client.post(url, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        assert client.post(url, headers={"Origin": "http://testserver"}).json() == {"opened": True}
        open_browser.assert_called_once_with(RELEASE_URL)
        status.release_url = "https://github.com.evil.example/DeskPet"
        assert client.post(url).status_code == 400
        open_browser.assert_called_once_with(RELEASE_URL)
        status.release_url = None
        assert client.post(url).json() == {"opened": True}
        assert open_browser.call_count == 2
        open_browser.assert_called_with(GITHUB_RELEASES_WEB)


def test_update_routes(tmp_path, monkeypatch):
    app = FastAPI()
    services = AppServices(tmp_path)
    app.state.services = services
    app.include_router(router)
    status = UpdateStatus()
    monkeypatch.setattr(services.updater, "get_status", lambda: status)
    check = AsyncMock(return_value=status)
    ignore = AsyncMock(return_value=status)
    install = AsyncMock(return_value=status)
    monkeypatch.setattr(services.updater, "check_for_updates", check)
    monkeypatch.setattr(services.updater, "set_ignored_version", ignore)
    monkeypatch.setattr(services.updater, "start_install", install)
    quit_app = Mock()
    app.state.desktop_shell = Mock(quit_app=quit_app)
    with TestClient(app) as client:
        response = client.get("/api/update/status")
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert client.post("/api/update/check").status_code == 200
        check.assert_awaited_with(force=False)
        assert client.post("/api/update/check", json={"force": True}).status_code == 200
        check.assert_awaited_with(force=True)
        assert client.post("/api/update/install").status_code == 200
        restart, = install.await_args.args
        restart()
        quit_app.assert_called_once_with()
        app.state.desktop_shell = None
        kill = Mock()
        monkeypatch.setattr(os, "kill", kill)
        assert client.post("/api/update/install").status_code == 200
        install.await_args.args[0]()
        kill.assert_called_once_with(os.getpid(), updater.signal.SIGTERM if hasattr(updater, "signal") else 15)
        install.side_effect = ValueError("cannot install")
        assert client.post("/api/update/install").status_code == 400
        assert client.post("/api/update/ignore", json={"version": "2.0.0"}).status_code == 200
        ignore.assert_awaited_with("2.0.0")
        assert client.post("/api/update/ignore", json={}).status_code == 200
        ignore.assert_awaited_with(None)
        assert client.post("/api/update/ignore", json={"version": "x" * 65}).status_code == 422
        for endpoint in ("check", "install", "ignore"):
            response = client.post(f"/api/update/{endpoint}", json={}, headers={"Origin": "https://evil.example"})
            assert response.status_code == 403


def test_unified_bubble_and_settings_update_markup():
    root = Path(__file__).resolve().parent.parent
    companion_html = (root / "static" / "companion.html").read_text(encoding="utf-8")
    companion_css = (root / "static" / "companion.css").read_text(encoding="utf-8")
    settings_html = (root / "static" / "index.html").read_text(encoding="utf-8")

    assert "bubble-surface" in companion_html
    assert "bubble-frame" in companion_html
    assert "update-banner" in companion_html
    assert "footer-row-primary" in companion_html
    assert "footer-row-actions" in companion_html
    assert "speech-tail" not in companion_html
    assert "speech-tail" not in companion_css
    assert "#ff0000" not in companion_css.casefold()
    assert "update-card" in settings_html
    assert "update-bar" in settings_html
