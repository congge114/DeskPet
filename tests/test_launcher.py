from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock

import pytest

import main as launcher
from scripts import build_app


def test_parse_args_defaults_and_flags() -> None:
    args = launcher._parse_args([])
    assert args.mode == "desktop"
    assert args.port == 18930
    assert args.settings is False

    args2 = launcher._parse_args(["--browser", "--settings", "--port", "19001"])
    assert args2.mode == "browser"
    assert args2.settings is True
    assert args2.port == 19001

    with pytest.raises(SystemExit):
        launcher._parse_args(["--port", "70000"])


def test_check_runtime_parsing_and_execution(monkeypatch, capsys) -> None:
    assert launcher._parse_args([]).check_runtime is False
    assert launcher._parse_args(["--check-runtime"]).check_runtime is True
    for mode in ("--desktop", "--browser", "--no-browser"):
        with pytest.raises(SystemExit) as exc:
            launcher._parse_args(["--check-runtime", mode])
        assert exc.value.code == 2

    webview = ModuleType("webview")
    webview.guilib = ModuleType("webview.guilib")
    webview.guilib.initialize = MagicMock()
    monkeypatch.setitem(sys.modules, "webview", webview)
    monkeypatch.setitem(sys.modules, "webview.guilib", webview.guilib)
    monkeypatch.setattr(launcher, "is_windows", lambda: True)
    bind_listener = MagicMock()
    monkeypatch.setattr(launcher, "_bind_listener", bind_listener)

    with pytest.raises(SystemExit) as exc:
        launcher.main(["--check-runtime"])

    assert exc.value.code == 0
    assert capsys.readouterr().out == "OK runtime\n"
    webview.guilib.initialize.assert_called_once_with("edgechromium")
    bind_listener.assert_not_called()


def test_format_windows_runtime_error() -> None:
    error = RuntimeError("Failed to resolve Python.Runtime.Loader.Initialize")
    message = launcher._format_windows_runtime_error(error)
    for guidance in (
        "DeskPet-Windows-x64.zip", "属性", "解除锁定",
        "Get-ChildItem <解压目录> -Recurse | Unblock-File",
        ".NET Framework 4.7.2+", "WebView2 Runtime", "网络共享盘", str(error),
    ):
        assert guidance in message


def test_build_check_validates_windows_config(monkeypatch, tmp_path, capsys) -> None:
    assert build_app.main(["--check"]) == 0
    assert "PASS assets/DeskPet.exe.config" in capsys.readouterr().out

    config = tmp_path / "DeskPet.exe.config"
    monkeypatch.setattr(build_app, "WINDOWS_CONFIG", config)
    assert build_app.main(["--check"]) == 1
    config.write_text(
        '<configuration><runtime><loadFromRemoteSources enabled="false"/></runtime></configuration>',
        encoding="utf-8",
    )
    assert build_app.main(["--check"]) == 1
    assert capsys.readouterr().out.count(f"FAIL {config.as_posix()}") == 2


def test_build_checksums_generate_verify_and_detect_stale(tmp_path, monkeypatch, capsys) -> None:
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    mac_zip = dist_dir / "DeskPet-macOS-arm64.zip"
    win_zip = dist_dir / "DeskPet-Windows-x64.zip"
    mac_zip.write_bytes(b"mac-v1")
    win_zip.write_bytes(b"win-v1")

    monkeypatch.setattr(build_app, "ROOT", tmp_path)
    assert build_app.main(["--checksums"]) == 0
    assert build_app.main(["--verify-checksums"]) == 0

    # Stale .zip.sha256 after zip changes must fail verification
    mac_zip.write_bytes(b"mac-v2-updated")
    assert build_app.main(["--verify-checksums"]) == 1
    assert "FAIL DeskPet-macOS-arm64.zip.sha256" in capsys.readouterr().out

    # Regenerate from final bytes passes again
    assert build_app.main(["--checksums"]) == 0
    assert build_app.main(["--verify-checksums"]) == 0

    # SHA256SUMS.txt referencing a missing archive must fail
    sums = dist_dir / "SHA256SUMS.txt"
    sums.write_text(sums.read_text(encoding="ascii") + f"{'0' * 64}  Missing.zip\n", encoding="ascii")
    assert build_app.main(["--verify-checksums"]) == 1
    assert "FAIL SHA256SUMS.txt targets" in capsys.readouterr().out

    # Orphan .zip.sha256 must fail verify and get cleaned by --checksums
    (dist_dir / "Old.zip.sha256").write_text(f"{'0' * 64}  Old.zip\n", encoding="ascii")
    assert build_app.main(["--verify-checksums"]) == 1
    assert build_app.main(["--checksums"]) == 0
    assert not (dist_dir / "Old.zip.sha256").exists()


def test_bind_listener_and_server_url() -> None:
    with launcher._bind_listener("127.0.0.1", 0) as listener:
        port = listener.getsockname()[1]
        assert port > 0
    assert launcher._server_url("0.0.0.0", 18930) == "http://127.0.0.1:18930"
    assert launcher._server_url("::", 18930) == "http://[::1]:18930"


def test_startup_port_logging_normal_conflict_and_ephemeral(monkeypatch, capsys) -> None:
    import socket

    async def noop_serve(listener, host, open_browser, open_settings=False) -> None:
        return None

    monkeypatch.setattr(launcher, "_serve", noop_serve)

    # 1. Normal explicit port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]
    launcher.main(["--no-browser", "--host", "127.0.0.1", "--port", str(free_port)])
    out_normal = capsys.readouterr().out.strip()
    assert f"http://127.0.0.1:{free_port}" in out_normal
    assert f"requested port: {free_port}" in out_normal
    assert f"actual port: {free_port}" in out_normal

    # 2. Occupied explicit port -> automatic fallback + explicit requested/actual/URL log
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    busy_port = blocker.getsockname()[1]
    try:
        launcher.main(["--no-browser", "--host", "127.0.0.1", "--port", str(busy_port)])
    finally:
        blocker.close()
    out_conflict = capsys.readouterr().out.strip()
    assert f"requested port: {busy_port}" in out_conflict
    assert f"actual port: {busy_port}" not in out_conflict
    assert "fell back to port" in out_conflict
    assert "http://127.0.0.1:" in out_conflict

    # 3. Ephemeral --port 0
    launcher.main(["--no-browser", "--host", "127.0.0.1", "--port", "0"])
    out_zero = capsys.readouterr().out.strip()
    assert "requested port: 0" in out_zero
    assert "actual port: 0" not in out_zero
    assert "http://127.0.0.1:" in out_zero


@pytest.mark.parametrize("startup_error", [None, RuntimeError("Failed to resolve Python.Runtime.Loader.Initialize")])
def test_serve_desktop_wires_controller_and_start_callback(monkeypatch, startup_error) -> None:
    start_calls: list[tuple] = []
    created_windows: list[str] = []

    class DummyServer:
        def __init__(self) -> None:
            self.started = False
            self.should_exit = False
            self.config = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(services=None)))

        async def serve(self, sockets=None) -> None:
            self.started = True
            while not self.should_exit:
                await __import__("asyncio").sleep(0.01)

    dummy_server = DummyServer()
    monkeypatch.setattr(launcher, "_create_server", lambda host, port, app=None: dummy_server)

    def create_window(title, url, **kwargs):
        created_windows.append(title)
        win = MagicMock()
        win.native = None
        return win

    def start(func=None, gui=None):
        start_calls.append((func, gui))
        if startup_error is not None:
            raise startup_error
        if callable(func):
            func()

    fake_webview = SimpleNamespace(create_window=create_window, start=start, screens=[], guilib=None)
    notify = MagicMock()
    monkeypatch.setattr(launcher, "_notify_desktop_startup_error", notify)

    with launcher._bind_listener("127.0.0.1", 0) as listener:
        if startup_error is None:
            launcher._serve_desktop(listener, "127.0.0.1", fake_webview, open_settings=False)
            notify.assert_not_called()
        else:
            monkeypatch.setattr(launcher, "is_windows", lambda: True)
            with pytest.raises(RuntimeError) as exc:
                launcher._serve_desktop(listener, "127.0.0.1", fake_webview, open_settings=False)
            assert exc.value is startup_error
            notify.assert_called_once_with(startup_error)

    assert created_windows == ["DeskPet 设置", "DeskPet"]
    assert len(start_calls) == 1
    assert callable(start_calls[0][0])
    assert dummy_server.config.app.state.desktop_shell is not None
