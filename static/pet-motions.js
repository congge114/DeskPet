(() => {
    "use strict";

    const sample = (curve, t) => typeof curve === "function" ? curve(t) : curve;
    const smooth = (t) => t * t * (3 - 2 * t);

    function hash(index, seed) {
        let value = Math.imul(index ^ Math.imul(seed, 0x9e3779b1), 0x45d9f3b);
        value = Math.imul(value ^ (value >>> 16), 0x45d9f3b);
        return ((value ^ (value >>> 16)) >>> 0) / 0xffffffff * 2 - 1;
    }

    const curves = {
        constant: (value) => (t) => sample(value, t),
        sin: (amp, freq, phase = 0) => (t) => sample(amp, t) * Math.sin(sample(freq, t) * t + sample(phase, t)),
        cos: (amp, freq, phase = 0) => (t) => sample(amp, t) * Math.cos(sample(freq, t) * t + sample(phase, t)),
        ramp: (rate, period = 0) => (t) => {
            const cycle = sample(period, t);
            const tt = cycle > 0 ? ((t % cycle) + cycle) % cycle : t;
            return sample(rate, t) * tt;
        },
        square: (amp, freq, phase = 0) => (t) => sample(amp, t) * (Math.sin(sample(freq, t) * t + sample(phase, t)) >= 0 ? 1 : -1),
        absSin: (amp, freq, phase = 0) => (t) => sample(amp, t) * Math.abs(Math.sin(sample(freq, t) * t + sample(phase, t))),
        posSin: (amp, freq, phase = 0) => (t) => sample(amp, t) * Math.max(0, Math.sin(sample(freq, t) * t + sample(phase, t))),
        hop: (arcs, period = 0) => (t) => {
            const cycle = sample(period, t);
            const tt = cycle > 0 ? t % cycle : t;
            for (const { start, end, rise } of arcs) {
                if (tt > start && tt < end) {
                    const u = (tt - start) / (end - start);
                    return -4 * u * (1 - u) * sample(rise, t);
                }
            }
            return 0;
        },
        keys(points, { ease = "smooth", loop = 0 } = {}) {
            const sorted = points.map(([time, value]) => [time, value]).sort(([a], [b]) => a - b);
            return (t) => {
                if (!sorted.length) return 0;
                const cycle = sample(loop, t);
                const tt = cycle > 0 ? ((t % cycle) + cycle) % cycle : t;
                const [firstTime, firstValue] = sorted[0];
                if (tt <= firstTime) return sample(firstValue, tt);
                for (let i = 1; i < sorted.length; i++) {
                    const [end, to] = sorted[i];
                    if (tt >= end) continue;
                    const [start, from] = sorted[i - 1];
                    const a = sample(from, tt);
                    if (ease === "step") return a;
                    const u = (tt - start) / (end - start);
                    return a + (sample(to, tt) - a) * (ease === "smooth" ? smooth(u) : u);
                }
                return sample(sorted[sorted.length - 1][1], tt);
            };
        },
        decay: (amp, freq, rate, period) => (t) => {
            const tt = t % sample(period, t);
            return sample(amp, t) * Math.sin(sample(freq, t) * tt) * Math.exp(-sample(rate, t) * tt);
        },
        noise: (amp, freq, seed = 0) => (t) => {
            const position = t * sample(freq, t);
            const index = Math.floor(position);
            const salt = sample(seed, t);
            const from = hash(index, salt);
            const to = hash(index + 1, salt);
            return sample(amp, t) * (from + (to - from) * smooth(position - index));
        },
        sum: (...curves) => (t) => curves.reduce((total, curve) => total + sample(curve, t), 0),
        mul: (a, b) => (t) => sample(a, t) * sample(b, t),
        delay: (curve, sec) => (t) => {
            const start = sample(sec, t);
            return t < start ? 0 : sample(curve, t - start);
        },
    };

    const LEGACY_MOTIONS = Object.freeze([
        "walk", "jump-twice", "listen", "float", "levitate", "banana", "vision", "outline", "slack", "praise",
        "clawd", "bow", "read", "coffee", "ppt", "magic", "spin", "tea", "clawd_cheer", "shake", "derp",
        "sway", "rock", "squish", "slow", "bob", "proud", "pat", "edge", "peek",
    ]);
    const channelNames = new Set(["offsetY", "offsetX", "tilt", "scaleY", "alpha", "squash", "scaleX", "spin", "skewX", "pivotY", "flip"]);
    const limits = new Map([
        ["alpha", [0, 1, 1]],
        ["squash", [0, .35, 0]],
        ["scaleX", [-.55, .6, 0]],
        ["scaleY", [-.45, .5, 0]],
        ["skewX", [-.42, .42, 0]],
        ["pivotY", [0, 1, 1]],
        ["flip", [-1, 1, 1]],
    ]);
    const motions = new Map();

    function defineMotion(id, def, { override = false } = {}) {
        if (typeof id !== "string" || !/^[a-z0-9][a-z0-9_-]*$/.test(id)) throw new Error("Invalid motion id");
        if (LEGACY_MOTIONS.includes(id) || (motions.has(id) && !override)) throw new Error(`Motion id is reserved or already registered: ${id}`);
        const channels = { ...def.channels };
        for (const key of Object.keys(channels)) {
            if (!channelNames.has(key)) throw new Error(`Unknown motion channel: ${key}`);
        }
        const events = (def.events ?? []).map((event) => {
            if (!Number.isFinite(event.every) || event.every <= 0) throw new Error("Motion event interval must be positive");
            if (event.type !== "sparks" && event.type !== "dust") throw new Error("Unknown motion event type");
            const normalized = { ...event, offset: event.offset ?? 0 };
            if (event.colors) normalized.colors = Object.freeze([...event.colors]);
            return Object.freeze(normalized);
        });
        motions.set(id, Object.freeze({
            channels: Object.freeze(channels), events: Object.freeze(events),
            flying: Boolean(def.flying), duration: def.duration,
        }));
    }

    const hasMotion = (id) => motions.has(id);
    const listMotions = () => [...motions.keys()].sort();
    const isFlying = (id) => motions.get(id)?.flying ?? false;

    function evaluateMotion(id, t, prevT = t) {
        const def = motions.get(id);
        if (!def) return null;
        const targets = {};
        for (const [key, curve] of Object.entries(def.channels)) {
            const value = sample(curve, t);
            const [min, max, fallback] = limits.get(key) ?? [-Infinity, Infinity, 0];
            if (!Number.isFinite(value)) targets[key] = fallback;
            else if (value < min) targets[key] = min;
            else if (value > max) targets[key] = max;
            else targets[key] = value;
        }
        const events = def.events.filter(({ every, offset }) => t >= offset
            && Math.floor((t - offset) / every) > Math.floor((prevT - offset) / every));
        return { targets, events, flying: def.flying };
    }

    const api = { curves, defineMotion, hasMotion, listMotions, isFlying, evaluateMotion, LEGACY_MOTIONS };
    if (typeof window !== "undefined") window.DeskPetMotions = api;
    if (typeof module !== "undefined") module.exports = api;
})();
