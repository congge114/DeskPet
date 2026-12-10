from __future__ import annotations

import ctypes
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from core.config import ConfigManager
from core.desktop_shell import (
    DesktopShellController,
    companion_dimensions,
    companion_pet_box,
)

ROOT = Path(__file__).resolve().parent.parent


class FixPoint:
    NORTH = 1
    SOUTH = 2
    EAST = 4
    WEST = 8


class FakeEvent:
    def __init__(self, initial: bool = False) -> None:
        self.handlers: list = []
        self._set = initial

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self

    def is_set(self) -> bool:
        return self._set

    def set(self) -> None:
        self._set = True


class FakeWindow:
    def __init__(self, title: str, url: str, **kwargs) -> None:
        self.title = title
        self.url = url
        self.width = kwargs.get("width", 476)
        self.height = kwargs.get("height", 524)
        self.x = kwargs.get("x", 0)
        self.y = kwargs.get("y", 0)
        self.on_top = kwargs.get("on_top", False)
        self.hidden = kwargs.get("hidden", False)
        self.transparent = kwargs.get("transparent", False)
        self.native = None
        self.events = SimpleNamespace(closing=FakeEvent(), before_show=FakeEvent(), shown=FakeEvent())
        self.calls: list[tuple] = []

    def show(self) -> None:
        self.hidden = False
        self.events.shown.set()
        self.calls.append(("show",))

    def hide(self) -> None:
        self.hidden = True
        self.calls.append(("hide",))

    def restore(self) -> None:
        self.calls.append(("restore",))

    def destroy(self) -> None:
        self.calls.append(("destroy",))

    def move(self, x: int, y: int) -> None:
        self.x, self.y = x, y
        self.calls.append(("move", x, y))

    def resize(self, width: int, height: int, fix_point=None) -> None:
        self.width, self.height = width, height
        self.calls.append(("resize", width, height, fix_point))

    def evaluate_js(self, script: str) -> None:
        self.calls.append(("evaluate_js", script))


def make_shell(tmp_path: Path, *, open_settings: bool = False) -> tuple[DesktopShellController, list[FakeWindow]]:
    windows: list[FakeWindow] = []

    def create_window(title: str, url: str, **kwargs) -> FakeWindow:
        win = FakeWindow(title, url, **kwargs)
        windows.append(win)
        return win

    webview = SimpleNamespace(
        create_window=create_window,
        screens=[SimpleNamespace(x=0, y=0, width=1440, height=900)],
        window=SimpleNamespace(FixPoint=FixPoint),
        guilib=None,
    )
    config = ConfigManager(tmp_path / "settings.json")
    controller = DesktopShellController(webview, config, open_settings_on_start=open_settings)
    controller.create_windows("http://127.0.0.1:18930")
    return controller, windows


def test_startup_shows_companion_and_settings_close_keeps_pet_alive(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("core.desktop_shell._is_macos_cmd_q", lambda: False)
    shell, windows = make_shell(tmp_path)
    settings_win, companion_win = windows

    assert settings_win.hidden is True
    assert companion_win.hidden is True

    shell.on_webview_started()
    assert companion_win.hidden is False
    assert settings_win.hidden is True
    assert shell.status()["companion_visible"] is True
    assert shell.status()["settings_visible"] is False

    # Opening settings keeps the pet visible on the desktop.
    opened = shell.open_settings_window()
    assert opened["ok"] is True
    assert settings_win.hidden is False
    assert companion_win.hidden is False
    assert shell.status()["settings_visible"] is True
    assert shell.status()["companion_visible"] is True

    # Closing settings only hides settings and leaves the pet running.
    assert shell.on_settings_closing() is False
    assert settings_win.hidden is True
    assert companion_win.hidden is False
    assert ("destroy",) not in companion_win.calls

    # Closing the companion window exits the whole app.
    assert shell.on_companion_closing() is True
    assert ("destroy",) in settings_win.calls


def test_cmd_q_quits_from_settings_window(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("core.desktop_shell._is_macos_cmd_q", lambda: True)
    shell, windows = make_shell(tmp_path, open_settings=True)
    shell.on_webview_started()
    assert shell.on_settings_closing() is True
    assert ("destroy",) in windows[1].calls


def test_companion_geometry_drag_and_config_resize(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("core.desktop_shell.is_windows", lambda: False)
    monkeypatch.setattr("core.desktop_shell.is_macos", lambda: True)
    shell, _ = make_shell(tmp_path)
    shell.on_webview_started()

    assert companion_dimensions("pet", "md") == (476, 524)
    assert companion_dimensions("floating", "lg") == (364, 428)
    assert companion_pet_box("md") == (176, 198)

    assert shell.set_hit_rects([[10, 20, 100, 120], [0, 0, -5, 10]]) == {"ok": True, "count": 1}
    assert shell.begin_drag("right", "bottom")["ok"] is True
    moved = shell.drag_to_offset(-120, -80)
    assert moved["ok"] is True
    assert shell.end_drag() == {"ok": True}

    updated = shell._config.update({"pet_size": "lg", "companion_on_top": False})
    shell.on_config_updated(updated)
    assert shell.companion_window.on_top is False
    assert (shell.companion_window.width, shell.companion_window.height) == companion_dimensions("pet", "lg")


def test_macos_global_click_dispatches_outside_hit_rects(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("core.desktop_shell.is_macos", lambda: True)
    monkeypatch.setattr("core.desktop_shell.is_windows", lambda: False)
    shell, windows = make_shell(tmp_path)
    shell.on_webview_started()
    shell.set_companion_expanded("chat")
    shell.set_hit_rects([[100, 100, 150, 150]])

    frame = SimpleNamespace(origin=SimpleNamespace(x=10, y=20), size=SimpleNamespace(width=476, height=524))
    fake_ns_window = SimpleNamespace(frame=lambda: frame)
    fake_appkit = SimpleNamespace(
        NSEvent=SimpleNamespace(mouseLocation=lambda: SimpleNamespace(x=20, y=500)),
    )
    shell._click_window = fake_ns_window
    monkeypatch.setitem(sys.modules, "AppKit", fake_appkit)

    shell._on_macos_global_click()
    assert any(
        call[0] == "evaluate_js" and "deskpet:outside-click" in call[1]
        for call in windows[1].calls
    )


def test_windows_dwm_hit_region_and_monitor_clamp(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("core.desktop_shell.is_windows", lambda: True)
    monkeypatch.setattr("core.desktop_shell.is_macos", lambda: False)

    dwm_attrs: list[tuple[int, int]] = []
    margins_seen: list[tuple[int, int, int, int]] = []
    rgn_calls: list[tuple] = []
    set_pos_calls: list[tuple] = []

    fake_dwmapi = SimpleNamespace(
        DwmSetWindowAttribute=lambda hwnd, attr, ptr, size: (
            dwm_attrs.append((attr, ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint)).contents.value)), 0
        )[1],
        DwmExtendFrameIntoClientArea=lambda hwnd, ptr: (
            margins_seen.append((
                ptr._obj.cxLeftWidth, ptr._obj.cxRightWidth, ptr._obj.cyTopHeight, ptr._obj.cyBottomHeight,
            )), 0
        )[1],
    )
    next_rgn = iter([101, 102, 103])
    fake_gdi32 = SimpleNamespace(
        CreateRectRgn=lambda l, t, r, b: (rgn_calls.append(("create", l, t, r, b)), next(next_rgn))[1],
        CombineRgn=lambda dst, a, b, mode: (rgn_calls.append(("combine", dst, a, b, mode)), 1)[1],
        DeleteObject=lambda obj: (rgn_calls.append(("delete", obj)), 1)[1],
    )
    fake_user32 = SimpleNamespace(
        SetWindowRgn=lambda hwnd, rgn, redraw: (rgn_calls.append(("set", getattr(rgn, "value", rgn), redraw)), 1)[1],
        SetWindowPos=lambda hwnd, after, x, y, cx, cy, flags: (set_pos_calls.append((x, y, flags)), 1)[1],
        GetSystemMetrics=lambda idx: {0: 1920, 1: 1080, 76: -1920, 77: 0, 78: 3840, 79: 1080}.get(idx, 0),
    )
    monkeypatch.setattr("core.desktop_shell._win32_dwmapi", lambda: fake_dwmapi)
    monkeypatch.setattr("core.desktop_shell._win32_gdi32", lambda: fake_gdi32)
    monkeypatch.setattr("core.desktop_shell._win32_user32", lambda: fake_user32)
    monkeypatch.setattr("core.desktop_shell._win32_monitor_rect_for_point", lambda px, py, s: (-1920, 100, 0, 900))

    shell, windows = make_shell(tmp_path)
    companion_win = windows[1]
    assert companion_win.transparent is False
    companion_win.native = SimpleNamespace(Handle=4242, InvokeRequired=False, scale_factor=1.0)

    shell.set_hit_rects([[300, 326, 176, 198], [8, 40, 340, 310]])
    shell._prepare_win32_companion()

    assert (33, 1) in dwm_attrs
    assert (34, 0xFFFFFFFE) in dwm_attrs
    assert (-1, -1, -1, -1) in margins_seen
    assert any(call[0] == "combine" for call in rgn_calls)
    assert any(call[0] == "set" and call[2] is True for call in rgn_calls)

    shell._move_companion_window(120, 240)
    assert set_pos_calls[-1] == (120, 240, 0x0001 | 0x0004 | 0x0010)

    # Secondary monitor vertical clamp keeps pet within (-1920, 100, 0, 900).
    cx, cy = shell._drag_clamp_position(-1000, -500, 476, 524, (-1920, 0, 1920, 1080))
    assert cx == -1000
    assert cy == 100 - (524 - 198)


def test_pet_sprites_present_and_color_key_safe() -> None:
    expected = {
        "codex": 18,
        "claude": 18,
        "gemini": 18,
    }
    webp_files = sorted((ROOT / "static" / "pets").rglob("*.webp"))
    assert len(webp_files) == sum(expected.values())
    for char_id, count in expected.items():
        assert len(list((ROOT / "static" / "pets" / char_id).glob("*.webp"))) == count

    try:
        from PIL import Image
    except ImportError:
        pytest.skip("Pillow not installed")
    for path in webp_files:
        with Image.open(path) as img:
            rgba = img.convert("RGBA")
            assert rgba.size == (384, 384)
            pixels = rgba.get_flattened_data() if hasattr(rgba, "get_flattened_data") else rgba.getdata()
            assert (255, 0, 0, 255) not in pixels, f"Found #FF0000 in {path}"


def test_frontend_art_and_animator_physics_with_node() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    script = r"""
    const art = require('./static/pet-art.js');
    const anim = require('./static/pet-animator.js');
    const chars = Object.keys(art.PET_CHARACTERS);
    const sigCount = Object.keys(art.PET_SIGNATURE_ACTIONS).length;
    const speech = art.buildSpeechLine('codex', 'greeting', 0);
    const svg = art.renderPetSvg('gemini', 'degraded');
    const spring = anim.springStep({ value: 0, velocity: 0 }, 1, 240, Math.sqrt(240) * 1.5, 0.016);
    const arc = anim.computeDoubleJumpArc(0.5);
    let drool = { drops: [], ripples: [], spawnIn: 0 };
    for (let i = 0; i < 40; i++) drool = anim.stepDroolPhysics(drool, 0.02, { x: 50, y: 40, floor: 90, gravity: 400 });
    const blendMid = anim.computeTransitionBlend(0.17, 0.34, false);
    console.log(JSON.stringify({ chars, sigCount, speechOk: speech.length > 5, svgOk: svg.includes('pet-drool-fx'), springVal: spring.value, arc, ripples: drool.ripples.length, blendMid }));
    """
    proc = subprocess.run([node, "-e", script], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True)
    result = json.loads(proc.stdout)
    assert set(result["chars"]) == {"codex", "gemini", "claude"}
    assert result["sigCount"] == 15
    assert result["speechOk"] is True
    assert result["svgOk"] is True
    assert 0 < result["springVal"] < 1
    assert result["arc"] < 0
    assert result["ripples"] >= 1
    assert 0 < result["blendMid"] < 1


def test_windows_rounded_hit_region_and_hide_companion_fallback(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("core.desktop_shell.is_windows", lambda: True)
    monkeypatch.setattr("core.desktop_shell.is_macos", lambda: False)

    rgn_calls: list[tuple] = []
    pos_notified: list[bool] = []
    next_rgn = iter([201, 202, 203, 204])
    fake_gdi32 = SimpleNamespace(
        CreateRectRgn=lambda l, t, r, b: (rgn_calls.append(("rect", l, t, r, b)), next(next_rgn))[1],
        CreateRoundRectRgn=lambda l, t, r, b, rx, ry: (rgn_calls.append(("round", l, t, r, b, rx, ry)), next(next_rgn))[1],
        CombineRgn=lambda dst, a, b, mode: 1,
        DeleteObject=lambda obj: 1,
    )
    fake_user32 = SimpleNamespace(
        SetWindowRgn=lambda hwnd, rgn, redraw: (rgn_calls.append(("set", redraw)), 1)[1],
        SetWindowPos=lambda *args: 1,
        GetDpiForWindow=lambda hwnd: 144,
    )
    fake_dwmapi = SimpleNamespace(
        DwmSetWindowAttribute=lambda *args: 0,
        DwmExtendFrameIntoClientArea=lambda *args: 0,
    )
    monkeypatch.setattr("core.desktop_shell._win32_gdi32", lambda: fake_gdi32)
    monkeypatch.setattr("core.desktop_shell._win32_user32", lambda: fake_user32)
    monkeypatch.setattr("core.desktop_shell._win32_dwmapi", lambda: fake_dwmapi)

    shell, windows = make_shell(tmp_path)
    controller = SimpleNamespace(NotifyParentWindowPositionChanged=lambda: pos_notified.append(True))
    webview_ctrl = SimpleNamespace(CoreWebView2Controller=controller)
    windows[1].native = SimpleNamespace(
        Handle=8888, InvokeRequired=False, scale_factor=1.5, ShowInTaskbar=True,
        ClientSize=SimpleNamespace(Width=546, Height=642),
        browser=SimpleNamespace(webview=webview_ctrl),
    )

    assert shell.set_hit_rects([[8, 364, 268, 56, 20, 0]]) == {"ok": True, "count": 1}
    assert any(call[0] == "round" and call[5] == 60 and call[6] == 60 for call in rgn_calls)

    shell._move_companion_window(100, 200)
    assert pos_notified == [True]

    # When tray icon is unavailable and settings is hidden, hide_companion falls back to opening settings.
    shell.on_webview_started()
    hidden = shell.hide_companion()
    assert hidden["ok"] is True
    assert hidden["companion_visible"] is False
    assert hidden["settings_visible"] is True
    assert hidden["fallback_settings"] is True


def test_animator_click_feedback_pause_resume_and_blink_with_node() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    script = r"""
    const art = require('./static/pet-art.js');
    const anim = require('./static/pet-animator.js');
    const noop = () => {};
    const drawCalls = [];
    const ctx = {
        setTransform: noop, clearRect: noop, save: noop, restore: noop,
        translate: noop, rotate: noop, scale: noop,
        drawImage: (...args) => drawCalls.push(args),
        beginPath: noop, ellipse: noop, fill: noop, stroke: noop,
        createRadialGradient: () => ({ addColorStop: noop }),
        createLinearGradient: () => ({ addColorStop: noop }),
        fillRect: noop, fillText: noop, moveTo: noop, lineTo: noop,
    };
    const offscreen = () => ({ width: 0, height: 0, getContext: () => ({ ...ctx, drawImage: noop }) });
    const doc = { createElement: offscreen };
    const canvas = { clientWidth: 176, clientHeight: 198, width: 0, height: 0, ownerDocument: doc, getContext: () => ctx };
    global.Image = class FakeImage {
        set src(url) {
            this.url = url;
            this.naturalWidth = this.naturalHeight = 384;
            queueMicrotask(() => this.onload?.());
        }
    };
    global.requestAnimationFrame = () => 1;
    global.cancelAnimationFrame = noop;
    (async () => {
        const instance = new anim.PetCanvasAnimator(canvas, { active: true, characterId: 'gemini', mood: 'idle', reducedMotion: false });
        await Promise.all(['codex', 'gemini', 'claude'].map(anim.preloadCharacter));
        instance.setState({ characterId: 'gemini', pose: 'idle' });
        instance.triggerClickFeedback();
        const afterClick = instance.getDiagnostics();
        instance.clickFeedback = null;
        instance.transition = null;
        instance.time = instance.blinkAt + 0.02;
        drawCalls.length = 0;
        instance.draw();
        const midBlinkDraws = drawCalls.filter((args) => args.length === 9);
        const midBlinkUsedMix = midBlinkDraws.length === 1 && midBlinkDraws[0][0] === instance.blendCanvas;
        instance.time = instance.blinkAt + 0.10;
        drawCalls.length = 0;
        instance.draw();
        const peakBlinkDraws = drawCalls.filter((args) => args.length === 9);
        const peakBlinkUsedBlinkWebp = peakBlinkDraws.length === 1 && peakBlinkDraws[0][0].url?.endsWith('/gemini/blink.webp');
        instance.pause();
        const afterPause = instance.getDiagnostics();
        instance.resume();
        const afterResume = instance.getDiagnostics();
        instance.setReducedMotion(true);
        const afterReduced = instance.getDiagnostics();
        console.log(JSON.stringify({
            blinkMin: anim.BLINK_MIN_SECONDS,
            blinkMax: anim.BLINK_MAX_SECONDS,
            clickSec: anim.CLICK_FEEDBACK_SECONDS,
            reboundSec: anim.DROP_REBOUND_SECONDS,
            geminiHasBlink: art.PET_CHARACTERS.gemini.hasBlink,
            geminiMouth: art.PET_CHARACTERS.gemini.mouth,
            midBlinkUsedMix, peakBlinkUsedBlinkWebp,
            afterClick, afterPause, afterResume, afterReduced,
        }));
    })();
    """
    proc = subprocess.run([node, "-e", script], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True)
    res = json.loads(proc.stdout)
    assert res["blinkMin"] == 4.0 and res["blinkMax"] == 8.0
    assert res["clickSec"] == 0.26 and res["reboundSec"] == 0.21
    assert res["geminiHasBlink"] is True
    assert res["geminiMouth"] == {"x": 45.8, "y": 51.0}
    assert res["midBlinkUsedMix"] is True
    assert res["peakBlinkUsedBlinkWebp"] is True
    assert res["afterClick"]["clickFeedbackActive"] is True
    assert res["afterClick"]["blinkPose"] == "blink"
    assert res["afterClick"]["clickPose"] == "full"
    assert res["afterClick"]["nextBlinkInSec"] is not None
    assert res["afterPause"]["active"] is False and res["afterPause"]["clickFeedbackActive"] is False
    assert res["afterResume"]["active"] is True
    assert res["afterReduced"]["reducedMotion"] is True and res["afterReduced"]["frameRunning"] is False


def test_windows_pet_animation_effect_hints() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    index_html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    settings_js = (ROOT / "static" / "settings.js").read_text(encoding="utf-8")
    companion_html = (ROOT / "static" / "companion.html").read_text(encoding="utf-8")
    companion_js = (ROOT / "static" / "companion.js").read_text(encoding="utf-8")
    companion_css = (ROOT / "static" / "companion.css").read_text(encoding="utf-8")

    assert "Windows 设置 → 辅助功能 → 视觉效果" in readme
    assert "prefers-reduced-motion: reduce" in readme

    assert "companion-motion-note" in index_html
    assert "isWindows && config.companion_mode === 'pet'" in index_html
    assert "Windows 设置 → 辅助功能 → 视觉效果" in index_html
    assert "reducedMotionQuery" in settings_js
    assert "检测到 Windows 系统「动画效果」已关闭" in settings_js

    assert "platform === 'windows' && mode === 'pet' && reducedMotionActive" in companion_html
    assert "reducedMotionActive: reducedMotion.matches" in companion_js
    assert "this.reducedMotionActive = reducedMotion.matches;" in companion_js
    assert ".motion-hint" in companion_css
    assert "#ff0000" not in companion_css.lower()


def test_winforms_show_companion_does_not_deadlock_and_respects_animation_preference(
    tmp_path: Path, monkeypatch,
) -> None:
    import threading

    monkeypatch.setattr("core.desktop_shell.is_windows", lambda: True)
    monkeypatch.setattr("core.desktop_shell.is_macos", lambda: False)

    spi_calls: list[tuple[int, int]] = []
    current_anim = [0]

    def fake_spi(action, param, ptr, flags):
        if action == 0x1042:
            ctypes.cast(ptr, ctypes.POINTER(ctypes.c_int)).contents.value = current_anim[0]
            spi_calls.append((action, current_anim[0]))
            return 1
        if action == 0x1043:
            current_anim[0] = int(getattr(ptr, "value", ptr) or 0)
            spi_calls.append((action, current_anim[0]))
            return 1
        return 0

    fake_user32 = SimpleNamespace(
        SystemParametersInfoW=fake_spi,
        SetWindowRgn=lambda hwnd, rgn, redraw: 1,
        GetDpiForWindow=lambda hwnd: 96,
    )
    fake_gdi32 = SimpleNamespace(
        CreateRectRgn=lambda *args: 301,
        CombineRgn=lambda *args: 1,
        DeleteObject=lambda *args: 1,
    )
    fake_dwmapi = SimpleNamespace(
        DwmSetWindowAttribute=lambda *args: 0,
        DwmExtendFrameIntoClientArea=lambda *args: 0,
    )
    monkeypatch.setattr("core.desktop_shell._win32_user32", lambda: fake_user32)
    monkeypatch.setattr("core.desktop_shell._win32_gdi32", lambda: fake_gdi32)
    monkeypatch.setattr("core.desktop_shell._win32_dwmapi", lambda: fake_dwmapi)

    shell, windows = make_shell(tmp_path)
    companion_win = windows[1]
    companion_win.native = SimpleNamespace(
        Handle=9001, InvokeRequired=False, scale_factor=1.0, ShowInTaskbar=True,
        ClientSize=SimpleNamespace(Width=476, Height=524),
    )

    ui_done = threading.Event()
    ui_error: list[BaseException] = []

    original_show = companion_win.show

    def blocking_show() -> None:
        # Simulate WinForms Control.Invoke blocking on a separate UI thread while that UI thread
        # executes _prepare_win32_companion_on_ui -> _sync_win32_hit_region_on_ui and also checks status().
        def ui_thread() -> None:
            try:
                shell._prepare_win32_companion_on_ui(companion_win.native, False)
                assert shell.status()["companion_visible"] is True
            except BaseException as exc:
                ui_error.append(exc)
            finally:
                ui_done.set()

        t = threading.Thread(target=ui_thread, daemon=True)
        t.start()
        assert ui_done.wait(timeout=2.0), "AB-BA deadlock detected between show_companion() and WinForms UI thread!"
        t.join(timeout=1.0)
        original_show()

    companion_win.show = blocking_show
    shell.on_webview_started()

    assert ui_error == []
    assert current_anim[0] == 0
    assert not any(action == 0x1043 for action, _ in spi_calls)

    # The enabled preference is also left unchanged.
    spi_calls.clear()
    current_anim[0] = 1
    shell._ensure_windows_animation_effects()
    assert current_anim[0] == 1
    assert not any(action == 0x1043 for action, _ in spi_calls)


def test_macos_hide_companion_keeps_dock_hidden_when_tray_active(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("core.desktop_shell.is_macos", lambda: True)
    monkeypatch.setattr("core.desktop_shell.is_windows", lambda: False)

    shell, _ = make_shell(tmp_path)
    dock_calls: list[bool] = []
    monkeypatch.setattr(shell, "_sync_macos_dock_visibility", lambda *, hide_dock, activate_settings=False: dock_calls.append(hide_dock))
    monkeypatch.setattr(shell, "_refresh_tray", lambda settings=None: None)
    shell._tray_icon = object()
    shell.on_webview_started()
    dock_calls.clear()

    hidden = shell.hide_companion()
    assert hidden["ok"] is True
    assert hidden["companion_visible"] is False
    assert dock_calls[-1] is True


def test_space_switch_visibility_preserves_edge_cling_in_companion_js() -> None:
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    if node is None:
        pytest.skip("node not available")
    root = Path(__file__).resolve().parent.parent
    script = f"""
const fs = require("fs");
const vm = require("vm");
let registered = null;
const doc = {{ hidden: false, listeners: {{}}, addEventListener(e, fn) {{ this.listeners[e] = fn; }}, removeEventListener() {{}}, body: {{ classList: {{ toggle() {{}} }}, style: {{ setProperty() {{}} }} }}, documentElement: {{ dataset: {{}}, toggleAttribute() {{}} }} }};
const win = {{
  innerWidth: 1200, innerHeight: 800,
  addEventListener() {{}}, removeEventListener() {{}},
  matchMedia: () => ({{ matches: false, addEventListener() {{}}, removeEventListener() {{}} }}),
  DeskPetArt: {{
    PET_CHARACTERS: {{ codex: {{ id: "codex", name: "Codex", accent: "#5b8def", interactActions: [{{ id: "pat", icon: "x", label: "x" }}], signatureActions: [] }} }},
    PET_MOOD_PRESETS: [],
    PET_SIGNATURE_ACTIONS: {{}},
    petId: (id) => id || "codex",
    getPoseMotion: () => "idle",
  }},
}};
const ctx = vm.createContext({{
  window: win, globalThis: win, document: doc, location: {{ href: "http://127.0.0.1/", protocol: "http:" }},
  matchMedia: win.matchMedia,
  Alpine: {{ data(name, factory) {{ if (name === "deskPetCompanion") registered = factory; }} }},
  setTimeout, clearTimeout, requestAnimationFrame: () => 1, cancelAnimationFrame() {{}},
  URL, CustomEvent: class {{}}, console,
}});
vm.runInContext(fs.readFileSync({json.dumps(str(root / "static" / "companion.js"))}, "utf8"), ctx);
doc.listeners["alpine:init"]?.();
const vmObj = registered();
vmObj.config = {{ companion_mode: "pet", pet_character: "codex", pet_edge_cling_enabled: true }};
vmObj.desktopMode = true;
vmObj.companionVisible = true;
vmObj.edgeState = "clinging";
vmObj.edgeSide = "right";
// Simulate switching macOS Spaces / Windows Virtual Desktops away and back
doc.hidden = true;
vmObj.syncAnimationVisibility();
const duringHidden = {{ edgeState: vmObj.edgeState, edgeSide: vmObj.edgeSide }};
doc.hidden = false;
vmObj.syncAnimationVisibility();
const afterReturn = {{ edgeState: vmObj.edgeState, edgeSide: vmObj.edgeSide }};
// Explicitly hiding companion to tray MUST still reset edgeState
vmObj.companionVisible = false;
vmObj.syncAnimationVisibility();
const afterTrayHide = {{ edgeState: vmObj.edgeState, edgeSide: vmObj.edgeSide }};
console.log(JSON.stringify({{ duringHidden, afterReturn, afterTrayHide }}));
"""
    proc = subprocess.run([node, "-e", script], check=True, capture_output=True, text=True)
    result = json.loads(proc.stdout.strip())
    assert result["duringHidden"] == {"edgeState": "clinging", "edgeSide": "right"}
    assert result["afterReturn"] == {"edgeState": "clinging", "edgeSide": "right"}
    assert result["afterTrayHide"] == {"edgeState": "none", "edgeSide": None}
