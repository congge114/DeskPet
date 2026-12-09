(function (root) {
    "use strict";

    const TIME_SLOTS = Object.freeze({
        dawn: [5, 8], morning: [8, 11], noon: [11, 14], afternoon: [14, 18],
        evening: [18, 22], late_night: [22, 5],
    });
    for (const bounds of Object.values(TIME_SLOTS)) Object.freeze(bounds);

    function timeSlot(hour) {
        for (const [slot, [start, end]] of Object.entries(TIME_SLOTS)) {
            if (start < end ? hour >= start && hour < end : hour >= start || hour < end) return slot;
        }
        return null;
    }

    const DEPTH_POSE = Object.freeze({ bored: "s_bored", sleepy: "s_sleepy", asleep: "s_asleep" });

    function idleDepth(idleMs, { autoSleep = true } = {}) {
        if (idleMs < 120000) return "idle";
        if (idleMs < 300000) return "bored";
        if (idleMs < 600000 || !autoSleep) return "sleepy";
        return "asleep";
    }

    function classifyContext({
        view, reminderKind, chatError, chatTyping, chatAnswering, pomodoro, focusStarting, updateState, online,
    }) {
        if (reminderKind) {
            if (reminderKind === "eye") return "s_remind_eye";
            if (reminderKind === "stretch") return "s_remind_stretch";
            return "s_remind_water";
        }
        if (chatError) return "s_chat_error";
        if (chatTyping) return "s_chat_typing";
        if (chatAnswering) return "s_chat_answer";
        if (pomodoro?.running) {
            if (pomodoro.phase === "focus") {
                if (view === "chat") return "chat";
                if (pomodoro.paused) return "s_focus_paused";
                if (focusStarting) return "s_focus_start";
                if (pomodoro.remaining_sec <= 60) return "s_focus_sprint";
                return "s_focus_loop";
            }
            if (pomodoro.phase === "short_break") return "s_short_break";
            if (pomodoro.phase === "long_break") return "s_nap";
        }
        if (updateState === "available") return "s_gift";
        if (["downloading", "verifying", "extracting", "installing"].includes(updateState)) return "s_downloading";
        return online === false ? "s_offline" : null;
    }

    function patTier(combo) {
        if (combo >= 6) return "s_pat_melt";
        return combo >= 3 ? "s_pat_shy" : "pat";
    }

    function livelinessDelay(level, edgeCling) {
        const bounds = level === "calm" ? [14000, 24000] : level === "lively" ? [3500, 7000] : [6500, 12000];
        return edgeCling ? bounds.map((ms) => ms * 1.5) : bounds;
    }

    const SLOT_BIAS = Object.freeze({
        dawn: { stretch: 2, u_wave: 2 },
        morning: { full: 2, u_cheer: 2 },
        noon: { codex_donut: 2, claude_cookie: 2, u_hiccup: 2 },
        afternoon: { yawn: 2, u_doze: 2 },
        evening: { hum: 1.5, u_dance: 1.5 },
        late_night: { u_doze: 2.5, u_stargaze: 2.5, claude_stars: 2.5, gemini_dream: 2.5 },
    });
    for (const bias of Object.values(SLOT_BIAS)) Object.freeze(bias);

    function pickIdleAction(ids, { weightOf = () => 1, slot = null, recent = [], rng = Math.random } = {}) {
        if (!ids.length) return null;
        const fresh = ids.filter((id) => !recent.includes(id));
        const candidates = fresh.length ? fresh : ids;
        const bias = Object.hasOwn(SLOT_BIAS, slot) ? SLOT_BIAS[slot] : {};
        const weights = candidates.map((id) => {
            const weight = weightOf(id);
            return Number.isFinite(weight) && weight > 0 ? weight * (Object.hasOwn(bias, id) ? bias[id] : 1) : 0;
        });
        const total = weights.reduce((sum, weight) => sum + weight, 0);
        if (!total) return candidates[Math.floor(rng() * candidates.length)];
        let remaining = rng() * total;
        for (const [index, weight] of weights.entries()) {
            remaining -= weight;
            if (remaining < 0) return candidates[index];
        }
        return candidates[candidates.length - 1];
    }

    function createShakeDetector({ windowMs = 900, minReversals = 4, minSpeed = 500 } = {}) {
        let samples = [];
        return {
            push(vx, tMs) {
                const cutoff = tMs - windowMs;
                while (samples.length && samples[0].time < cutoff) samples.shift();
                if (Math.abs(vx) < minSpeed || !vx) return false;
                const sign = Math.sign(vx);
                if (samples.at(-1)?.sign === sign) samples.pop();
                samples.push({ sign, time: tMs });
                return samples.length > minReversals;
            },
            reset() { samples = []; },
        };
    }

    const SEQUENCES = Object.freeze(Object.fromEntries(Object.entries({
        wake_up: [["s_surprise", 600], ["s_wake", 1400], ["u_wave", 1200]],
        fall_asleep: [["yawn", 1500], ["u_doze", 2400]],
        focus_start: [["s_focus_start", 1600]],
        session_done: [["s_session_done", 2400], ["u_cheer", 1800]],
        sneeze: [["u_sneeze", 2600], ["u_headshake", 1200]],
        splat_recover: [["s_splat", 1000], ["u_headshake", 1000]],
        dizzy_recover: [["s_dizzy", 2200], ["u_sweat", 1000]],
        character_enter: [["s_enter", 900], ["s_hello", 1600]],
        gift_open: [["s_gift", 1600], ["u_heart", 1600]],
        late_night: [["s_late_night", 2400], ["u_doze", 2000]],
        pat_melt: [["s_pat_melt", 2000], ["u_shy", 1600]],
        hello: [["s_hello", 1600], ["u_wave", 1400]],
    }).map(([name, steps]) => [name, Object.freeze(steps.map(([pose, ms]) => Object.freeze({ pose, ms })))])));

    function createSequencer({ onStep, onEnd, setTimer = setTimeout, clearTimer = clearTimeout }) {
        let timer;
        let run = null;
        function cancel() {
            clearTimer(timer);
            timer = undefined;
            run = null;
        }
        return {
            play(nameOrSteps) {
                cancel();
                const name = typeof nameOrSteps === "string" ? nameOrSteps : null;
                const steps = Object.hasOwn(SEQUENCES, name) ? SEQUENCES[name] : nameOrSteps;
                if (!Array.isArray(steps) || !steps.length) return false;
                const current = run = {};
                function advance(index) {
                    if (run !== current) return;
                    if (index === steps.length) {
                        run = null;
                        timer = undefined;
                        onEnd?.(name);
                        return;
                    }
                    const { pose, ms } = steps[index];
                    onStep?.(pose, index, name);
                    if (run === current) timer = setTimer(() => advance(index + 1), ms);
                }
                advance(0);
                return true;
            },
            cancel,
            get active() { return run !== null; },
        };
    }

    const STATE_IDS = Object.freeze([
        "dragging", "s_drag_panic", "s_dizzy", "s_splat", "s_surprise", "s_tickle", "s_hold", "s_stare",
        "pat", "s_pat_shy", "s_pat_melt", "s_hello",
        "chat", "s_chat_typing", "thinking", "s_chat_answer", "s_chat_error",
        "s_focus_start", "s_focus_loop", "s_focus_sprint", "s_focus_paused", "s_short_break", "s_nap", "s_session_done",
        "s_remind_water", "s_remind_eye", "s_remind_stretch",
        "idle", "s_bored", "s_sleepy", "s_asleep", "s_wake",
        "slot_dawn", "slot_morning", "slot_noon", "slot_afternoon", "slot_evening", "s_late_night",
        "s_enter", "s_gift", "s_downloading", "s_offline", "waking",
        "edge_cling", "edge_peek", "edge_sleep", "edge_wave", "walk",
    ]);

    const behavior = {
        TIME_SLOTS, timeSlot, idleDepth, DEPTH_POSE, classifyContext, patTier, livelinessDelay,
        SLOT_BIAS, pickIdleAction, createShakeDetector, SEQUENCES, createSequencer, STATE_IDS,
    };
    if (typeof module !== "undefined") module.exports = behavior;
    else root.DeskPetBehavior = behavior;
})(typeof window !== "undefined" ? window : globalThis);
