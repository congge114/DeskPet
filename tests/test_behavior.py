from fastapi.testclient import TestClient

from core.ai_chat import _extract_mood_and_text
from test_features import client
from test_motion_library import run_node


def test_context_and_idle_behavior() -> None:
    run_node(r"""
    const assert = require('node:assert/strict');
    const behavior = require('./static/pet-behavior.js');
    const { timeSlot, idleDepth, DEPTH_POSE, classifyContext, patTier, livelinessDelay, pickIdleAction } = behavior;

    const slots = [
        'late_night', 'late_night', 'late_night', 'late_night', 'late_night',
        'dawn', 'dawn', 'dawn', 'morning', 'morning', 'morning', 'noon', 'noon', 'noon',
        'afternoon', 'afternoon', 'afternoon', 'afternoon', 'evening', 'evening', 'evening',
        'evening', 'late_night', 'late_night',
    ];
    assert.deepEqual(slots.map((_, hour) => timeSlot(hour)), slots);
    assert.deepEqual([0, 119999, 120000, 299999, 300000, 599999, 600000].map(ms => idleDepth(ms)),
        ['idle', 'idle', 'bored', 'bored', 'sleepy', 'sleepy', 'asleep']);
    assert.equal(idleDepth(900000, { autoSleep: false }), 'sleepy');
    assert.deepEqual(DEPTH_POSE, { bored: 's_bored', sleepy: 's_sleepy', asleep: 's_asleep' });

    const focus = { running: true, phase: 'focus', remaining_sec: 61 };
    const cases = [
        [{ reminderKind: 'water', chatError: true }, 's_remind_water'],
        [{ reminderKind: 'eye' }, 's_remind_eye'],
        [{ reminderKind: 'stretch' }, 's_remind_stretch'],
        [{ reminderKind: 'other' }, 's_remind_water'],
        [{ chatError: true, chatTyping: true }, 's_chat_error'],
        [{ chatTyping: true, chatAnswering: true }, 's_chat_typing'],
        [{ chatAnswering: true, pomodoro: focus }, 's_chat_answer'],
        [{ pomodoro: { ...focus, paused: true }, view: 'chat', focusStarting: true }, 'chat'],
        [{ pomodoro: { ...focus, paused: true }, focusStarting: true }, 's_focus_paused'],
        [{ pomodoro: { ...focus, remaining_sec: 60 }, focusStarting: true }, 's_focus_start'],
        [{ pomodoro: { ...focus, remaining_sec: 60 } }, 's_focus_sprint'],
        [{ pomodoro: focus, updateState: 'available' }, 's_focus_loop'],
        [{ pomodoro: { ...focus, phase: 'short_break' } }, 's_short_break'],
        [{ pomodoro: { ...focus, phase: 'long_break' } }, 's_nap'],
        [{ pomodoro: { ...focus, running: false }, updateState: 'available', online: false }, 's_gift'],
        ...['downloading', 'verifying', 'extracting', 'installing'].map(
            updateState => [{ updateState, online: false }, 's_downloading']),
        [{ online: false }, 's_offline'],
        [{ online: true }, null],
    ];
    for (const [input, expected] of cases) assert.equal(classifyContext(input), expected);
    assert.deepEqual([0, 2, 3, 5, 6, 7].map(patTier),
        ['pat', 'pat', 's_pat_shy', 's_pat_shy', 's_pat_melt', 's_pat_melt']);
    for (const [level, bounds] of [
        ['calm', [14000, 24000]], ['normal', [6500, 12000]], ['lively', [3500, 7000]], ['other', [6500, 12000]],
    ]) {
        assert.deepEqual(livelinessDelay(level, false), bounds);
        assert.deepEqual(livelinessDelay(level, true), bounds.map(ms => ms * 1.5));
    }

    const ids = ['stretch', 'hum', 'u_wave'];
    function picks(seed) {
        const rng = () => ((seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 2 ** 32);
        return Array.from({ length: 10 }, () => pickIdleAction(ids, { rng }));
    }
    assert.deepEqual(picks(42), picks(42));
    assert.ok(new Set(picks(42)).size > 1);
    assert.equal(pickIdleAction([]), null);
    assert.equal(pickIdleAction(ids, { recent: ['stretch', 'hum'], rng: () => 0 }), 'u_wave');
    assert.equal(pickIdleAction(ids, { recent: ids, rng: () => 0 }), 'stretch');
    assert.equal(pickIdleAction(['stretch', 'hum'], { rng: () => .6 }), 'hum');
    assert.equal(pickIdleAction(['stretch', 'hum'], { rng: () => .6, slot: 'dawn' }), 'stretch');
    assert.equal(pickIdleAction(['stretch', 'hum'], { rng: () => .7, weightOf: id => id === 'stretch' ? 3 : 1 }), 'stretch');
    """)


def test_shake_detector_and_sequences() -> None:
    run_node(r"""
    const assert = require('node:assert/strict');
    const art = require('./static/pet-art.js');
    require('./static/pet-catalog.js');
    const { createShakeDetector, createSequencer, SEQUENCES, STATE_IDS } = require('./static/pet-behavior.js');

    const shake = createShakeDetector();
    assert.deepEqual([500, -499, 501, -500, 500, -500, 500].map((vx, i) => shake.push(vx, i * 150)),
        [false, false, false, false, false, false, true]);
    assert.equal(shake.push(-600, 2000), false);
    shake.reset();
    assert.equal(shake.push(600, 2010), false);
    const bounded = createShakeDetector({ windowMs: 100, minReversals: 1, minSpeed: 100 });
    assert.equal(bounded.push(100, 0), false);
    assert.equal(bounded.push(-100, 100), true);
    assert.equal(bounded.push(100, 201), false);

    assert.ok(Object.isFrozen(STATE_IDS));
    assert.equal(STATE_IDS.length, 48);
    assert.equal(new Set(STATE_IDS).size, 48);
    assert.ok(Object.isFrozen(SEQUENCES));
    assert.equal(Object.keys(SEQUENCES).length, 12);
    for (const steps of Object.values(SEQUENCES)) {
        for (const { pose, ms } of steps) {
            assert.ok(art.getAction(pose) || art.PET_MOTIONS[pose], pose);
            assert.ok(ms > 0, pose);
        }
    }

    const calls = [];
    const timers = new Map();
    let nextTimer = 0;
    const sequencer = createSequencer({
        onStep: (...args) => calls.push(args),
        onEnd: name => calls.push(['end', name]),
        setTimer: (fn, ms) => {
            timers.set(++nextTimer, { fn, ms });
            return nextTimer;
        },
        clearTimer: id => timers.delete(id),
    });
    function elapse(ms) {
        assert.equal(timers.size, 1);
        const [id, timer] = timers.entries().next().value;
        assert.equal(timer.ms, ms);
        timers.delete(id);
        timer.fn();
    }
    assert.equal(sequencer.active, false);
    assert.equal(sequencer.play('wake_up'), true);
    assert.equal(sequencer.active, true);
    elapse(600);
    elapse(1400);
    elapse(1200);
    assert.deepEqual(calls, [
        ['s_surprise', 0, 'wake_up'], ['s_wake', 1, 'wake_up'], ['u_wave', 2, 'wake_up'], ['end', 'wake_up'],
    ]);
    assert.equal(sequencer.active, false);
    assert.equal(sequencer.play('hello'), true);
    assert.equal(sequencer.play([{ pose: 'pat', ms: 100 }]), true);
    elapse(100);
    assert.deepEqual(calls.slice(-2), [['pat', 0, null], ['end', null]]);
    assert.equal(sequencer.play('hello'), true);
    sequencer.cancel();
    assert.equal(sequencer.active, false);
    assert.equal(timers.size, 0);
    assert.deepEqual(calls.at(-1), ['s_hello', 0, 'hello']);
    assert.equal(sequencer.play('unknown'), false);
    """)


def test_behavior_config_round_trip(client: TestClient) -> None:
    flags = {"pet_liveliness": "lively", "pet_auto_sleep": False, "pet_time_aware": False}
    updated = client.put("/api/config", json=flags)
    assert updated.status_code == 200
    saved = client.get("/api/config")
    assert saved.status_code == 200
    for response in (updated, saved):
        assert {key: response.json()[key] for key in flags} == flags
    invalid = client.put("/api/config", json={"pet_liveliness": "invalid"})
    assert 400 <= invalid.status_code < 500


def test_extended_chat_mood() -> None:
    assert _extract_mood_and_text("[mood:sad] x") == ("sad", "x")
