from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def _isolate_os_autostart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from core import autostart

    plist_path = tmp_path / "LaunchAgents" / f"{autostart.MACOS_LABEL}.plist"
    monkeypatch.setattr(autostart, "_default_launch_agent_path", lambda: plist_path)

    store: dict[str, str] = {}

    class _FakeKey:
        def __enter__(self) -> _FakeKey:
            return self

        def __exit__(self, *_: object) -> None:
            return None

    class _FakeWinReg:
        HKEY_CURRENT_USER = 1
        KEY_QUERY_VALUE = 1
        KEY_SET_VALUE = 2
        REG_SZ = 1

        @staticmethod
        def OpenKey(root: int, subkey: str, reserved: int = 0, access: int = 0) -> _FakeKey:
            return _FakeKey()

        @staticmethod
        def CreateKeyEx(root: int, subkey: str, reserved: int = 0, access: int = 0) -> _FakeKey:
            return _FakeKey()

        @staticmethod
        def QueryValueEx(key: _FakeKey, name: str) -> tuple[str, int]:
            if name not in store:
                raise FileNotFoundError(name)
            return store[name], _FakeWinReg.REG_SZ

        @staticmethod
        def SetValueEx(key: _FakeKey, name: str, reserved: int, reg_type: int, value: str) -> None:
            store[name] = value

        @staticmethod
        def DeleteValue(key: _FakeKey, name: str) -> None:
            if name not in store:
                raise FileNotFoundError(name)
            del store[name]

    monkeypatch.setattr(autostart, "_load_winreg", lambda: _FakeWinReg)
