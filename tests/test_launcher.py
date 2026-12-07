from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import main as launcher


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


def test_bind_listener_and_server_url() -> None:
    with launcher._bind_listener("127.0.0.1", 0) as listener:
        port = listener.getsockname()[1]
        assert port > 0
    assert launcher._server_url("0.0.0.0", 18930) == "http://127.0.0.1:18930"
    assert launcher._server_url("::", 18930) == "http://[::1]:18930"


def test_serve_desktop_wires_controller_and_start_callback(monkeypatch) -> None:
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
        if callable(func):
            func()

    fake_webview = SimpleNamespace(create_window=create_window, start=start, screens=[], guilib=None)

    with launcher._bind_listener("127.0.0.1", 0) as listener:
        launcher._serve_desktop(listener, "127.0.0.1", fake_webview, open_settings=False)

    assert created_windows == ["DeskPet 设置", "DeskPet"]
    assert len(start_calls) == 1
    assert callable(start_calls[0][0])
    assert dummy_server.config.app.state.desktop_shell is not None
