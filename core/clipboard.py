from __future__ import annotations

import ctypes
import subprocess
from typing import Any

from core.platform import is_macos, is_windows

MAX_CLIPBOARD_CHARS = 2000


def _read_command(args: list[str]) -> str | None:
    result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", timeout=2.0)
    return result.stdout if result.returncode == 0 else None


def _read_macos() -> str:
    try:
        import AppKit

        text = AppKit.NSPasteboard.generalPasteboard().stringForType_(AppKit.NSPasteboardTypeString)
        if text is not None:
            return str(text)
    except Exception:
        pass
    text = _read_command(["pbpaste"])
    if text is None:
        raise RuntimeError("pbpaste failed")
    return text


def _read_windows() -> str:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    cf_unicode_text = 13

    if not user32.OpenClipboard(None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not user32.IsClipboardFormatAvailable(cf_unicode_text):
            return ""
        handle = user32.GetClipboardData(cf_unicode_text)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        address = kernel32.GlobalLock(handle)
        if not address:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return ctypes.wstring_at(address)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def _read_other() -> str | None:
    error = None
    for args in (["xclip", "-o", "-selection", "clipboard"], ["wl-paste"]):
        try:
            text = _read_command(args)
        except FileNotFoundError:
            continue
        except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
            error = exc
            continue
        if text is not None:
            return text
    if error is not None:
        raise error
    return None


def read_clipboard_text(*, max_chars: int = MAX_CLIPBOARD_CHARS) -> dict[str, Any]:
    try:
        if is_macos():
            text = _read_macos()
        elif is_windows():
            text = _read_windows()
        else:
            text = _read_other()
        if text is None:
            return {"ok": False, "text": "", "reason": "unsupported"}
        text = text.strip()
        max_chars = max(0, max_chars)
        return {"ok": True, "text": text[:max_chars], "truncated": len(text) > max_chars, "empty": not text}
    except Exception as exc:
        return {"ok": False, "text": "", "reason": str(exc)}
