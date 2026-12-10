from pathlib import Path

from test_motion_library import run_node

ROOT = Path(__file__).resolve().parent.parent


def test_catalog_registries() -> None:
    run_node(r"""
    const assert = require('node:assert/strict');
    const art = require('./static/pet-art.js');
    const motions = require('./static/pet-motions.js');
    const fx = require('./static/pet-fx.js');
    const catalog = require('./static/pet-catalog.js');
    const { SHARED_IDS, EXCLUSIVE_IDS, MOOD_IDS, STATE_IDS } = catalog;

    const shared = art.listActions({ category: 'shared' });
    const signature = art.listActions({ category: 'signature' });
    assert.equal(shared.length, 20);
    assert.equal(signature.length, 45);
    assert.equal(art.listActions({ category: 'mood' }).length, 18);
    assert.equal(art.listActions({ category: 'state' }).length, 32);
    assert.ok(shared.length + signature.length >= 65);
    assert.equal(art.PET_MOOD_PRESETS.length, 24);
    for (const { group } of art.PET_MOOD_PRESETS) {
        assert.ok(['positive', 'calm', 'low'].includes(group));
    }
    assert.ok(motions.listMotions().length >= 100);
    assert.equal(fx.listProps().length, 39);
    assert.equal(fx.listFx().length, 37);
    assert.equal(fx.listFaces().length, 16);
    for (const [id, action] of Object.entries(art.PET_ACTIONS)) {
        assert.ok(art.PET_SPRITE_POSES.includes(action.sprite), id);
        assert.ok(motions.LEGACY_MOTIONS.includes(action.motion) || motions.hasMotion(action.motion), id);
        if (action.face) assert.ok(fx.hasFace(action.face), `${id}: ${action.face}`);
        for (const { sprite } of action.spriteFrames ?? []) {
            assert.ok(sprite === 'blink' || art.PET_SPRITE_POSES.includes(sprite), `${id}: ${sprite}`);
        }
        for (const spec of [...(action.fx ?? []), ...(action.backFx ?? [])]) {
            assert.ok(fx.hasFx(spec.type), `${id}: ${spec.type}`);
            if (spec.type === 'prop') assert.ok(fx.hasProp(spec.id), `${id}: ${spec.id}`);
        }
    }
    for (const id of Object.keys(art.PET_SIGNATURE_ACTIONS)) {
        assert.equal(art.getActionFx(id), null, id);
    }
    for (const id of ['u_sweat', 'u_sulk', 'u_shiver', 'u_sneeze']) {
        assert.equal(art.getAction(id).weight, .4, id);
    }

    for (const char of Object.values(art.PET_CHARACTERS)) {
        const exclusive = EXCLUSIVE_IDS.filter((id) => art.getAction(id).scope === char.id);
        assert.ok(char.idleActions.length >= 32, char.id);
        assert.equal(new Set(char.idleActions).size, char.idleActions.length, char.id);
        assert.ok(char.signatureActions.length >= 15, char.id);
        for (const id of char.idleActions) {
            assert.ok(art.getAction(id) || Object.hasOwn(art.PET_MOTIONS, id), id);
        }
        for (const id of [...SHARED_IDS, ...exclusive, ...MOOD_IDS, ...STATE_IDS]) {
            assert.ok(art.hasLinePool(char.id, id), `${char.id}: ${id}`);
            assert.ok(char.linePools[id].length >= 2, `${char.id}: ${id}`);
            assert.ok(char.linePools[id].every((line) => typeof line === 'string' && line.length <= 60), id);
        }
    }

    for (const ids of Object.values(catalog)) assert.ok(Object.isFrozen(ids));
    const name = '小桌宠 $&';
    art.registerCustomCharacters([{ id: 'custom', name, sprite_urls: { idle: '/custom-idle.webp' } }]);
    const custom = art.PET_CHARACTERS.custom;
    assert.equal(custom.idleActions.length, 25);
    for (const id of [...SHARED_IDS, ...EXCLUSIVE_IDS, ...MOOD_IDS, ...STATE_IDS]) {
        assert.ok(art.hasLinePool('custom', id), id);
        assert.ok(art.buildSpeechLine('custom', id).includes(name), id);
    }
    for (const id of SHARED_IDS) {
        assert.ok(custom.idleActions.includes(id), id);
        assert.equal(art.getPetSpriteUrl('custom', id), '/custom-idle.webp', id);
    }
    """)


def test_catalog_motion_uniqueness() -> None:
    run_node(r"""
    const assert = require('node:assert/strict');
    const art = require('./static/pet-art.js');
    const motions = require('./static/pet-motions.js');
    const { SHARED_IDS, EXCLUSIVE_IDS, MOOD_IDS, STATE_IDS } = require('./static/pet-catalog.js');
    const ids = [...SHARED_IDS, ...EXCLUSIVE_IDS, ...MOOD_IDS, ...STATE_IDS];
    const exclusiveIds = new Set(EXCLUSIVE_IDS);
    const times = [0, 0.2, 0.45, 0.75, 1.1, 1.5, 2.0, 2.6];
    const channels = [
        'offsetX', 'offsetY', 'tilt', 'scaleX', 'scaleY', 'alpha',
        'squash', 'spin', 'skewX', 'pivotY', 'flip',
    ];
    const neutral = { alpha: 1, pivotY: 1, flip: 1 };
    const newChannels = ['spin', 'skewX', 'pivotY', 'flip'];
    const uniqueFingerprints = new Map();
    let spriteFramesCount = 0;
    let faceCount = 0;
    let backFxCount = 0;
    let newChannelCount = 0;

    assert.equal(ids.length, 100);
    for (const id of ids) {
        const action = art.getAction(id);
        const samples = times.map((time) => motions.evaluateMotion(action.motion, time).targets);
        const sampleValue = (sample, channel) => sample[channel] ?? neutral[channel] ?? 0;
        const maxAbs = (channel, baseline = 0) => {
            const values = samples.map((sample) => sampleValue(sample, channel));
            assert.ok(values.every(Number.isFinite), `${id}: ${channel}`);
            return Math.max(...values.map((value) => Math.abs(value - baseline)));
        };
        const flips = samples.map((sample) => sampleValue(sample, 'flip'));
        const flipRange = Math.max(...flips) - Math.min(...flips);
        const energy = maxAbs('offsetX') * 8 + maxAbs('offsetY') * 8
            + maxAbs('tilt') * 3 + maxAbs('skewX') * 3
            + maxAbs('scaleX') * 4 + maxAbs('scaleY') * 4
            + maxAbs('spin') * 1.5 + flipRange * 2;
        const minimumEnergy = exclusiveIds.has(id) ? .25 : .22;
        assert.ok(energy >= minimumEnergy, `${id}: motion energy ${energy}`);

        const skew = samples.map((sample) => Math.abs(sampleValue(sample, 'skewX')));
        const meanSkew = skew.reduce((total, value) => total + value, 0) / samples.length;
        const maxSkew = Math.max(...skew);
        const maxAspect = Math.max(...samples.map((sample) =>
            Math.abs(sampleValue(sample, 'scaleX') - sampleValue(sample, 'scaleY'))));
        const maxSpin = maxAbs('spin');
        assert.ok(meanSkew < .03, `${id}: mean absolute skew ${meanSkew}`);
        assert.ok(maxSkew <= .06, `${id}: maximum absolute skew ${maxSkew}`);
        assert.ok(maxAspect <= .22, `${id}: maximum aspect distortion ${maxAspect}`);
        assert.ok(maxSpin <= .35, `${id}: maximum absolute spin ${maxSpin}`);

        const amplitudes = channels.map((channel) => [channel, maxAbs(channel, neutral[channel] ?? 0)]);
        const dominantChannels = amplitudes
            .filter(([, amplitude]) => amplitude >= .01)
            .sort((a, b) => b[1] - a[1])
            .map(([channel]) => channel);
        const effectKey = (specs) => specs.map((spec) =>
            Object.entries(spec).sort(([a], [b]) => a.localeCompare(b)));
        const fingerprint = JSON.stringify({
            spritePattern: action.spriteFrames?.length
                ? [action.spriteLoop, action.spriteFrames.map(({ at, sprite }) => [at, sprite])]
                : [action.sprite],
            dominantChannels,
            face: action.face ?? null,
            tint: action.tint ?? null,
            backFx: effectKey(action.backFx ?? []),
            fx: effectKey(action.fx ?? []),
        });
        assert.ok(!uniqueFingerprints.has(fingerprint), `${id} matches ${uniqueFingerprints.get(fingerprint)}`);
        uniqueFingerprints.set(fingerprint, id);

        if (action.spriteFrames?.length) spriteFramesCount++;
        if (action.face) faceCount++;
        if (action.backFx?.length) backFxCount++;
        if (amplitudes.some(([channel, amplitude]) => newChannels.includes(channel) && amplitude >= .01)) {
            newChannelCount++;
        }
    }
    assert.equal(uniqueFingerprints.size, 100);
    assert.ok(spriteFramesCount >= 20, `sprite frames: ${spriteFramesCount}`);
    assert.ok(faceCount >= 40, `faces: ${faceCount}`);
    assert.ok(backFxCount >= 40, `background effects: ${backFxCount}`);
    assert.ok(newChannelCount >= 35, `new motion channels: ${newChannelCount}`);
    """)


def test_catalog_animator() -> None:
    run_node(r"""
    const assert = require('node:assert/strict');
    const art = require('./static/pet-art.js');
    const anim = require('./static/pet-animator.js');
    const catalog = require('./static/pet-catalog.js');
    const catalogIds = new Set(Object.values(catalog).flat());
    const noop = () => {};
    let spritesDrawn = 0;
    const alphaStack = [];
    const ctx = {
        globalAlpha: 1, filter: 'none', setTransform: noop, clearRect: noop,
        save() { alphaStack.push({ globalAlpha: this.globalAlpha, filter: this.filter }); },
        restore() { Object.assign(this, alphaStack.pop()); },
        translate: noop, rotate: noop, scale: noop, transform: noop,
        beginPath: noop, closePath: noop, ellipse: noop, arc: noop,
        fill: noop, stroke: noop, drawImage() { spritesDrawn++; },
        createRadialGradient: () => ({ addColorStop: noop }),
        createLinearGradient: () => ({ addColorStop: noop }),
        fillRect: noop, fillText: noop, moveTo: noop, lineTo: noop,
        measureText: () => ({ width: 10 }), roundRect: noop, rect: noop,
        quadraticCurveTo: noop, bezierCurveTo: noop, setLineDash: noop,
    };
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
        const actions = Object.values(art.PET_ACTIONS);
        assert.equal(actions.length, 115);
        const smokeTested = new Set();
        for (const characterId of Object.keys(art.PET_CHARACTERS)) {
            await anim.preloadCharacter(characterId);
            const instance = new anim.PetCanvasAnimator(canvas, { active: true, characterId, reducedMotion: false });
            for (const { id, scope } of actions) {
                if (characterId !== (scope === 'shared' ? 'codex' : scope)) continue;
                instance.setState({ pose: id });
                for (let i = 0; i < 20; i++) instance.advance(1 / 60);
                spritesDrawn = 0;
                assert.doesNotThrow(() => instance.draw(), id);
                assert.ok(spritesDrawn > 0, id);
                assert.ok(Number.isFinite(instance.rig.alpha.value), id);
                assert.equal(alphaStack.length, 0, id);

                if (!catalogIds.has(id)) continue;
                instance.transition = null;
                const frameStep = 1 / 60;
                for (const poseTime of [0, 1]) {
                    instance.poseTime = poseTime - frameStep;
                    instance.advance(frameStep);
                    assert.equal(instance.poseTime, poseTime, id);
                    const frame = `${id} at ${poseTime}s`;
                    assert.doesNotThrow(() => instance.draw(), frame);
                    for (const [channel, rig] of Object.entries(instance.rig)) {
                        assert.ok(Number.isFinite(rig.value), `${frame}: ${channel}`);
                    }
                    assert.equal(alphaStack.length, 0, frame);
                }
                smokeTested.add(id);
            }
        }
        assert.deepEqual(smokeTested, catalogIds);
    })().catch((error) => {
        console.error(error);
        process.exitCode = 1;
    });
    """)


def test_static_assets_avoid_desktop_color_key() -> None:
    for path in (ROOT / "static").iterdir():
        if path.suffix in {".js", ".css", ".html"}:
            assert "#ff0000" not in path.read_text(encoding="utf-8").casefold(), path.name
