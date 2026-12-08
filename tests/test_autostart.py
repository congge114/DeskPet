from __future__ import annotations

import plistlib
from pathlib import Path

import pytest

from core.autostart import APP_NAME, MACOS_LABEL, AutoStartError, AutoStartManager


def test_macos_frozen_autostart_roundtrip(tmp_path: Path) -> None:
    bundle = tmp_path / "Applications" / "DeskPet.app"
    exe = bundle / "Contents" / "MacOS" / "DeskPet"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    plist = tmp_path / "LaunchAgents" / f"{MACOS_LABEL}.plist"

    manager = AutoStartManager(system="Darwin", executable=exe, frozen=True, plist_path=plist)
    initial = manager.status()
    assert initial.supported is True
    assert initial.enabled is False
    assert initial.command == ("/usr/bin/open", "-a", str(bundle))

    enabled = manager.set_enabled(True)
    assert enabled.enabled is True
    assert plist.is_file()
    data = plistlib.loads(plist.read_bytes())
    assert data["Label"] == MACOS_LABEL
    assert data["ProgramArguments"] == ["/usr/bin/open", "-a", str(bundle)]
    assert data["RunAtLoad"] is True

    disabled = manager.set_enabled(False)
    assert disabled.enabled is False
    assert not plist.exists()


def test_macos_app_translocation_rejected(tmp_path: Path) -> None:
    exe = tmp_path / "AppTranslocation" / "abc" / "DeskPet.app" / "Contents" / "MacOS" / "DeskPet"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")

    manager = AutoStartManager(system="Darwin", executable=exe, frozen=True, plist_path=tmp_path / "p.plist")
    status = manager.status()
    assert status.supported is False
    assert "DeskPet.app" in (status.reason or "")
    with pytest.raises(AutoStartError):
        manager.set_enabled(True)


def test_windows_frozen_autostart_roundtrip(tmp_path: Path) -> None:
    exe = tmp_path / "DeskPet.exe"
    exe.write_text("", encoding="utf-8")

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
        def OpenKey(*args):
            return _FakeKey()

        @staticmethod
        def CreateKeyEx(*args):
            return _FakeKey()

        @staticmethod
        def QueryValueEx(key, name):
            if name not in store:
                raise FileNotFoundError(name)
            return store[name], 1

        @staticmethod
        def SetValueEx(key, name, reserved, reg_type, value):
            store[name] = value

        @staticmethod
        def DeleteValue(key, name):
            if name not in store:
                raise FileNotFoundError(name)
            del store[name]

    manager = AutoStartManager(system="Windows", executable=exe, frozen=True, winreg_module=_FakeWinReg)
    assert manager.status().enabled is False
    assert manager.set_enabled(True).enabled is True
    assert APP_NAME in store and str(exe) in store[APP_NAME]
    assert manager.set_enabled(False).enabled is False
    assert APP_NAME not in store


def test_unsupported_platform(tmp_path: Path) -> None:
    exe = tmp_path / "deskpet"
    exe.write_text("", encoding="utf-8")
    manager = AutoStartManager(system="Linux", executable=exe, frozen=True)
    assert manager.status().supported is False
    with pytest.raises(AutoStartError):
        manager.set_enabled(True)
