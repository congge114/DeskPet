from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def run_node(source):
    result = subprocess.run(["node", "-e", source], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr or result.stdout


def test_procedural_sounds():
    run_node("""
        const assert = require("node:assert/strict");
        const sound = require("./static/pet-sound.js");
        const names = ["click", "pat", "pat_combo", "todo_done", "pomodoro_done",
            "reminder", "toy_throw", "toy_catch", "level_up"];
        assert.deepEqual(sound.listSounds().sort(), names.sort());
        assert.deepEqual(sound.getSettings(), { enabled: false, volume: .35 });
        sound.setEnabled(true);
        assert.equal(sound.play("click"), false);
        global.AudioContext = class {
            constructor() { throw new Error("blocked"); }
        };
        assert.equal(sound.play("click"), false);

        let created = 0;
        let resumed = 0;
        const starts = [];
        const stops = [];
        const gains = [];
        const param = {
            setValueAtTime() {},
            exponentialRampToValueAtTime() {},
            linearRampToValueAtTime() {},
        };
        global.AudioContext = class {
            constructor() {
                created++;
                this.state = "suspended";
                this.currentTime = 2;
                this.destination = {};
            }
            resume() {
                resumed++;
                this.state = "running";
                return Promise.resolve();
            }
            createOscillator() {
                return {
                    frequency: param, connect() {}, disconnect() {},
                    start(at) { starts.push(at); },
                    stop(at) { stops.push(at); this.onended(); },
                };
            }
            createGain() {
                return {
                    gain: { ...param, exponentialRampToValueAtTime(value) { gains.push(value); } },
                    connect() {}, disconnect() {},
                };
            }
        };

        sound.setEnabled(false);
        assert.equal(sound.play("click"), false);
        assert.equal(created, 0);
        sound.setEnabled(true);
        for (const name of names) {
            const first = starts.length;
            assert.equal(sound.play(name), true, name);
            assert.ok(starts.length > first, name);
            assert.ok(stops.slice(first).every((end, index) =>
                end > starts[first + index] && end <= 2.45), name);
        }
        assert.equal(created, 1);
        assert.equal(resumed, 1);
        assert.equal(sound.play("unknown"), false);
        sound.setVolume(4);
        assert.equal(sound.getSettings().volume, 1);
        sound.setVolume(-1);
        assert.equal(sound.getSettings().volume, 0);
        sound.setEnabled(false);
        assert.equal(sound.play("click"), false);
        const firstGain = gains.length;
        assert.equal(sound.play("click", { force: true }), true);
        assert.equal(gains[firstGain], .24 * .2);
    """)


CANVAS_MOCK = """
    const assert = require("node:assert/strict");
    const fx = require("./static/pet-fx.js");
    const noop = () => {};
    let fills = 0;
    const alphaStack = [];
    const ctx = new Proxy({
        globalAlpha: 1,
        save() { alphaStack.push(this.globalAlpha); },
        restore() {
            assert.ok(alphaStack.length);
            this.globalAlpha = alphaStack.pop();
        },
        fill() { fills++; },
        createRadialGradient() { return { addColorStop: noop }; },
    }, { get: (target, key) => target[key] ?? noop });
"""


def test_accessory_and_toy_drawers():
    run_node(CANVAS_MOCK + """
        const accessories = ["sprout", "bow", "headphones", "crown", "sunglasses",
            "halo", "scarf", "moon_charm"];
        const toys = ["coffee_bean", "banana", "yarn_ball", "star_ball"];
        assert.deepEqual(fx.listAccessories(), accessories.sort());
        assert.deepEqual(fx.TOY_KINDS, toys);
        const face = { headTop: { x: 100, y: 60 }, mouth: { x: 100, y: 100 }, eyeSpan: 45 };
        for (const reducedMotion of [false, true]) {
            const env = { t: .83, fade: .7, reducedMotion, face };
            for (const id of accessories) {
                assert.equal(fx.hasAccessory(id), true);
                const before = fills;
                fx.drawAccessory(ctx, id, env);
                assert.ok(fills > before || id === "halo", id);
                assert.equal(ctx.globalAlpha, 1);
                assert.equal(alphaStack.length, 0);
            }
            for (const id of toys) {
                const before = fills;
                fx.drawToy(ctx, id, 100, 100, 32, .61, env);
                assert.ok(fills > before, id);
                assert.equal(ctx.globalAlpha, 1);
                assert.equal(alphaStack.length, 0);
            }
        }
        let seen;
        fx.registerAccessory("probe", (ctx, env) => { seen = [ctx.globalAlpha, env.t]; });
        fx.drawAccessory(ctx, "probe", { face, fade: .4, t: 1, reducedMotion: true });
        assert.deepEqual(seen, [.4, 0]);
    """)


def test_accessory_and_toy_animation_cadence():
    run_node(CANVAS_MOCK + """
        global.Image = class {
            set src(url) { this.onload(); }
        };
        const { PetCanvasAnimator, FRAME_MS, IDLE_FRAME_MS } = require("./static/pet-animator.js");
        const animator = new PetCanvasAnimator({ clientWidth: 320, clientHeight: 320, getContext: () => ctx });
        for (let i = 0; i < 120; i++) animator.advance(1 / 60);
        assert.equal(animator.isCalmState(), true);

        let accessoriesDrawn = 0;
        const drawAccessory = fx.drawAccessory;
        fx.drawAccessory = (...args) => {
            assert.equal(args[1], "crown");
            accessoriesDrawn++;
            drawAccessory(...args);
        };
        animator.setState({ accessory: "crown" });
        assert.ok(accessoriesDrawn > 0);
        assert.equal(animator.isCalmState(), true);
        assert.equal(animator.targetFrameMs(), IDLE_FRAME_MS);

        let toysDrawn = 0;
        const drawToy = fx.drawToy;
        fx.drawToy = (...args) => {
            assert.equal(args[1], "banana");
            assert.ok(args.slice(2, 6).every(Number.isFinite));
            toysDrawn++;
            drawToy(...args);
        };
        assert.equal(animator.launchToy("banana"), true);
        assert.equal(animator.isCalmState(), false);
        assert.equal(animator.targetFrameMs(), FRAME_MS);
        let catchBursts = 0;
        const spawnSparks = animator.spawnSparks.bind(animator);
        animator.spawnSparks = (colors, count) => {
            assert.equal(count, 6);
            catchBursts++;
            spawnSparks(colors, count);
        };
        for (let i = 0; i < 120; i++) {
            animator.advance(1 / 60);
            animator.draw();
        }
        assert.ok(toysDrawn > 100);
        assert.equal(catchBursts, 1);
        assert.equal(animator.toy, null);
        assert.equal(animator.isCalmState(), true);
        assert.equal(animator.targetFrameMs(), IDLE_FRAME_MS);

        fx.drawToy = drawToy;
        assert.equal(animator.launchToy("unknown"), true);
        assert.equal(animator.toy.kind, "star_ball");
        animator.setReducedMotion(true);
        assert.equal(animator.toy, null);
        assert.equal(animator.launchToy(), false);
        animator.setReducedMotion(false);
        assert.equal(animator.launchToy(), true);
        animator.pause();
        assert.equal(animator.toy, null);
        assert.equal(animator.launchToy(), false);
    """)
