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
    assert.ok(fx.listProps().length >= 32);
    for (const [id, action] of Object.entries(art.PET_ACTIONS)) {
        assert.ok(art.PET_SPRITE_POSES.includes(action.sprite), id);
        assert.ok(motions.LEGACY_MOTIONS.includes(action.motion) || motions.hasMotion(action.motion), id);
        for (const spec of action.fx ?? []) {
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


def test_catalog_animator() -> None:
    run_node(r"""
    const assert = require('node:assert/strict');
    const art = require('./static/pet-art.js');
    const anim = require('./static/pet-animator.js');
    const noop = () => {};
    let spritesDrawn = 0;
    const alphaStack = [];
    const ctx = {
        globalAlpha: 1, setTransform: noop, clearRect: noop,
        save() { alphaStack.push(this.globalAlpha); },
        restore() { this.globalAlpha = alphaStack.pop(); },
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
            }
        }
    })().catch((error) => {
        console.error(error);
        process.exitCode = 1;
    });
    """)


def test_static_assets_avoid_desktop_color_key() -> None:
    for path in (ROOT / "static").iterdir():
        if path.suffix in {".js", ".css", ".html"}:
            assert "#ff0000" not in path.read_text(encoding="utf-8").casefold(), path.name
