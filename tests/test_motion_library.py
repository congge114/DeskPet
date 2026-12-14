from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def run_node(script: str) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    proc = subprocess.run(
        [node, "-e", script], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr


def test_motion_curves_and_registry() -> None:
    run_node(r"""
    const assert = require('node:assert/strict');
    const motion = require('./static/pet-motions.js');
    const { curves, defineMotion, evaluateMotion } = motion;
    const close = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-10, actual);

    close(curves.sin(2, Math.PI, Math.PI / 2)(0), 2);
    close(curves.absSin(2, Math.PI)(1.5), 2);
    assert.equal(curves.posSin(2, Math.PI)(1.5), 0);
    const hop = curves.hop([{ start: 1, end: 2, rise: .4 }], 3);
    close(hop(1.5), -.4);
    close(hop(4.5), -.4);
    assert.equal(hop(2), 0);
    const points = [[2, 6], [0, 2], [1, 4]];
    const linear = curves.keys(points, { ease: 'linear' });
    assert.equal(linear(.5), 3);
    assert.equal(linear(-1), 2);
    assert.equal(linear(3), 6);
    const step = curves.keys(points, { ease: 'step', loop: 3 });
    assert.equal(step(3.9), 2);
    assert.equal(step(4), 4);
    close(curves.keys(points)(.25), 2.3125);
    close(curves.decay(2, Math.PI, 3, 2)(2.5), 2 * Math.exp(-1.5));
    const noise = curves.noise(.8, 3, 42);
    const secondNoise = curves.noise(.8, 3, 42);
    for (let i = -30; i < 100; i++) {
        const t = i / 8;
        assert.equal(noise(t), secondNoise(t));
        assert.ok(Math.abs(noise(t)) <= .8);
    }
    const combined = curves.delay(curves.mul(curves.sum(curves.constant(2), 3), 2), .5);
    assert.equal(combined(.4), 0);
    assert.equal(combined(1), 10);

    const channels = { offsetY: curves.sin(1, Math.PI), offsetX: NaN, alpha: 3, squash: 2 };
    const colors = ['#F7B9D0'];
    const events = [{ every: .5, offset: .25, type: 'sparks', colors }];
    assert.throws(() => defineMotion('Bad id', { channels }), Error);
    assert.throws(() => defineMotion('walk', { channels }, { override: true }), Error);
    assert.throws(() => defineMotion('bad_channel', { channels: { fake: 1 } }), Error);
    assert.throws(() => defineMotion('bad_interval', { channels, events: [{ every: 0, type: 'dust' }] }), Error);
    defineMotion('test-motion', { channels, events, flying: true });
    assert.throws(() => defineMotion('test-motion', { channels }), Error);
    channels.alpha = 0;
    events[0].every = 3;
    colors[0] = 'changed';
    const result = evaluateMotion('test-motion', .75, .7);
    assert.deepEqual(result.targets, { offsetY: Math.sin(Math.PI * .75), offsetX: 0, alpha: 1, squash: .35 });
    assert.deepEqual(result.events, [{ every: .5, offset: .25, type: 'sparks', colors: ['#F7B9D0'] }]);
    assert.ok(Object.isFrozen(result.events[0]) && Object.isFrozen(result.events[0].colors));
    assert.equal(result.flying, true);
    assert.ok(motion.isFlying('test-motion'));
    assert.deepEqual(evaluateMotion('test-motion', .75).events, []);
    assert.deepEqual(evaluateMotion('test-motion', .24, .1).events, []);
    assert.equal(evaluateMotion('unknown', 1), null);
    assert.equal(motion.hasMotion('walk'), false);
    defineMotion('test-motion', { channels: { alpha: Infinity } }, { override: true });
    defineMotion('aaa', { channels: { alpha: -2 } });
    assert.deepEqual(motion.listMotions(), ['aaa', 'test-motion']);
    assert.deepEqual(evaluateMotion('test-motion', 1).targets, { alpha: 1 });
    assert.deepEqual(evaluateMotion('aaa', 1).targets, { alpha: 0 });
    """)


def test_fx_drawers_and_action_animator() -> None:
    run_node(r"""
    const assert = require('node:assert/strict');
    const art = require('./static/pet-art.js');
    const motion = require('./static/pet-motions.js');
    const fx = require('./static/pet-fx.js');
    const anim = require('./static/pet-animator.js');
    const noop = () => {};
    const draws = [];
    const alphaStack = [];
    const record = (kind) => (...args) => draws.push([kind, ctx.globalAlpha, ...args]);
    const ctx = {
        globalAlpha: 1, setTransform: noop, clearRect: noop,
        save() { alphaStack.push(this.globalAlpha); },
        restore() { this.globalAlpha = alphaStack.pop(); },
        translate: noop, rotate: noop, scale: noop, transform: noop,
        beginPath: noop, closePath: noop, ellipse: noop, arc: noop,
        fill: record('fill'), stroke: record('stroke'), drawImage: record('image'),
        createRadialGradient: () => ({ addColorStop: noop }),
        createLinearGradient: () => ({ addColorStop: noop }),
        fillRect: noop, fillText: record('text'), moveTo: noop, lineTo: noop,
        measureText: () => ({ width: 10 }), rect: noop,
        quadraticCurveTo: noop, bezierCurveTo: noop, setLineDash: noop,
    };
    const env = {
        w: 176, size: 100, center: 88, starY: 64, floor: 162, mouth: { x: 89, y: 90 },
        t: .2, time: 4, fade: .5, reducedMotion: false, accent: '#E2CDF8', drawGhost: record('ghost'),
    };
    const face = {
        leftEye: { x: 76, y: 67 }, rightEye: { x: 100, y: 69 },
        mouth: env.mouth, center: { x: 88, y: 75 }, forehead: { x: 88, y: 51 },
        headTop: { x: 89, y: 35 }, leftCheek: { x: 73, y: 82 }, rightCheek: { x: 103, y: 84 },
        eyeSpan: 24, angle: .08, flipSign: -1, skin: '#FFF0D2',
    };
    assert.ok(fx.listFx().length >= 33);
    assert.equal(fx.listFaces().length, 16);
    assert.ok(fx.listProps().includes('bulb') && fx.listProps().includes('heartBig'));
    assert.deepEqual(fx.anchorPoint('hand', { ...env, dx: 2, dy: .1 }), { x: 164, y: 88 });
    for (const reducedMotion of [false, true]) {
        for (const type of fx.listFx()) {
            draws.length = 0;
            ctx.globalAlpha = .8;
            const spec = { type, id: 'heartBig' };
            assert.doesNotThrow(() => fx.drawFx(ctx, spec, { ...env, reducedMotion }));
            assert.ok(draws.length > 0, type);
            assert.ok(draws.every(([, alpha]) => alpha === .4), type);
            assert.equal(ctx.globalAlpha, .8);
            assert.equal(alphaStack.length, 0);
            if (type === 'afterimage') assert.equal(draws.length, 2);
        }
        for (const id of fx.listFaces()) {
            for (const eyeSpan of [face.eyeSpan, 0]) {
                draws.length = 0;
                const label = id + ' / eyeSpan=' + eyeSpan + ' / reducedMotion=' + reducedMotion;
                assert.doesNotThrow(() => fx.drawFace(ctx, id, { ...env, reducedMotion, face: { ...face, eyeSpan } }), label);
                assert.ok(draws.length > 0, label);
                assert.ok(draws.every(([, alpha]) => alpha === .4), label);
                assert.equal(ctx.globalAlpha, .8);
                assert.equal(alphaStack.length, 0);
            }
        }
    }
    draws.length = 0;
    assert.doesNotThrow(() => fx.drawFace(ctx, 'sparkle_blush', env));
    assert.equal(draws.length, 0);
    fx.drawFx(ctx, { type: 'rain', count: 999 }, env);
    assert.equal(draws.length, fx.MAX_PARTICLES);
    draws.length = 0;
    fx.drawFxList(ctx, [{ type: 'unknown' }, { type: 'prop', id: 'unknown' }], env);
    assert.equal(draws.length, 0);
    fx.registerFx('broken', () => { throw Error('broken'); });
    fx.drawFxList(ctx, [{ type: 'broken' }, { type: 'prop', id: 'bulb' }], env);
    assert.ok(draws.length > 0);
    assert.equal(alphaStack.length, 0);

    assert.ok(art.listActions({ category: 'signature' }).length >= 15);
    assert.equal(art.getActionFx('codex_coffee'), null);
    motion.defineMotion('test_fade', { channels: { alpha: .2 } });
    assert.equal(art.registerActions({
        test_fade: { sprite: 'idle', motion: 'test_fade', fx: [{ type: 'zzz' }] },
        test_sprite: { sprite: 'thinking', motion: 'test_fade' },
        invalid: { sprite: 'nonexistent', motion: 'test_fade' },
    }), 2);
    assert.equal(art.PET_MOTIONS.test_fade, 'test_fade');
    assert.equal(art.resolveSpritePose('test_sprite'), 'thinking');
    assert.deepEqual(art.getAction('test_sprite').tags, ['idle']);
    assert.ok(art.listActions({ scope: 'shared', category: 'shared' }).some((a) => a.id === 'test_fade'));

    const offscreen = () => ({ width: 0, height: 0, getContext: () => ({ ...ctx, drawImage: noop }) });
    const canvas = {
        clientWidth: 176, clientHeight: 198, width: 0, height: 0,
        ownerDocument: { createElement: offscreen }, getContext: () => ctx,
    };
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
        const instance = new anim.PetCanvasAnimator(canvas, { active: true, characterId: 'gemini', reducedMotion: false });
        await anim.preloadCharacter('gemini');
        instance.setState({ pose: 'test_fade' });
        for (let i = 0; i < 60; i++) instance.advance(1 / 60);
        assert.ok(instance.rig.alpha.value < .5);
        draws.length = 0;
        assert.doesNotThrow(() => instance.draw());
        assert.ok(draws.some(([kind, alpha]) => kind === 'image' && alpha < .5));
        assert.ok(draws.some(([kind, , glyph]) => kind === 'text' && /^[zZ]$/.test(glyph)));
    })().catch((error) => {
        console.error(error);
        process.exitCode = 1;
    });
    """)


def test_extended_motion_channels_and_action_layers() -> None:
    run_node(r"""
    const assert = require('node:assert/strict');
    const art = require('./static/pet-art.js');
    const motion = require('./static/pet-motions.js');
    const fx = require('./static/pet-fx.js');
    const anim = require('./static/pet-animator.js');
    const { curves, defineMotion, evaluateMotion } = motion;
    const close = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-9, actual);
    close(curves.cos(2, Math.PI, Math.PI / 2)(.5), -2);
    close(curves.ramp(() => 2, () => 1)(-.25), 1.5);
    close(curves.square(2, Math.PI)(1.5), -2);
    close(curves.square(2, Math.PI)(0), 2);

    const bounds = {
        offsetX: [2, -2, 0], offsetY: [2, -2, 0], tilt: [2, -2, 0], spin: [9, -9, 0],
        alpha: [1, 0, 1], squash: [.35, 0, 0], scaleX: [.6, -.55, 0],
        scaleY: [.5, -.45, 0], skewX: [.42, -.42, 0], pivotY: [1, 0, 1], flip: [1, -1, 1],
    };
    for (const [index, value] of [2, -2, Infinity].entries()) {
        defineMotion('test_extended_bounds', {
            channels: Object.fromEntries(Object.keys(bounds).map((key) => [
                key, key === 'spin' && Number.isFinite(value) ? value * 4.5 : value,
            ])),
        }, { override: true });
        assert.deepEqual(evaluateMotion('test_extended_bounds', 0).targets,
            Object.fromEntries(Object.entries(bounds).map(([key, values]) => [key, values[index]])));
    }

    defineMotion('test_extended_motion', {
        channels: { spin: curves.ramp(10), scaleX: .3, flip: -.8, skewX: .25, pivotY: .4 },
    });
    const id = 'test_extended_action';
    const backFx = [{ type: 'test_backdrop' }];
    const face = 'sparkle_blush';
    const tint = 'saturate(1.2)';
    const auraColor = '#A7C3F1';
    const spriteFrames = [{ at: .5, sprite: 'full' }, { at: .1, sprite: 'thinking' }];
    assert.equal(art.registerActions({
        [id]: { sprite: 'idle', motion: 'test_extended_motion', backFx, face, tint, auraColor, spriteFrames, spriteLoop: 1 },
    }), 1);
    assert.deepEqual(art.getActionBackFx(id), backFx);
    assert.deepEqual(art.getActionVisual(id), {
        face, tint, auraColor, spriteFrames: [spriteFrames[1], spriteFrames[0]], spriteLoop: 1,
    });
    assert.equal(art.getActionVisual('unknown'), null);
    assert.equal(art.resolveActionSprite(id, 0), 'thinking');
    assert.equal(art.resolveActionSprite(id, .5), 'full');
    assert.equal(art.resolveActionSprite(id, 1.1), 'thinking');
    assert.equal(art.resolveActionSprite(id, -.25), 'full');
    assert.ok(fx.hasFace(face) && fx.listFaces().includes(face));

    const noop = () => {};
    const calls = [];
    const record = (kind) => (...args) => calls.push([kind, ...args]);
    const stack = [];
    const ctx = {
        globalAlpha: 1, filter: 'none', setTransform: noop, clearRect: noop,
        save() { stack.push([this.globalAlpha, this.filter]); },
        restore() { [this.globalAlpha, this.filter] = stack.pop(); },
        translate: record('translate'), rotate: record('rotate'), scale: record('scale'), transform: record('transform'),
        beginPath: noop, closePath: noop, ellipse: noop, arc: noop, fill: noop,
        stroke: record('face'), moveTo: noop, lineTo: noop, fillRect: noop,
        drawImage(image) { calls.push(['image', image.url, image._appliedTint || this.filter]); },
        createRadialGradient: () => ({ addColorStop: record('aura') }),
    };
    fx.registerFx('test_backdrop', (_ctx, _spec, env) => {
        assert.equal(typeof env.drawGhost, 'function');
        assert.equal(env.mouth.x, env.center);
        calls.push(['back', env.t, env.time]);
    });
    const canvas = {
        clientWidth: 176, clientHeight: 198, width: 0, height: 0, getContext: () => ctx,
        ownerDocument: { createElement: () => ({ getContext: () => ({ ...ctx, drawImage: noop }) }) },
    };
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
        const instance = new anim.PetCanvasAnimator(canvas, { characterId: 'gemini', reducedMotion: false });
        await anim.preloadCharacter('gemini');
        instance.setState({ pose: id });
        for (let i = 0; i < 7; i++) instance.advance(.05);
        assert.equal(instance.transition, null);
        close(instance.rig.spin.value, 10 * instance.poseTime);
        assert.ok(instance.rig.flipX.value < -.7);
        assert.ok(instance.rig.skewX.value > .24);
        assert.ok(instance.rig.pivotY.value < .41);
        assert.ok(instance.rig.scaleX.value > 1.28);

        calls.length = 0;
        instance.draw();
        const imageIndex = calls.findIndex(([kind, url]) => kind === 'image' && url.endsWith('/thinking.webp'));
        assert.ok(imageIndex > calls.findIndex(([kind]) => kind === 'back'));
        assert.ok(calls.findIndex(([kind]) => kind === 'face') > imageIndex);
        assert.equal(calls[imageIndex][2], tint);
        assert.ok(calls.some(([kind, stop, color]) => kind === 'aura' && stop === 0 && color === auraColor + 'A6'));
        assert.ok(calls.some(([kind, , , skew]) => kind === 'transform' && skew > .24));
        assert.equal(ctx.filter, 'none');
        assert.equal(stack.length, 0);

        for (let i = 0; i < 6; i++) instance.advance(.05);
        calls.length = 0;
        instance.rig.flipX.value = -.001;
        instance.draw();
        assert.ok(calls.some(([kind, url]) => kind === 'image' && url.endsWith('/full.webp')));
        assert.ok(calls.some(([kind, x]) => kind === 'scale' && x === -.05));

        calls.length = 0;
        instance.setReducedMotion(true);
        assert.ok(calls.some(([kind, url]) => kind === 'image' && url.endsWith('/thinking.webp')));
        assert.ok(calls.some(([kind, t, time]) => kind === 'back' && t === 0 && time === 0));
        assert.ok(calls.some(([kind, angle]) => kind === 'rotate' && angle === 0));
        assert.ok(calls.some(([kind, x]) => kind === 'scale' && x === 1));
        assert.ok(!calls.some(([kind]) => kind === 'transform'));

        instance.setReducedMotion(false);
        const spin = instance.rig.spin.value;
        assert.ok(spin > 2 * Math.PI);
        instance.setState({ pose: 'idle' });
        close(instance.rig.spin.value, spin - 2 * Math.PI);
        instance.advance(.05);
        assert.ok(instance.rig.spin.value > 0 && instance.rig.spin.value < spin - 2 * Math.PI);
    })().catch((error) => {
        console.error(error);
        process.exitCode = 1;
    });
    """)
