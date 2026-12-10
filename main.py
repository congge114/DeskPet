from __future__ import annotations

import argparse
import asyncio
import errno
import os
import socket
import sys
import threading
import traceback
import warnings
import webbrowser
from time import monotonic, sleep
from types import ModuleType
from typing import Any

import uvicorn

from app import create_app
from core.config import ConfigManager
from core.desktop_shell import DesktopShellController
from core.platform import is_macos, is_windows

_STARTUP_TIMEOUT = 10.0
_SHUTDOWN_TIMEOUT = 20.0
_WINDOWS_RUNTIME_ERRORS = ("python.runtime", "pythonnet", "clr_loader", "0x80131515", "notsupportedexception")


def _bind_listener(host: str, port: int) -> socket.socket:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, flags=socket.AI_PASSIVE)
    candidates = [*range(port, min(65536, port + 10)), 0] if port else [0]
    failure = None
    for candidate in candidates:
        for family, sock_type, protocol, _, address in infos:
            listener = socket.socket(family, sock_type, protocol)
            try:
                if not is_windows():
                    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind((address[0], candidate, *address[2:]))
                listener.setblocking(False)
                return listener
            except OSError as exc:
                failure = exc
                listener.close()
                if exc.errno not in {errno.EADDRINUSE, errno.EADDRNOTAVAIL, 10048, 10049}:
                    raise
    if failure is not None:
        raise failure
    raise OSError("No addresses available for the requested listener")


def _server_url(host: str, port: int) -> str:
    host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host)
    authority = f"[{host}]" if ":" in host and not host.startswith("[") else host
    return f"http://{authority}:{port}"


def _format_listening_message(host: str, requested_port: int, actual_port: int) -> str:
    url = _server_url(host, actual_port)
    if requested_port > 0 and actual_port != requested_port:
        return (
            f"DeskPet port {requested_port} is in use; fell back to port {actual_port}. "
            f"Listening at {url} (requested port: {requested_port}, actual port: {actual_port})"
        )
    return f"DeskPet listening at {url} (requested port: {requested_port}, actual port: {actual_port})"


def _emit_listening_address(host: str, requested_port: int, actual_port: int) -> str:
    message = _format_listening_message(host, requested_port, actual_port)
    if sys.stdout is not None:
        print(message, flush=True)
    return message


def _create_server(host: str, port: int, app: Any | None = None) -> uvicorn.Server:
    logging_options = {"log_config": None} if sys.stdout is None or sys.stderr is None else {}
    config = uvicorn.Config(
        app if app is not None else create_app(),
        host=host, port=port, loop="asyncio", timeout_graceful_shutdown=5, **logging_options,
    )
    return uvicorn.Server(config)


async def _serve(listener: socket.socket, host: str, open_browser: bool, open_settings: bool = False) -> None:
    port = listener.getsockname()[1]
    server = _create_server(host, port)

    async def show_browser() -> None:
        while not server.started and not server.should_exit:
            await asyncio.sleep(0.05)
        if server.started:
            path = "" if open_settings else "/companion"
            await asyncio.to_thread(webbrowser.open, _server_url(host, port) + path)

    browser = asyncio.create_task(show_browser()) if open_browser else None
    try:
        await server.serve(sockets=[listener])
    finally:
        if browser is not None:
            browser.cancel()
            await asyncio.gather(browser, return_exceptions=True)


def _set_windows_loop_policy() -> None:
    if is_windows():
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            policy = getattr(asyncio, "WindowsProactorEventLoopPolicy", None)
            if policy is not None:
                asyncio.set_event_loop_policy(policy())


def _load_webview() -> ModuleType:
    import webview

    return webview


def _check_desktop_runtime() -> int:
    log_path = os.environ.get("DESKPET_RUNTIME_CHECK_LOG")
    try:
        _load_webview()
        if is_windows():
            from webview.guilib import initialize

            initialize("edgechromium")
        elif is_macos():
            import AppKit
    except Exception:
        details = traceback.format_exc()
        if log_path:
            try:
                with open(log_path, "w", encoding="utf-8") as handle:
                    handle.write(details)
            except OSError:
                pass
        if sys.stderr is not None:
            print(details, file=sys.stderr)
        return 1

    if log_path:
        try:
            with open(log_path, "w", encoding="utf-8") as handle:
                handle.write("OK runtime\n")
        except OSError:
            pass
    if sys.stdout is not None:
        print("OK runtime")
    return 0


def _format_windows_runtime_error(exc: BaseException) -> str:
    return (
        "DeskPet 无法加载 Windows 桌面运行时。\n\n"
        "右键点击 DeskPet-Windows-x64.zip，打开「属性」，勾选「解除锁定」后重新解压。\n"
        "已解压时，可在 PowerShell 中运行 Get-ChildItem <解压目录> -Recurse | Unblock-File。\n"
        "请确认已安装 .NET Framework 4.7.2+ 和 WebView2 Runtime，并避免在网络共享盘运行。\n\n"
        f"原始错误：{exc}"
    )


def _notify_desktop_startup_error(exc: BaseException) -> None:
    if is_windows() and getattr(sys, "frozen", False):
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, _format_windows_runtime_error(exc), "DeskPet 启动失败", 0x10)
        raise SystemExit(1) from exc


def _serve_desktop(
    listener: socket.socket, host: str, webview: ModuleType, *, open_settings: bool = False,
) -> None:
    port = listener.getsockname()[1]
    server = _create_server(host, port)
    fastapi_app = getattr(getattr(server, "config", None), "app", None)
    app_state = getattr(fastapi_app, "state", None)
    config_manager = getattr(getattr(app_state, "services", None), "config", None)
    controller = DesktopShellController(
        webview,
        config_manager if config_manager is not None else ConfigManager(),
        open_settings_on_start=open_settings,
    )
    if app_state is not None:
        app_state.desktop_shell = controller
    server.install_signal_handlers = lambda: None
    stopped = threading.Event()
    failure: Exception | SystemExit | None = None

    def run_server() -> None:
        nonlocal failure
        try:
            _set_windows_loop_policy()
            asyncio.run(server.serve(sockets=[listener]))
        except (Exception, SystemExit) as exc:
            failure = exc
        finally:
            stopped.set()

    thread = threading.Thread(target=run_server, name="DeskPet server", daemon=True)
    thread.start()
    try:
        deadline = monotonic() + _STARTUP_TIMEOUT
        while not server.started:
            if stopped.wait(0.05):
                raise RuntimeError("DeskPet server stopped before it was ready") from failure
            if monotonic() >= deadline:
                raise RuntimeError("Timed out waiting for the DeskPet server to start")
        if stopped.is_set():
            raise RuntimeError("DeskPet server stopped before the window opened") from failure

        controller.create_windows(_server_url(host, port))
        gui = "edgechromium" if is_windows() else "cocoa" if is_macos() else None
        try:
            webview.start(controller.on_webview_started, gui=gui)
        except Exception as exc:
            if is_windows():
                error = "".join(traceback.format_exception(exc)).casefold()
                if any(marker in error for marker in _WINDOWS_RUNTIME_ERRORS):
                    _notify_desktop_startup_error(exc)
            raise
    finally:
        server.should_exit = True
        thread.join(_SHUTDOWN_TIMEOUT)
        if thread.is_alive():
            raise RuntimeError("Timed out shutting down the DeskPet server")
    if failure is not None:
        raise RuntimeError("DeskPet server failed") from failure


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="DeskPet cross-platform desktop pet")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18930)
    parser.add_argument("--settings", action="store_true", help="also show the settings window on startup")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--desktop", dest="mode", action="store_const", const="desktop", help="open native desktop pet (default)")
    modes.add_argument("--browser", dest="mode", action="store_const", const="browser", help="open in default browser")
    modes.add_argument("--no-browser", dest="mode", action="store_const", const="no-browser", help="start server only")
    modes.add_argument("--check-runtime", action="store_true", help="check the desktop runtime and exit")
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    args.explicit_desktop = args.mode == "desktop"
    args.mode = args.mode or "desktop"
    return args


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    if args.check_runtime:
        raise SystemExit(_check_desktop_runtime())
    webview = None
    if args.mode == "desktop":
        try:
            webview = _load_webview()
        except ImportError:
            message = 'Desktop mode requires pywebview. Install it with: python -m pip install "pywebview>=5.3,<6.0"'
            if args.explicit_desktop:
                raise SystemExit(message) from None
            print(f"{message}\nOpening the default browser instead.", file=sys.stderr)
            args.mode = "browser"

    try:
        listener = _bind_listener(args.host, args.port)
    except OSError as exc:
        raise SystemExit(f"DeskPet 无法监听 {args.host}:{args.port}（{exc.strerror or exc}）") from None

    with listener:
        actual_port = listener.getsockname()[1]
        _emit_listening_address(args.host, args.port, actual_port)
        try:
            if webview is not None:
                _serve_desktop(listener, args.host, webview, open_settings=args.settings)
            else:
                _set_windows_loop_policy()
                try:
                    asyncio.run(_serve(listener, args.host, args.mode == "browser", open_settings=args.settings))
                except KeyboardInterrupt:
                    pass
        except OSError as exc:
            data_dir = os.environ.get("DESKPET_DATA_DIR")
            target = f"数据目录 {data_dir}" if data_dir else "数据目录"
            raise SystemExit(
                f"DeskPet 启动失败：无法访问或创建{target}（{exc.strerror or exc}）。请检查路径不是同名文件且当前用户有读写权限。"
            ) from None


def _has_stuck_pywebview_bridge_threads() -> bool:
    return any(
        thread.is_alive()
        and not thread.daemon
        and thread is not threading.main_thread()
        and getattr(getattr(thread, "_target", None), "__qualname__", "") == "js_bridge_call.<locals>._call"
        for thread in threading.enumerate()
    )


if __name__ == "__main__":
    main()
    deadline = monotonic() + 0.5
    while _has_stuck_pywebview_bridge_threads() and monotonic() < deadline:
        sleep(0.05)
    if _has_stuck_pywebview_bridge_threads():
        for stream in (sys.stdout, sys.stderr):
            try:
                if stream is not None:
                    stream.flush()
            except Exception:
                pass
        os._exit(0)
