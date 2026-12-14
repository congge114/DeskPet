import asyncio
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from api import routes
from core import clipboard
from core.wake_monitor import WakeMonitor


@pytest.fixture
def desktop_app(tmp_path):
    app = FastAPI()
    app.include_router(routes.router)
    app.state.services = routes.AppServices(tmp_path)
    return app


def test_wake_drift_and_cooldown(desktop_app, monkeypatch):
    services = desktop_app.state.services
    settings = SimpleNamespace(pet_wake_greeting_enabled=True)
    monkeypatch.setattr(services.config, "load", lambda: settings)
    publish = AsyncMock(wraps=services.event_bus.publish)
    monkeypatch.setattr(services.event_bus, "publish", publish)
    wall, mono = 1000.0, 50.0
    monitor = WakeMonitor(services.config, services.event_bus, wall_clock=lambda: wall, mono_clock=lambda: mono)

    async def check():
        nonlocal wall, mono
        wall += 30
        mono += 30
        assert monitor.check_once() is None
        wall += 630
        mono += 30
        slept = monitor.check_once()
        assert slept == 600
        assert monitor.check_once() is None
        assert await monitor.trigger_wake(slept)
        assert not await monitor.trigger_wake(600, force=True)
        publish.assert_awaited_once_with("system.wake", {"slept_sec": 600, "source": "sleep_resume"})

        mono += 180
        settings.pet_wake_greeting_enabled = False
        assert not await monitor.trigger_wake(600)
        assert await monitor.trigger_wake(-1, force=True)
        publish.assert_awaited_with("system.wake", {"slept_sec": 0, "source": "sleep_resume"})

        await monitor.start()
        try:
            task = monitor._task
            await monitor.start()
            assert task is monitor._task
        finally:
            await monitor.close()
        assert task.cancelled()

    asyncio.run(check())


def test_clipboard_explicit_read(desktop_app, monkeypatch):
    monkeypatch.setattr(clipboard, "is_windows", lambda: False)
    monkeypatch.setattr(clipboard, "is_macos", lambda: False)
    read = Mock(side_effect=[
        "  " + "字" * (clipboard.MAX_CLIPBOARD_CHARS + 1) + "\n",
        "\n ",
        OSError("clipboard unavailable"),
        None,
    ])
    monkeypatch.setattr(clipboard, "_read_other", read)
    api_read = Mock(wraps=clipboard.read_clipboard_text)
    monkeypatch.setattr(routes, "read_clipboard_text", api_read)
    route = "/api/clipboard/read"
    with TestClient(desktop_app) as client:
        assert client.post(route, headers={"Origin": "https://example.net"}).status_code == 403
        assert client.get(route).status_code == 405
        api_read.assert_not_called()
        read.assert_not_called()

        response = client.post(route, headers={"Origin": "http://testserver"})
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        assert response.json() == {
            "ok": True, "text": "字" * clipboard.MAX_CLIPBOARD_CHARS, "truncated": True, "empty": False,
        }
        assert client.post(route).json() == {"ok": True, "text": "", "truncated": False, "empty": True}
        assert client.post(route).json() == {"ok": False, "text": "", "reason": "clipboard unavailable"}
        assert client.post(route).json() == {"ok": False, "text": "", "reason": "unsupported"}
        assert api_read.call_count == read.call_count == 4


def test_desktop_wake_route(desktop_app, monkeypatch):
    services = desktop_app.state.services
    publish = AsyncMock(wraps=services.event_bus.publish)
    monkeypatch.setattr(services.event_bus, "publish", publish)
    route = "/api/desktop/wake"
    with TestClient(desktop_app) as client:
        assert client.post(route, headers={"Origin": "https://example.net"}).status_code == 403
        publish.assert_not_awaited()
        response = client.post(route, headers={"Origin": "http://testserver"}, json={"force": True})
        assert response.status_code == 200
        assert response.json() == {"ok": True, "published": True}
        publish.assert_awaited_once_with("system.wake", {"slept_sec": 300, "source": "sleep_resume"})
        assert client.post(route, json={"slept_sec": 450, "force": True}).json() == {"ok": True, "published": False}


def test_companion_desktop_roam():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required to run the companion VM test")
    companion = Path(__file__).resolve().parents[1] / "static" / "companion.js"
    script = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

let factory;
let frameId = 0, clock = 0;
const frames = new Map();
const motion = { matches: false };
const math = Object.create(Math);
math.random = () => .25;
vm.runInNewContext(fs.readFileSync(process.argv[1], "utf8"), {
    window: { DeskPetArt: {}, innerWidth: 800, innerHeight: 600 },
    document: { addEventListener: (_, callback) => callback() },
    Alpine: { data: (_, create) => { factory = create; } },
    matchMedia: (query) => query.includes("reduced-motion") ? motion : { matches: false },
    requestAnimationFrame: (callback) => { frames.set(++frameId, callback); return frameId; },
    cancelAnimationFrame: (id) => frames.delete(id),
    performance: { now: () => clock },
    Math: math,
    setTimeout: () => 0,
    clearTimeout: () => {},
});

function companionAt(x) {
    const pet = factory();
    const bounds = { ok: true, x, y: 45, width: 476, height: 524, screen_width: 800, screen_height: 600 };
    const moves = [];
    pet.config = { pet_roam_enabled: true, pet_chatter_enabled: false };
    pet.getCompanionBounds = () => ({ ...bounds });
    pet.moveCompanion = async (nextX, y, allowFlushEdge) => {
        moves.push({ x: nextX, y, allowFlushEdge });
        Object.assign(bounds, { x: nextX, y });
        return { ...bounds };
    };
    return { pet, moves };
}

async function tick() {
    const callbacks = Array.from(frames.values());
    frames.clear();
    clock += 32;
    for (const callback of callbacks) await callback(clock);
}

(async () => {
    for (const [startX, facing] of [[16, "right"], [307, "left"]]) {
        const { pet, moves } = companionAt(startX);
        await pet.startDesktopRoam();
        assert.equal(pet.edgeState, "walking");
        assert.equal(pet.mood, "walk");
        assert.equal(pet.walkFacing, facing);
        for (let i = 0; frames.size && i < 100; i++) await tick();
        assert.equal(frames.size, 0);
        assert.equal(pet.edgeState, "none");
        assert.equal(pet.walkFacing, null);
        assert.ok(moves.length > 1);
        assert.ok(Math.abs(moves.at(-1).x - startX) >= 90);
        assert.ok(moves.every(({ x, y, allowFlushEdge }) => x >= 12 && x <= 800 - 476 - 12 && y === 45 && !allowFlushEdge));
    }

    const paused = companionAt(100);
    await paused.pet.startDesktopRoam();
    await tick();
    const pausedFrame = frames.values().next().value;
    const count = paused.moves.length;
    paused.pet.pauseAnimations();
    assert.equal(paused.pet.edgeState, "none");
    assert.equal(frames.size, 0);
    await pausedFrame(clock + 32);
    assert.equal(paused.moves.length, count);

    const edge = companionAt(100);
    await edge.pet.startDesktopRoam();
    const roamFrame = frames.values().next().value;
    const startEdge = edge.pet.startEdgeWalk("left");
    assert.equal(frames.size, 0);
    await roamFrame(clock + 32);
    await startEdge;
    assert.equal(edge.pet.edgeSide, "left");
    assert.ok(edge.moves.length > 0 && edge.moves.every((move) => move.allowFlushEdge));
    edge.pet.pauseAnimations();

    const disabled = companionAt(100);
    disabled.pet.config.pet_roam_enabled = false;
    await disabled.pet.startDesktopRoam();
    assert.equal(disabled.pet.edgeState, "none");
    disabled.pet.config.pet_roam_enabled = true;
    motion.matches = true;
    await disabled.pet.startDesktopRoam();
    assert.equal(disabled.pet.edgeState, "none");
    assert.equal(disabled.moves.length, 0);
    assert.equal(frames.size, 0);
})().catch((error) => { console.error(error); process.exitCode = 1; });
"""
    result = subprocess.run([node, "-e", script, str(companion)], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
