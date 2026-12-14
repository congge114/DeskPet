from __future__ import annotations

import json
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _run_node(script: str) -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    with TemporaryDirectory() as work:
        proc = subprocess.run(
            [node, "-e", script.replace("./static/", (ROOT / "static").as_posix() + "/")],
            cwd=work,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip())


def test_deskpet_animator_adaptive_idle_sleep_and_active_fps() -> None:
    script = r"""
const assert = require("node:assert/strict");
global.Image = class FakeImage {
    set src(url) {
        this.url = url;
        this.naturalWidth = this.naturalHeight = 384;
        this.onload?.();
    }
};
global.requestAnimationFrame = () => 1;
global.cancelAnimationFrame = () => {};

require("./static/pet-motions.js");
require("./static/pet-fx.js");
require("./static/pet-art.js");
require("./static/pet-catalog.js");
const api = require("./static/pet-animator.js");

let drawCount = 0;
const noop = () => {};
const ctx = new Proxy({
    drawImage() {},
    createLinearGradient: () => ({ addColorStop: noop }),
    createRadialGradient: () => ({ addColorStop: noop }),
    measureText: () => ({ width: 20 }),
}, { get: (target, name) => target[name] ?? noop });
const offscreen = () => ({ width: 0, height: 0, getContext: () => ctx });
const canvas = {
    clientWidth: 176, clientHeight: 198, width: 0, height: 0,
    ownerDocument: { createElement: offscreen },
    getContext: () => ctx,
};

const anim = new api.PetCanvasAnimator(canvas, {
    active: true,
    characterId: "codex",
    mood: "idle",
    reducedMotion: false,
});
const origDraw = anim.draw.bind(anim);
anim.draw = () => { drawCount++; origDraw(); };

let now = 1000;
function drive(durationMs, stepMs) {
    const startDraw = drawCount;
    const startTime = anim.time;
    const steps = Math.round(durationMs / stepMs);
    for (let i = 0; i < steps; i++) {
        now += stepMs;
        anim.onFrame(now);
    }
    return { draws: drawCount - startDraw, elapsedSec: anim.time - startTime };
}

// 1. Calm steady-state idle on 60Hz and 120Hz.
drive(600, 1000 / 60);
assert.equal(anim.isCalmState(), true);
const idle60Hz = drive(1000, 1000 / 60);
const idle120Hz = drive(1000, 1000 / 120);

// 2. Sleeping poses (s_asleep, s_sleepy, s_nap) and clinging-idle / clinging-sleep throttle smoothly to ~28 FPS.
anim.setState({ pose: "s_asleep" });
drive(1000, 1000 / 60);
assert.equal(anim.isCalmState(), true);
const asleepIdle = drive(1000, 1000 / 60);

anim.setState({ pose: "s_sleepy" });
drive(1000, 1000 / 60);
assert.equal(anim.isCalmState(), true);
const sleepyIdle = drive(1000, 1000 / 60);

anim.setState({ pose: "edge_right", edgeSide: "right", edgeMood: "sleep" });
drive(1000, 1000 / 60);
assert.equal(anim.isCalmState(), true);
const edgeSleepIdle = drive(1000, 1000 / 60);

// 3. Instant zero-lag wakeup from calm sleep/idle on very next 60Hz frame.
let guard = 0;
const beforeAlign = drawCount;
while (drawCount === beforeAlign && guard++ < 10) {
    now += 1000 / 60;
    anim.onFrame(now);
}
anim.setState({ pose: "dragging", edgeSide: null, edgeMood: null });
assert.equal(anim.isCalmState(), false);
now += 1000 / 60;
const beforeDragWake = drawCount;
anim.onFrame(now);
const dragWakeDraws = drawCount - beforeDragWake;
const dragActive = drive(1000, 1000 / 60);

// 4. Active states stay at 60 FPS (walk, pat, bored, edge wave/peek, clickFeedback, hovering).
anim.setState({ pose: "walk", walkFacing: "right" });
const walkActive = drive(1000, 1000 / 60);

anim.setState({ pose: "pat", patCombo: 2 });
drive(500, 1000 / 60);
const patActive = drive(1000, 1000 / 60);

anim.setState({ pose: "edge_right_peek", edgeSide: "right", edgeMood: "wave" });
drive(500, 1000 / 60);
const edgePeekActive = drive(1000, 1000 / 60);

anim.setState({ pose: "idle", edgeSide: null, edgeMood: null });
drive(900, 1000 / 60);
assert.equal(anim.isCalmState(), true);
const beforeHoverAlign = drawCount;
guard = 0;
while (drawCount === beforeHoverAlign && guard++ < 10) {
    now += 1000 / 60;
    anim.onFrame(now);
}
anim.setHover(true);
assert.equal(anim.isCalmState(), false);
now += 1000 / 60;
const beforeHoverWake = drawCount;
anim.onFrame(now);
const hoverWakeDraws = drawCount - beforeHoverWake;

anim.setHover(false);
drive(1200, 1000 / 60);
anim.spawnDust(0);
const beforeFX = drawCount;
anim.onFrame(now += 1000 / 60);
assert.equal(drawCount, beforeFX + 1);
assert.equal(anim.targetFrameMs(), api.FRAME_MS);
const beforeJump = anim.time;
anim.onFrame(now += 60000);
assert.ok(anim.time - beforeJump <= .050001);
const beforeBurst = drawCount;
for (let i = 0; i < 120; i++) {
    anim.setDragVelocity(i + 10, 0);
    anim.onFrame(now += 1000 / 120);
}
assert.ok(drawCount - beforeBurst <= 61 && drawCount - beforeBurst >= 58, String(drawCount - beforeBurst));

// 5. Pause & reduced-motion intact.
anim.pause();
const pausedActive = anim.active;
const pausedFrame = anim.frame;
anim.resume();
anim.setReducedMotion(true);
const reducedFrame = anim.frame;
anim.destroy();
delete global.requestAnimationFrame;
delete global.cancelAnimationFrame;
const minimal = new api.PetCanvasAnimator(canvas, {active: true, characterId: "codex"});
minimal.pause();
minimal.resume();
minimal.destroy();

console.log(JSON.stringify({
    idle60Hz, idle120Hz, asleepIdle, sleepyIdle, edgeSleepIdle,
    dragWakeDraws, hoverWakeDraws,
    dragActive, walkActive, patActive, edgePeekActive,
    pausedActive, pausedFrame, reducedFrame,
}));
"""
    res = _run_node(script)
    for key in ("idle60Hz", "idle120Hz", "asleepIdle", "sleepyIdle", "edgeSleepIdle"):
        assert 24 <= res[key]["draws"] <= 30, f"{key} drew {res[key]['draws']} frames"
        assert abs(res[key]["elapsedSec"] - 1.0) < 0.06, f"{key} dt drifted: {res[key]['elapsedSec']}"
    assert res["dragWakeDraws"] == 1
    assert res["hoverWakeDraws"] == 1
    for key in ("dragActive", "walkActive", "patActive", "edgePeekActive"):
        assert 58 <= res[key]["draws"] <= 61, f"{key} drew {res[key]['draws']} frames"
    assert res["pausedActive"] is False and res["pausedFrame"] is None
    assert res["reducedFrame"] is None


def test_deskpet_behavior_interval_pauses_when_hidden_and_preserves_edge_cling() -> None:
    script = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

let registered = null;
const intervals = new Map();
let nextIntervalId = 1;
const docListeners = new Map();
const winListeners = new Map();
const doc = {
    hidden: false,
    addEventListener(type, fn) {
        if (!docListeners.has(type)) docListeners.set(type, new Set());
        docListeners.get(type).add(fn);
    },
    removeEventListener(type, fn) { docListeners.get(type)?.delete(fn); },
    dispatch(type) { for (const fn of [...(docListeners.get(type) ?? [])]) fn({ type }); },
    body: { classList: { toggle() {} }, style: { setProperty() {} } },
    documentElement: { dataset: {}, toggleAttribute() {} },
};
const win = {
    innerWidth: 1200,
    innerHeight: 800,
    addEventListener(type, fn) {
        if (!winListeners.has(type)) winListeners.set(type, new Set());
        winListeners.get(type).add(fn);
    },
    removeEventListener(type, fn) { winListeners.get(type)?.delete(fn); },
    dispatch(type, detail) { for (const fn of [...(winListeners.get(type) ?? [])]) fn({ type, detail }); },
    matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
    DeskPetArt: require("./static/pet-art.js"),
    DeskPetBehavior: require("./static/pet-behavior.js"),
};

const ctx = vm.createContext({
    window: win,
    globalThis: win,
    document: doc,
    location: { href: "http://127.0.0.1/", protocol: "http:" },
    matchMedia: win.matchMedia,
    Alpine: { data(name, factory) { if (name === "deskPetCompanion") registered = factory; } },
    setInterval(fn, ms) {
        const id = nextIntervalId++;
        intervals.set(id, { fn, ms });
        return id;
    },
    clearInterval(id) { intervals.delete(id); },
    setTimeout: () => 1,
    clearTimeout() {},
    requestAnimationFrame: () => 1,
    cancelAnimationFrame() {},
    fetch: async () => ({ ok: true, json: async () => ({}) }),
    URL,
    CustomEvent: class {},
    console,
});
vm.runInContext(fs.readFileSync("./static/companion.js", "utf8"), ctx);
doc.dispatch("alpine:init");
const vmObj = registered();
vmObj.$watch = () => {};
vmObj.$nextTick = () => {};
vmObj.$refs = {};
vmObj.$root = { querySelector: () => null };
vmObj.loadInitialState = () => Promise.resolve();
vmObj.config = { companion_mode: "pet", pet_character: "codex", pet_edge_cling_enabled: true };

let tickCount = 0;
const origTick = vmObj.tickBehavior.bind(vmObj);
vmObj.tickBehavior = () => { tickCount++; return origTick(); };

// 1. init() starts exactly one 15000ms behaviorInterval when visible.
vmObj.init();
const activeAfterInit = intervals.size;
const intervalMs = [...intervals.values()][0]?.ms ?? null;
assert.equal(activeAfterInit, 1);
assert.equal(intervalMs, 15000);

// Set up clinging state to confirm edge-cling preservation across desktop switches.
vmObj.desktopMode = true;
vmObj.companionVisible = true;
vmObj.edgeState = "clinging";
vmObj.edgeSide = "right";

// 2. Desktop switch -> document.hidden = true: behaviorInterval stops cleanly AND edge-cling stays intact!
doc.hidden = true;
doc.dispatch("visibilitychange");
const activeWhileHidden = intervals.size;
const edgeWhileHidden = { edgeState: vmObj.edgeState, edgeSide: vmObj.edgeSide };

// 3. Return to visible -> document.hidden = false: immediate tickBehavior + single interval restarted, edge-cling preserved!
const ticksBeforeResume = tickCount;
doc.hidden = false;
doc.dispatch("visibilitychange");
const ticksOnResume = tickCount - ticksBeforeResume;
const activeAfterResume = intervals.size;
const edgeAfterResume = { edgeState: vmObj.edgeState, edgeSide: vmObj.edgeSide };

// Repeated visibility syncs must NOT create duplicate timers!
vmObj.syncAnimationVisibility();
vmObj.syncAnimationVisibility();
const activeAfterRepeatedSync = intervals.size;

for (let i = 0; i < 500; i++) {
    doc.hidden = !doc.hidden;
    doc.dispatch("visibilitychange");
    assert.equal(intervals.size, doc.hidden ? 0 : 1);
    assert.equal(vmObj.edgeSide, "right");
}
// 4. Hide companion to tray -> stops behaviorInterval AND resets edge-cling.
win.dispatch("deskpet:companion-hidden");
const activeAfterTrayHide = intervals.size;
const edgeAfterTrayHide = { edgeState: vmObj.edgeState, edgeSide: vmObj.edgeSide };

// Show again -> restarts single interval.
vmObj.companionVisible = true;
vmObj.syncAnimationVisibility();
const activeAfterTrayShow = intervals.size;

// 5. Switching companion_mode to "off" stops behaviorInterval cleanly.
vmObj.applyConfig({ companion_mode: "off" });
const activeWhenOff = intervals.size;
vmObj.applyConfig({ companion_mode: "pet" });
const activeAfterBackToPet = intervals.size;

// 6. destroy() clears interval and subsequent visibilitychange does not restart it.
vmObj.destroy();
const activeAfterDestroy = intervals.size;
doc.dispatch("visibilitychange");
const activeAfterPostDestroyVisibility = intervals.size;
delete ctx.requestAnimationFrame;
delete ctx.cancelAnimationFrame;
delete ctx.setInterval;
delete ctx.clearInterval;
const minimal = registered();
for (const key of ["$watch", "$nextTick", "$refs", "$root", "loadInitialState", "config"]) minimal[key] = vmObj[key];
minimal.init();
doc.hidden = true;
doc.dispatch("visibilitychange");
minimal.destroy();

console.log(JSON.stringify({
    activeAfterInit, intervalMs,
    activeWhileHidden, edgeWhileHidden,
    ticksOnResume, activeAfterResume, edgeAfterResume,
    activeAfterRepeatedSync,
    activeAfterTrayHide, edgeAfterTrayHide,
    activeAfterTrayShow,
    activeWhenOff, activeAfterBackToPet,
    activeAfterDestroy, activeAfterPostDestroyVisibility,
}));
"""
    res = _run_node(script)
    assert res["activeAfterInit"] == 1 and res["intervalMs"] == 15000
    assert res["activeWhileHidden"] == 0
    assert res["edgeWhileHidden"] == {"edgeState": "clinging", "edgeSide": "right"}
    assert res["ticksOnResume"] == 1
    assert res["activeAfterResume"] == 1
    assert res["edgeAfterResume"] == {"edgeState": "clinging", "edgeSide": "right"}
    assert res["activeAfterRepeatedSync"] == 1
    assert res["activeAfterTrayHide"] == 0
    assert res["edgeAfterTrayHide"] == {"edgeState": "none", "edgeSide": None}
    assert res["activeAfterTrayShow"] == 1
    assert res["activeWhenOff"] == 0
    assert res["activeAfterBackToPet"] == 1
    assert res["activeAfterDestroy"] == 0
    assert res["activeAfterPostDestroyVisibility"] == 0


def test_animator_caches_tinted_sprites_and_reuses_snapshot_canvas() -> None:
    script = r"""
const assert = require("node:assert/strict");
global.Image = class FakeImage {
    set src(url) {
        this.url = url;
        this.naturalWidth = this.naturalHeight = 384;
        this.onload?.();
    }
};
global.requestAnimationFrame = () => 1;
global.cancelAnimationFrame = () => {};

require("./static/pet-motions.js");
require("./static/pet-fx.js");
const art = require("./static/pet-art.js");
require("./static/pet-catalog.js");
const api = require("./static/pet-animator.js");

let mainFilterWrites = 0;
let offscreenFilterWrites = 0;
let createdCanvases = 0;
const noop = () => {};
function makeCtx(isMain) {
    let filterVal = "none";
    const base = {
        get filter() { return filterVal; },
        set filter(v) {
            filterVal = v;
            if (v && v !== "none") {
                if (isMain) mainFilterWrites++;
                else offscreenFilterWrites++;
            }
        },
        drawImage() {},
        createLinearGradient: () => ({ addColorStop: noop }),
        createRadialGradient: () => ({ addColorStop: noop }),
        measureText: () => ({ width: 20 }),
    };
    return new Proxy(base, {
        get: (target, name) => (name in target ? target[name] : noop),
        has: (target, name) => name in target,
    });
}
const mainCtx = makeCtx(true);
const ownerDocument = {
    createElement() {
        createdCanvases++;
        const c = makeCtx(false);
        return { width: 0, height: 0, getContext: () => c };
    },
};
const canvas = {
    clientWidth: 168, clientHeight: 184, width: 0, height: 0,
    ownerDocument,
    getContext: () => mainCtx,
};

const anim = new api.PetCanvasAnimator(canvas, {
    active: true,
    characterId: "codex",
    mood: "idle",
    reducedMotion: false,
});

// Pick a pose that has visual.tint (e.g. cold or sleepy or s_asleep).
const tintedPose = Object.keys(art.PET_MOTIONS).find(
    (id) => Boolean(art.getActionVisual?.(id)?.tint)
);
assert.ok(tintedPose, "expected at least one tinted pose");

// Rapidly switch poses 20 times mid-transition to verify snapshotCanvas reuse.
let now = 1000;
const poses = ["full", "pass", "pat", "hum", "thinking", "sleepy", "angry", "bored"];
for (let i = 0; i < 20; i++) {
    anim.setState({ pose: poses[i % poses.length] });
    now += 32;
    anim.onFrame(now);
}
const canvasesAfterRapidClicks = createdCanvases;

// Settle onto a tinted pose and render 30 steady-state frames.
anim.setState({ pose: tintedPose });
for (let i = 0; i < 30; i++) {
    now += 20;
    anim.onFrame(now);
}
const filterWritesBeforeSteady = { main: mainFilterWrites, off: offscreenFilterWrites };
for (let i = 0; i < 30; i++) {
    now += 20;
    anim.onFrame(now);
}
const filterWritesDuringSteady = {
    main: mainFilterWrites - filterWritesBeforeSteady.main,
    off: offscreenFilterWrites - filterWritesBeforeSteady.off,
};

console.log(JSON.stringify({
    tintedPose,
    canvasesAfterRapidClicks,
    offscreenFilterWrites,
    filterWritesDuringSteady,
}));
"""
    res = _run_node(script)
    assert res["offscreenFilterWrites"] >= 1
    assert res["filterWritesDuringSteady"] == {"main": 0, "off": 0}
    # blendCanvas + snapshotCanvas (+ feedbackCanvas if blink/feedback) + small number of tinted caches, never 20+.
    assert res["canvasesAfterRapidClicks"] <= 10


def test_settings_preview_avoids_double_sync_and_backdrop_blur() -> None:
    settings_js = (ROOT / "static/settings.js").read_text(encoding="utf-8")
    settings_css = (ROOT / "static/settings.css").read_text(encoding="utf-8")
    assert '$watch("previewPose"' not in settings_js
    assert "visibilitychange" in settings_js
    assert "syncPreviewActivity" in settings_js
    assert ".preview-card" in settings_css
    assert "backdrop-filter: none" in settings_css


def test_frontend_offline_and_color_key_safe() -> None:
    for rel in ("static/pet-animator.js", "static/companion.js", "static/settings.js", "static/settings.css"):
        content = (ROOT / rel).read_text(encoding="utf-8")
        assert not re.search(r"#(?:ff0000|f00)\b|rgba?\(\s*255[\s,]+0[\s,]+0\b", content, re.IGNORECASE)
        assert "cdn.jsdelivr.net" not in content
        assert "unpkg.com" not in content
        assert "cdnjs.cloudflare.com" not in content


def test_settings_preview_all_poses_keep_animating() -> None:
    result = _run_node(r"""
const assert = require("node:assert/strict");
const noop = () => {};
global.Image = class {
    set src(url) {
        this.url = url;
        this.naturalWidth = this.naturalHeight = 384;
        this.onload();
    }
};
const fx = require("./static/pet-fx.js");
const art = require("./static/pet-art.js");
require("./static/pet-catalog.js");
const { PetCanvasAnimator } = require("./static/pet-animator.js");
let animator, settings, resize, seq = 0, now = 1000;
const pending = new Map();
global.requestAnimationFrame = fn => { pending.set(++seq, fn); return seq; };
global.cancelAnimationFrame = id => pending.delete(id);
global.ResizeObserver = class {
    constructor(fn) { resize = fn; }
    observe() {}
    disconnect() {}
};
function tick(dt) {
    assert.equal(pending.size, 1, settings.previewPose);
    const [id, fn] = pending.entries().next().value;
    pending.delete(id);
    fn(now += dt);
}
let invalid, images = 0, geometry = [];
function check(name, args) {
    if (args.some(v => typeof v === "number" && !Number.isFinite(v))
        || (name === "ellipse" && (args[2] < 0 || args[3] < 0))
        || (name === "arc" && args[2] < 0)) invalid = String(name);
}
function context(main) {
    return new Proxy({globalAlpha: 1, filter: "none"}, {
        set(obj, key, value) { check(key, [value]); obj[key] = value; return true; },
        get(obj, key) {
            return obj[key] ?? ((...args) => {
                check(key, args);
                if (key === "measureText") return {width: 20};
                if (String(key).endsWith("Gradient")) return {addColorStop: noop};
                if (!main) return;
                if (key === "drawImage") { images++; geometry.push(...args.slice(5)); }
                if (["translate", "rotate", "scale", "transform"].includes(key) && !images)
                    geometry.push(...args);
            });
        },
    });
}
const ctx = context(true);
const canvas = {
    clientWidth: 0, clientHeight: 0, getContext: () => ctx,
    ownerDocument: { createElement() {
        const off = context(false);
        return {getContext: () => off};
    }},
};
global.window = global;
global.addEventListener = global.removeEventListener = noop;
global.matchMedia = query => ({matches: query.includes("reduced-motion"),
    addEventListener: noop, removeEventListener: noop});
global.localStorage = {getItem: () => null, setItem: noop};
global.document = {hidden: false, documentElement: {dataset: {}},
    addEventListener(type, fn) { if (type === "alpine:init") fn(); }, removeEventListener: noop};
global.DeskPetArt = art;
global.DeskPetAnimator = {PetCanvasAnimator: class extends PetCanvasAnimator {
    constructor(...args) { super(...args); animator = this; }
}};
global.Alpine = {data(name, factory) { settings = factory(); }};
require("./static/settings.js");
Object.assign(settings, {$refs: {previewCanvas: canvas}, $watch: noop,
    $nextTick: fn => fn(), refreshDesktop: noop, loadInitial: noop});
settings.init();
assert.equal(pending.size, 0);
canvas.clientWidth = 168;
canvas.clientHeight = 184;
resize([{contentRect: {width: 168, height: 184}}]);
assert.ok(images > 0);
settings.config.pet_accessory_visible = true;
const accessories = fx.listAccessories();
const counts = {};
for (const id of ["codex", "gemini", "claude"]) {
    settings.config.pet_character = id;
    const poses = [...settings.moodPresets, ...settings.signatureActions,
        ...settings.sharedActions, ...settings.stateActions];
    counts[id] = poses.length;
    for (const [index, {id: pose}] of poses.entries()) {
        settings.companionState.bonds[id] = {equipped_accessory: accessories[index % accessories.length]};
        settings.selectPreviewPose(pose);
        assert.equal(animator.state.characterId, id);
        assert.equal(animator.state.pose, pose);
        assert.equal(animator.poseTime, 0);
        const samples = new Set();
        for (let i = 0; i < 60; i++) {
            images = 0;
            geometry = [];
            tick(1000 / 60 + (i % 2 ? -2 : 2));
            assert.ok(images > 0, id + "/" + pose + " frame " + i);
            assert.equal(invalid, undefined, pose + " " + invalid);
            for (const {value, velocity} of Object.values(animator.rig))
                assert.ok(Number.isFinite(value) && Number.isFinite(velocity), pose);
            if (i >= 30) samples.add(geometry.map(x => x.toFixed(4)).join(","));
        }
        assert.ok(samples.size > 1, pose);
        assert.ok(Math.abs(animator.poseTime - 1) < .01, pose);
    }
}
settings.setTab("appearance");
assert.equal(pending.size, 0);
assert.equal(animator.reducedMotion, true);
settings.setTab("characters");
settings.selectPreviewPose("idle");
tick(1000 / 60);
assert.equal(pending.size, 1);
settings.destroy();
assert.equal(pending.size, 0);
console.log(JSON.stringify(counts));
""")
    assert min(result.values()) >= 90
