(() => {
    "use strict";

    const root = typeof window === "undefined" ? globalThis : window;
    const sounds = {
        click: [["sine", 0, .08, .24, 520, 660]],
        pat: [["sine", 0, .09, .27, 440], ["sine", .055, .085, .21, 587]],
        pat_combo: [["sine", 0, .13, .23, 523.25], ["sine", .075, .14, .21, 659.25],
            ["sine", .15, .13, .19, 783.99]],
        todo_done: [["triangle", 0, .12, .21, 523.25], ["triangle", .07, .13, .19, 659.25],
            ["triangle", .14, .14, .18, 783.99], ["triangle", .21, .15, .16, 1046.5]],
        pomodoro_done: [["sine", 0, .24, .21, 659.25], ["sine", .09, .24, .17, 830.61],
            ["sine", .18, .24, .14, 987.77]],
        reminder: [["sine", 0, .16, .23, 680, 1040]],
        toy_throw: [["triangle", 0, .14, .16, 320, 740]],
        toy_catch: [["sine", 0, .16, .24, 420, 620, 520]],
        level_up: [["triangle", 0, .16, .21, 523.25], ["triangle", .065, .17, .19, 659.25],
            ["triangle", .13, .18, .17, 783.99], ["triangle", .195, .19, .15, 987.77],
            ["triangle", .26, .19, .14, 1046.5]],
    };

    let enabled = false;
    let volume = .35;
    let ctx = null;

    function setEnabled(value) {
        enabled = Boolean(value);
    }

    function setVolume(value) {
        if (Number.isFinite(value)) volume = Math.max(0, Math.min(1, value));
    }

    function play(name, { force = false } = {}) {
        const level = force ? Math.max(.2, volume) : volume;
        if ((!enabled && !force) || level === 0 || !Object.hasOwn(sounds, name)) return false;

        try {
            const AudioContext = root.AudioContext || root.webkitAudioContext;
            if (!ctx && !AudioContext) return false;
            ctx ??= new AudioContext();
            if (ctx.state === "closed") return false;
            if (ctx.state === "suspended") ctx.resume?.().catch?.(() => {});

            const now = ctx.currentTime;
            for (const [wave, delay, duration, gain, ...pitches] of sounds[name]) {
                const start = now + delay;
                const end = start + duration;
                const oscillator = ctx.createOscillator();
                const envelope = ctx.createGain();
                oscillator.type = wave;
                oscillator.frequency.setValueAtTime(pitches[0], start);
                for (let i = 1; i < pitches.length; i++) {
                    oscillator.frequency.exponentialRampToValueAtTime(pitches[i], start + duration * .7 * i / (pitches.length - 1));
                }
                const peak = gain * level;
                const floor = Math.min(.0001, peak * .1);
                envelope.gain.setValueAtTime(floor, start);
                envelope.gain.exponentialRampToValueAtTime(peak, start + .012);
                envelope.gain.exponentialRampToValueAtTime(floor, end - .008);
                envelope.gain.linearRampToValueAtTime(0, end);
                oscillator.connect(envelope);
                envelope.connect(ctx.destination);
                oscillator.onended = () => {
                    oscillator.disconnect();
                    envelope.disconnect();
                };
                oscillator.start(start);
                oscillator.stop(end);
            }
            return true;
        } catch {
            return false;
        }
    }

    const api = { setEnabled, setVolume, getSettings: () => ({ enabled, volume }), listSounds: () => Object.keys(sounds), play };
    if (typeof window !== "undefined") window.DeskPetSound = api;
    if (typeof module !== "undefined") module.exports = api;
})();
