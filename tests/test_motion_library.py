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
    assert.deepEqual(result.targets, { offsetY: Math.sin(Math.PI * .75), offsetX: 0, alpha: 1, squash: .3 });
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
        measureText: () => ({ width: 10 }), roundRect: noop, rect: noop,
        quadraticCurveTo: noop, bezierCurveTo: noop, setLineDash: noop,
    };
    const env = {
        w: 176, size: 100, center: 88, starY: 64, floor: 162, mouth: { x: 89, y: 90 },
        t: .2, time: 4, fade: .5, reducedMotion: false, accent: '#E2CDF8', drawGhost: record('ghost'),
    };
    assert.equal(fx.listFx().length, 17);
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
    }
    draws.length = 0;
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
