(() => {
    "use strict";

    const root = typeof window === "undefined" ? globalThis : window;
    const art = root.DeskPetArt ?? (typeof module !== "undefined" ? require("./pet-art.js") : null);
    const motions = root.DeskPetMotions ?? (typeof module !== "undefined" ? require("./pet-motions.js") : null);
    const { sin, cos, absSin: abs, posSin: pos, ramp, square, hop, keys, decay, noise, sum } = motions.curves;
    const PRISM = ["#D680FF", "#6AD6FF", "#FFE078", "#FF92C2"];
    const GOLD = "#FFD872";

    const effect = (type, options) => ({ type, ...options });
    const symbols = (...glyphs) => effect("symbols", { glyphs });
    const prop = (id, anchor, options) => effect("prop", { id, anchor, ...options });
    const badge = (text, anchor = "head", options) => effect("badge", { text, anchor, ...options });
    const rain = (shape, count, colors) => effect("rain", { shape, count, colors });
    const sparks = (every, colors, count, offset = 0) => ({
        type: "sparks", every, count, offset, ...(colors ? { colors } : { accent: true }),
    });
    const dust = (every, offset = 0) => ({ type: "dust", x: .5, every, offset });
    const jump = (period, start, end, rise) => hop([{ start, end, rise }], period);
    const loop = (period, ...points) => keys(points, { loop: period });

    function action(id, label, icon, sprite, channels, fx, options = {}) {
        return { id, label, icon, sprite, channels, fx, ...options };
    }

    const shared = [
        action("u_wave", "挥手打招呼", "👋", "chat", {
            tilt: sin(.20, 6.5), skewX: sin(.03, 6.5), offsetY: abs(-.06, 6.5), pivotY: .85,
        }, [symbols("✦", "✧"), badge("Hi~", "head")], {
            spriteFrames: [{ at: 0, sprite: "chat" }, { at: .45, sprite: "full" }, { at: .9, sprite: "chat" }],
            spriteLoop: 1.4,
            backFx: [effect("spotlight")],
            auraColor: "#FFE078",
        }),
        action("u_nod", "点头赞同", "🙆", "chat", {
            offsetY: pos(.09, 8), scaleY: pos(-.08, 8), tilt: pos(-.16, 8), pivotY: .9,
        }, [badge("赞同！", "head", { color: "#6DC79B" })], {
            spriteFrames: [{ at: 0, sprite: "chat" }, { at: .35, sprite: "pass" }],
            spriteLoop: 1.1,
        }),
        action("u_headshake", "摇摇头", "🙅", "idle", {
            flip: square(1, 5.5), offsetX: sin(.09, 5.5), skewX: sin(.03, 5.5), tilt: sin(.12, 5.5),
        }, [symbols("✗", "~")]),
        action("u_shy", "害羞捂脸", "☺️", "pat", {
            skewX: sin(.03, 4.2), scaleY: sum(-.04, sin(.035, 4.2)), offsetX: sin(.05, 2.1),
        }, [symbols("♡", "✦")], {
            spriteFrames: [{ at: 0, sprite: "pat" }, { at: .7, sprite: "blink" }, { at: 1.0, sprite: "pat" }],
            spriteLoop: 1.6,
            face: "sparkle_blush",
            spriteHint: "shy",
        }),
        action("u_heart", "比心", "🫶", "thinking", {
            offsetY: jump(1.8, .25, .95, .18), scaleY: loop(1.8, [0, -.05], [.25, -.08], [.5, .09], [1.1, 0]),
        }, [prop("heartBig", "center", { scale: 1.5 })], {
            spriteFrames: [{ at: 0, sprite: "thinking" }, { at: .35, sprite: "full" }, { at: 1.0, sprite: "pass" }],
            spriteLoop: 1.8,
            face: "heart_eyes",
            backFx: [effect("pulseRing", { color: "#F49AB8" })],
            events: [sparks(1.8, ["#F49AB8", "#FFD6E5"], 8, .4)],
            spriteHint: "happy",
        }),
        action("u_dance", "小碎步跳舞", "💃", "hum", {
            flip: square(1, 3.92), offsetX: sin(.13, 3.92), offsetY: abs(-.11, 7.85), skewX: sin(.03, 7.85), tilt: sin(.14, 3.92),
        }, [symbols("♪", "♫")], {
            spriteFrames: [{ at: 0, sprite: "hum" }, { at: .4, sprite: "pass" }, { at: .8, sprite: "full" }, { at: 1.2, sprite: "pass" }],
            spriteLoop: 1.6,
            face: "headphones",
            backFx: [effect("stageWave")],
            events: [dust(.4)],
        }),
        action("u_spin", "原地转圈", "🌀", "pass", {
            flip: cos(1, 7.5), offsetY: sum(-.10, abs(-.08, 3.75)), scaleY: .08,
        }, [effect("orbit", { colors: PRISM })], {
            backFx: [effect("speedBurst")],
            flying: true,
        }),
        action("u_cheer", "加油打气", "📣", "full", {
            offsetY: jump(.75, 0, .52, .16), skewX: sin(.03, 8.37), scaleY: loop(.75, [0, -.07], [.25, .10], [.55, -.06], [.75, 0]),
        }, [prop("pompom", "hand", { scale: 1.4 }), prop("pompom", "side", { dx: -.68, dy: .14, scale: 1.4 }), badge("加油！", "head")], {
            spriteFrames: [{ at: 0, sprite: "full" }, { at: .35, sprite: "pass" }],
            spriteLoop: .75,
            face: "star_eyes",
            backFx: [effect("spotlight")],
            events: [sparks(.75, ["#FFE078", "#FF92C2"], 6, .15)],
        }),
        action("u_clap", "鼓掌", "👏", "pass", {
            offsetY: abs(-.06, 11), scaleX: abs(.065, 11), scaleY: abs(-.045, 11),
        }, [symbols("✦", "★"), effect("pulseRing", { color: "#FFE078", scale: .7 })]),
        action("u_peekaboo", "躲猫猫", "🙈", "idle", {
            offsetY: loop(3.0, [0, .24], [1.45, .26], [1.65, -.14], [1.95, -.02], [2.6, .02], [3.0, .24]), scaleY: loop(3.0, [0, -.08], [1.45, -.08], [1.68, .10], [2.1, 0], [3.0, -.08]), alpha: loop(3.0, [0, .18], [1.45, .18], [1.62, 1], [2.7, 1], [3.0, .18]),
        }, [effect("curtain"), badge("哇！", "head")], {
            spriteFrames: [{ at: 0, sprite: "blink" }, { at: 1.65, sprite: "full" }, { at: 2.3, sprite: "pass" }],
            spriteLoop: 3.0,
            face: "shock_face",
            events: [sparks(3.0, ["#FFE078", "#6AD6FF"], 6, 1.65)],
            spriteHint: "surprised",
        }),
        action("u_sneeze", "打喷嚏", "🤧", "thinking", {
            scaleY: loop(2.8, [0, 0], [.7, .06], [1.1, .10], [1.2, -.08], [1.5, .04], [2.8, 0]), tilt: loop(2.8, [0, 0], [.9, -.24], [1.18, .34], [1.6, -.04], [2.8, 0]), offsetX: loop(2.8, [0, 0], [.9, -.06], [1.2, .11], [1.8, 0], [2.8, 0]),
        }, [effect("shockLines", { anchor: "mouth" }), effect("speedBurst")], {
            spriteFrames: [{ at: 0, sprite: "thinking" }, { at: .7, sprite: "yawn" }, { at: 1.15, sprite: "error" }, { at: 1.85, sprite: "degraded" }],
            spriteLoop: 2.8,
            events: [dust(2.8, 1.18)],
        }),
        action("u_hiccup", "打嗝", "🫧", "idle", {
            offsetY: jump(1.5, 0, .26, .13), scaleY: loop(1.5, [0, .08], [.12, -.06], [.3, 0], [1.5, 0]), scaleX: loop(1.5, [0, -.04], [.12, .06], [.3, 0], [1.5, 0]),
        }, [effect("bubbles", { anchor: "mouth", count: 6 })], {
            spriteFrames: [{ at: 0, sprite: "idle" }, { at: .05, sprite: "error" }, { at: .3, sprite: "idle" }],
            spriteLoop: 1.5,
        }),
        action("u_shiver", "冷到发抖", "🥶", "idle", {
            offsetX: noise(.03, 36, 2),
            offsetY: hop([{ start: .25, end: .5, rise: .07 }, { start: .55, end: .8, rise: .06 }], 1.8),
        }, [prop("snowflake", "side")], {
            spriteFrames: [{ at: 0, sprite: "idle" }, { at: .2, sprite: "degraded" }, { at: 1.3, sprite: "stretch" }],
            spriteLoop: 1.8,
            backFx: [effect("windGust")],
        }),
        action("u_sweat", "紧张流汗", "😅", "error", {
            scaleY: -.06, skewX: sin(.05, 22), offsetX: noise(.012, 26, 9),
        }, [effect("sweat", { anchor: "head", count: 4 })], {
            face: "sweat_face",
            tint: "saturate(0.75) brightness(0.95)",
        }),
        action("u_sulk", "生闷气", "😤", "error", {
            flip: loop(4.0, [0, -1], [3.1, -1], [3.35, 1], [3.75, 1], [4.0, -1]), scaleX: sum(.055, sin(.025, 4)), scaleY: -.035, offsetX: -.06,
        }, [badge("哼！", "side", { color: "#E2556A" })], {
            backFx: [effect("steam", { anchor: "head", color: "#E2556A", count: 4 })],
            spriteHint: "angry",
        }),
        action("u_wonder", "好奇张望", "🤔", "thinking", {
            flip: loop(3.6, [0, 1], [1.6, 1], [1.8, -1], [3.4, -1], [3.6, 1]), offsetX: loop(3.6, [0, -.10], [1.5, -.10], [1.9, .10], [3.3, .10], [3.6, -.10]),
        }, [symbols("?", "!")], {
            spriteFrames: [{ at: 0, sprite: "thinking" }, { at: 1.8, sprite: "idle" }],
            spriteLoop: 3.6,
        }),
        action("u_idea", "灵光一闪", "💡", "thinking", {
            offsetY: jump(2.4, .4, 1.05, .17), scaleY: loop(2.4, [0, -.08], [.42, .10], [.8, .05], [2.4, 0]),
        }, [prop("bulb", "head", { scale: 1.5 })], {
            spriteFrames: [{ at: 0, sprite: "thinking" }, { at: .45, sprite: "full" }],
            spriteLoop: 2.4,
            face: "star_eyes",
            auraColor: "#FFE078",
            backFx: [effect("spotlight"), effect("pulseRing", { anchor: "head", color: "#FFE078" })],
            events: [sparks(2.4, ["#FFE078", "#FFF4B8"], 8, .45)],
        }),
        action("u_stargaze", "望星空", "🌌", "thinking", {
            tilt: -.22, pivotY: .85, offsetY: sin(-.02, 1.2),
        }, [prop("telescope", "floor")], {
            backFx: [effect("starfield")],
        }),
        action("u_meditate", "冥想", "🧘", "hum", {
            offsetY: sum(-.16, sin(.035, 1.8)), scaleY: sin(.03, 1.8),
        }, [effect("orbit", { colors: ["#B9E6D3", "#FFF0B6"], count: 6 })], {
            face: "sleep_eyes",
            auraColor: "#B9E6D3",
            backFx: [effect("zenLotus")],
            flying: true,
        }),
        action("u_doze", "打瞌睡点头", "😪", "idle", {
            tilt: loop(2.8, [0, 0], [1.85, .28], [1.98, -.14], [2.35, 0], [2.8, 0]), offsetY: loop(2.8, [0, 0], [1.85, .07], [1.98, -.09], [2.35, 0], [2.8, 0]), pivotY: .95,
        }, [effect("zzz", { anchor: "head", count: 2 }), effect("shockLines", { anchor: "head" })], {
            spriteFrames: [{ at: 0, sprite: "idle" }, { at: .4, sprite: "blink" }, { at: 1.95, sprite: "error" }, { at: 2.3, sprite: "yawn" }],
            spriteLoop: 2.8,
            spriteHint: "sleep",
        }),
    ];

    const exclusive = {
        codex: [
            action("codex_typing", "狂敲键盘", "⌨️", "running", {
                offsetY: abs(-.03, 20), tilt: sin(.06, 14),
            }, [prop("laptop", "floor", { scale: 1.45 }), symbols("{ }", "</>")], {
                face: "glasses_glint",
                backFx: [effect("codeRain")],
            }),
            action("codex_meeting", "开会点头", "🗓", "chat", {
                offsetY: pos(.07, 6.5), tilt: pos(-.14, 6.5), scaleY: pos(-.08, 6.5),
            }, [badge("收到，对齐一下", "head")], {
                spriteFrames: [{ at: 0, sprite: "chat" }, { at: .6, sprite: "thinking" }],
                spriteLoop: 1.8,
                face: "headphones",
            }),
            action("codex_deadline", "赶 DDL", "🔥", "error", {
                offsetX: noise(.045, 22, 3), tilt: sin(.14, 16), offsetY: abs(-.05, 16),
            }, [prop("flame", "head", { scale: 1.4 }), prop("clock", "side", { scale: 1.35 })], {
                spriteFrames: [{ at: 0, sprite: "error" }, { at: .4, sprite: "running" }],
                spriteLoop: .8,
                face: "angry_brow",
                tint: "saturate(1.32) contrast(1.06)",
                auraColor: "#FF8A4C",
                backFx: [effect("fireRing"), effect("speedBurst")],
                events: [sparks(.6, ["#FF8A4C", "#FFD872"], 6)],
            }),
            action("codex_review", "代码审查", "🔍", "thinking", {
                scaleX: sum(.065, sin(.025, 1.8)), scaleY: sum(.065, sin(.025, 1.8)), offsetX: sin(.08, 1.8), tilt: sin(.10, 1.8),
            }, [
                prop("magnifier", "hand", { scale: 1.5 }), effect("symbols", { glyphs: ["✓", "✗"], colors: ["#5DB884", "#E2556A"] }),
            ], {
                face: "glasses_glint",
            }),
            action("codex_debug", "抓 Bug", "🐛", "thinking", {
                offsetX: loop(1.8, [0, -.10], [.45, -.12], [.85, .14], [1.3, .10], [1.8, -.10]), offsetY: jump(1.8, .48, .9, .15),
            }, [prop("bug", "floor", { scale: 1.45 })], {
                spriteFrames: [{ at: 0, sprite: "thinking" }, { at: .55, sprite: "running" }, { at: .95, sprite: "pass" }],
                spriteLoop: 1.8,
                events: [dust(1.8, .9)],
            }),
            action("codex_kpi", "汇报 KPI", "📈", "full", {
                scaleY: sum(.055, pos(.045, 3)), tilt: -.12, offsetY: -.04,
            }, [prop("barChart", "side", { scale: 1.5 })], {
                face: "sunglasses",
                auraColor: "#FFD872",
                backFx: [effect("spotlight")],
            }),
            action("codex_overtime", "加班中", "🌙", "yawn", {
                tilt: sum(.04, sin(.035, 1.2)), offsetY: sum(.03, sin(.025, 1.2)),
            }, [prop("laptop", "floor"), badge("22:00", "side")], {
                spriteFrames: [{ at: 0, sprite: "yawn" }, { at: 1.4, sprite: "degraded" }],
                spriteLoop: 2.8,
                face: "sweat_face",
                tint: "brightness(0.84) saturate(0.8)",
                backFx: [effect("starfield")],
            }),
            action("codex_payday", "发工资啦", "💰", "full", {
                offsetY: hop([{ start: .05, end: .55, rise: .17 }, { start: .62, end: 1.20, rise: .21 }], 1.4),
                flip: loop(1.4, [0, 1], [.8, 1], [.94, -1], [1.10, 1]),
            }, [rain("coin", 14)], {
                spriteFrames: [{ at: 0, sprite: "full" }, { at: .4, sprite: "pass" }],
                spriteLoop: 1.4,
                face: "star_eyes",
                auraColor: "#FFD76F",
                backFx: [effect("spotlight")],
                events: [sparks(1.4, ["#FFD76F", "#FFF0A3"], 10, .2)],
                flying: true,
            }),
            action("codex_email", "回邮件", "✉️", "chat", {
                offsetX: loop(1.4, [0, -.07], [.55, .10], [1.1, 0], [1.4, -.07]),
            }, [prop("envelope", "hand", { scale: 1.4 }), effect("trail")], {
                spriteFrames: [{ at: 0, sprite: "chat" }, { at: .5, sprite: "running" }],
                spriteLoop: 1.4,
            }),
            action("codex_donut", "下午茶摸鱼", "🍩", "hum", {
                tilt: sin(.16, 3.2), scaleY: abs(.08, 3.2), offsetY: abs(-.04, 3.2),
            }, [prop("donut", "mouth", { scale: 1.45 }), effect("steam", { anchor: "mouth" })], {
                face: "sparkle_blush",
            }),
        ],
        gemini: [
            action("gemini_hat", "帽子变兔子", "🎩", "thinking", {
                offsetY: jump(2.4, .75, 1.4, .16), tilt: loop(2.4, [0, -.14], [.8, .16], [1.4, 0], [2.4, -.14]),
            }, [prop("topHat", "side", { scale: 1.45 }), prop("rabbit", "side", { dy: -.14, scale: 1.4 })], {
                spriteFrames: [{ at: 0, sprite: "thinking" }, { at: .75, sprite: "dragging" }, { at: 1.25, sprite: "full" }],
                spriteLoop: 2.4,
                face: "smug_grin",
                backFx: [effect("magicCircle", { colors: PRISM })],
                events: [sparks(2.4, PRISM, 10, 1.15)],
            }),
            action("gemini_cards", "扑克魔术", "🃏", "chat", {
                flip: square(1, 3.2), tilt: sin(.08, 6.4), offsetY: abs(-.05, 6.4),
            }, [prop("cards", "hand", { scale: 1.5 })], {
                face: "smug_grin",
                backFx: [effect("speedBurst", { colors: PRISM })],
            }),
            action("gemini_prism", "棱镜分光", "🔮", "thinking", {
                offsetY: sum(-.14, sin(.04, 2.2)), spin: sin(.18, 1.6), pivotY: .5,
            }, [prop("prism", "hand", { scale: 1.45 }), effect("beam", { colors: PRISM })], {
                auraColor: "#D680FF",
                backFx: [effect("magicCircle", { colors: PRISM })],
                flying: true,
            }),
            action("gemini_teleport", "瞬移", "✨", "dragging", {
                alpha: loop(2.2, [0, 1], [.35, 0], [.75, 0], [1.0, 1], [1.5, 1], [1.85, 0], [2.05, 0], [2.2, 1]),
                offsetX: loop(2.2, [0, -.16], [.55, -.16], [.56, .16], [1.92, .16], [1.93, -.16], [2.2, -.16]),
            }, [], {
                spriteFrames: [{ at: 0, sprite: "dragging" }, { at: .27, sprite: "blink" },
                    { at: .92, sprite: "dragging" }, { at: 1.78, sprite: "blink" }, { at: 2.08, sprite: "dragging" }],
                spriteLoop: 2.2,
                backFx: [effect("magicCircle", { colors: PRISM, scale: .8 })],
                events: [sparks(2.2, PRISM, 10, .35), sparks(2.2, PRISM, 8, .85),
                    sparks(2.2, PRISM, 8, 1.85), sparks(2.2, PRISM, 8, 2.05)],
                flying: true,
            }),
            action("gemini_mirror", "分身术", "👯", "pass", {
                offsetX: sin(.09, 3.2), offsetY: abs(-.08, 6.4), flip: square(1, 3.2),
            }, [effect("orbit", { colors: PRISM, count: 4 })], {
                backFx: [effect("clones", { mode: "mirror" })],
            }),
            action("gemini_comet", "骑彗星", "☄️", "dragging", {
                offsetY: sum(-.18, sin(.05, 2.8)), offsetX: sin(.14, 1.4), spin: sum(-.18, sin(.10, 1.4)), pivotY: .5,
            }, [prop("comet", "floor", { scale: 1.5 })], {
                face: "star_eyes",
                backFx: [effect("starfield"), effect("trail", { colors: PRISM })],
                flying: true,
            }),
            action("gemini_catpaw", "招财猫爪", "🐾", "pat", {
                tilt: sin(.22, 6.2), offsetY: abs(-.05, 6.2),
            }, [prop("paw", "hand", { scale: 1.5 }), rain("coin", 6)], {
                face: "smug_grin",
                auraColor: "#FFE078",
            }),
            action("gemini_rainbow", "彩虹桥", "🌈", "pass", {
                offsetX: sin(.16, 3.14), offsetY: abs(-.19, 3.14), tilt: cos(.22, 3.14), pivotY: .6,
            }, [symbols("✦", "✧")], {
                spriteFrames: [{ at: 0, sprite: "pass" }, { at: .9, sprite: "full" }],
                spriteLoop: 2.0,
                backFx: [effect("rainbowArch")],
                events: [sparks(1.0, PRISM, 6)],
                flying: true,
            }),
            action("gemini_translate", "多语问候", "🌐", "chat", {
                flip: cos(1, 2.6), offsetY: abs(-.06, 5.2),
            }, [effect("badge", { anchor: "head", texts: ["你好！", "Hello!", "こんにちは!", "Bonjour!"], cycle: 1.1 })], {
                backFx: [effect("pulseRing", { colors: PRISM })],
            }),
            action("gemini_dream", "星梦漂浮", "💫", "yawn", {
                offsetY: sum(-.16, sin(.04, 1.4)), tilt: sin(.10, 1.0),
            }, [prop("moon", "floor", { scale: 1.5 }), effect("zzz", { colors: PRISM })], {
                face: "mask_sleep",
                tint: "brightness(0.88) saturate(0.95)",
                backFx: [effect("starfield")],
                flying: true,
            }),
        ],
        claude: [
            action("claude_write", "写信", "✒️", "thinking", {
                tilt: sum(.10, sin(.05, 5.5)), offsetY: .04,
            }, [prop("quill", "hand", { scale: 1.45 }), prop("paper", "floor", { scale: 1.45 })], {
                face: "glasses_glint",
            }),
            action("claude_garden", "浇花", "🌷", "hum", {
                tilt: -.24, offsetX: -.06, pivotY: .95,
            }, [prop("wateringCan", "hand", { scale: 1.45 }), prop("flower", "floor", { scale: 1.55 }), rain("drops", 5, ["#9BE5FF", "#BFE4FA"])]),
            action("claude_knit", "织围巾", "🧶", "hum", {
                tilt: sin(.11, 4.4), scaleX: sin(.06, 4.4), offsetY: abs(-.025, 4.4),
            }, [prop("yarn", "floor", { scale: 1.55 }), prop("scarf", "hand")], {
                backFx: [effect("pulseRing", { color: "#F7C1D4", scale: .85 })],
            }),
            action("claude_clawd_dance", "和 Clawd 跳舞", "🦀", "pass", {
                offsetX: sin(.12, 3.5), offsetY: abs(-.12, 7.0), flip: square(1, 3.5), tilt: sin(.16, 3.5),
            }, [prop("clawd", "floor", { scale: 1.55 }), symbols("♪", "♫")], {
                spriteFrames: [{ at: 0, sprite: "pass" }, { at: .6, sprite: "hum" }, { at: 1.2, sprite: "full" }],
                spriteLoop: 1.8,
                backFx: [effect("stageWave")],
                events: [dust(.45)],
            }),
            action("claude_poem", "吟诗", "📜", "chat", {
                tilt: sin(.20, 2.2), offsetY: abs(-.03, 4.4), pivotY: .9,
            }, [effect("badge", { anchor: "head", texts: ["春眠不觉晓", "处处闻啼鸟", "夜来风雨声"], cycle: 1.5 })], {
                backFx: [rain("petals", 8, ["#F7B9D0", "#FFD6E5"])],
            }),
            action("claude_deep", "深度思考", "💭", "thinking", {
                offsetY: sum(-.07, sin(.025, 1.4)), tilt: -.10,
            }, [effect("thoughtBubble", { anchor: "head", scale: 1.35 })], {
                face: "glasses_glint",
                backFx: [effect("zenLotus", { color: "#D9CDF6" })],
                flying: true,
            }),
            action("claude_sorry", "抱歉深鞠躬", "🙇", "error", {
                tilt: loop(3.0, [0, 0], [.55, -.42], [1.95, -.42], [2.55, 0], [3.0, 0]), offsetY: loop(3.0, [0, 0], [.55, .10], [1.95, .10], [2.55, 0], [3.0, 0]), scaleY: loop(3.0, [0, 0], [.55, -.08], [1.95, -.08], [2.55, 0], [3.0, 0]), pivotY: .92,
            }, [badge("非常抱歉！", "head")], {
                spriteFrames: [{ at: 0, sprite: "error" }, { at: .6, sprite: "blink" }, { at: 2.2, sprite: "chat" }],
                spriteLoop: 3.0,
                face: "sweat_face",
            }),
            action("claude_hug", "拥抱", "🤗", "pat", {
                scaleX: sum(.05, pos(.06, 2.4)), scaleY: sum(.04, pos(.055, 2.4)), offsetY: pos(-.05, 2.4),
            }, [prop("heartBig", "center", { scale: 1.6 })], {
                face: "heart_eyes",
                auraColor: "#F7B9D0",
                backFx: [effect("pulseRing", { color: "#F7B9D0" })],
            }),
            action("claude_stars", "数星星", "⭐", "yawn", {
                offsetX: sin(.10, 1.1), tilt: sum(-.14, sin(.08, 2.2)), offsetY: abs(-.04, 2.2),
            }, [prop("clawd", "floor")], {
                backFx: [effect("constellation")],
            }),
            action("claude_cookie", "烤饼干", "🍪", "hum", {
                offsetY: abs(-.08, 3.9), tilt: sin(.12, 3.9),
            }, [prop("cookie", "hand", { scale: 1.5 }), effect("steam", { anchor: "hand" })], {
                spriteFrames: [{ at: 0, sprite: "hum" }, { at: .7, sprite: "full" }],
                spriteLoop: 1.6,
                face: "sparkle_blush",
                auraColor: "#FFD89B",
            }),
        ],
    };

    function mood(id, label, short, group, icon, sprite, channels, fx, options = {}) {
        return { ...action(id, label, icon, sprite, channels, fx, options), short, group };
    }

    const moods = [
        mood("happy", "开开心心", "开心", "positive", "😊", "pass", {
            flip: square(1, 2.6), offsetY: abs(-.10, 5.2), tilt: sin(.14, 5.2),
        }, [symbols("♪", "✦")], {
            spriteFrames: [{ at: 0, sprite: "pass" }, { at: .6, sprite: "full" }],
            spriteLoop: 1.2,
            auraColor: "#FFE078",
            backFx: [effect("stageWave")],
            spriteHint: "happy",
        }),
        mood("excited", "超级兴奋", "兴奋", "positive", "🎉", "full", {
            offsetY: hop([{ start: 0, end: .32, rise: .11 }, { start: .39, end: .73, rise: .15 },
                { start: .8, end: 1.23, rise: .20 }], 1.3),
            flip: square(1, 4.83), tilt: sin(.10, 9.66),
        }, [effect("confetti")], {
            face: "star_eyes",
            tint: "brightness(1.12) saturate(1.22)",
            auraColor: "#FF92C2",
            backFx: [effect("speedBurst", { colors: PRISM })],
            events: [sparks(1.3, PRISM, 8, .15)],
            flying: true,
            spriteHint: "happy",
        }),
        mood("shy", "有点害羞", "害羞", "positive", "☺️", "pat", {
            scaleX: -.075, scaleY: -.07, offsetY: .06, tilt: sum(-.10, noise(.06, 4, 4)),
        }, [], {
            face: "sparkle_blush",
            auraColor: "#F7B9D0",
            backFx: [effect("pulseRing", { color: "#F7B9D0", scale: .85 })],
            spriteHint: "shy",
        }),
        mood("proud", "得意洋洋", "得意", "positive", "🌟", "full", {
            scaleY: .10, tilt: -.14, offsetY: -.04,
        }, [effect("orbit", { color: GOLD })], {
            face: "crown",
            tint: "brightness(1.06) saturate(1.12)",
            auraColor: "#FFD872",
            backFx: [effect("spotlight")],
        }),
        mood("love", "满心喜欢", "喜欢", "positive", "💕", "pat", {
            tilt: sin(.16, 2.4), scaleY: sin(.06, 4.8), offsetY: abs(-.05, 2.4),
        }, [rain("hearts", 10, ["#F49AB8", "#FFC7DA"])], {
            face: "heart_eyes",
            auraColor: "#F49AB8",
            backFx: [effect("pulseRing", { color: "#F49AB8" })],
        }),
        mood("calm", "心平气和", "平静", "calm", "🌿", "idle", {
            skewX: sin(.03, 1.3), offsetY: sin(-.025, 1.3),
        }, [effect("pulseRing", { color: "#D9E9E5", scale: .9 })], {
            auraColor: "#B9E6D3",
            backFx: [rain("petals", 8, ["#F7C1D4", "#FFF0B6", "#B9E6D3"])],
        }),
        mood("focused", "专注模式", "专注", "calm", "🎯", "thinking", {
            tilt: sin(.025, 1.4), offsetY: sin(-.02, 1.4),
        }, [prop("laptop", "floor", { scale: 1.25 })], {
            face: "glasses_glint",
            auraColor: "#7AD8F5",
            backFx: [effect("magicCircle", { colors: ["#7AD8F5", "#B9E6D3"] })],
        }),
        mood("curious", "好奇宝宝", "好奇", "calm", "🔎", "thinking", {
            scaleX: sum(.07, sin(.04, 1.6)), scaleY: sum(.07, sin(.04, 1.6)), tilt: sin(.22, 1.6), offsetY: -.04,
        }, [prop("magnifier", "hand", { scale: 1.4 }), symbols("?", "?")]),
        mood("zen", "佛系躺平", "佛系", "calm", "🧘", "hum", {
            offsetY: sum(-.06, sin(.025, 1.2)), tilt: sin(.055, 1.2),
        }, [effect("cloudPad"), badge("随缘～", "head")], {
            spriteFrames: [{ at: 0, sprite: "hum" }, { at: 1.8, sprite: "blink" }, { at: 2.2, sprite: "hum" }],
            spriteLoop: 3.6,
            flying: true,
            auraColor: "#B9E6D3",
            backFx: [effect("zenLotus")],
        }),
        mood("sleepy", "困困的", "困倦", "low", "😴", "yawn", {
            offsetY: sum(-.05, sin(.03, 1.1)), tilt: sin(.14, 1.1),
        }, [effect("zzz", { count: 3 })], {
            face: "mask_sleep",
            tint: "brightness(0.86) saturate(0.85)",
            spriteHint: "sleep",
        }),
        mood("bored", "好无聊", "无聊", "low", "😐", "idle", {
            offsetY: sum(.04, jump(4, 2.15, 2.75, .07)),
            tilt: loop(4, [0, 0], [1.65, .11], [2.15, .11], [2.75, -.04], [4, 0]), scaleY: sin(.035, 1.57),
        }, [badge("好无聊…", "head")], {
            face: "sweat_face",
        }),
        mood("confused", "一脸困惑", "困惑", "low", "😵‍💫", "degraded", {
            tilt: loop(2.8, [0, -.32], [1.2, -.32], [1.5, .32], [2.6, .32], [2.8, -.32]), pivotY: .8,
        }, [symbols("?", "？")], {
            face: "spiral_eyes",
        }),
        mood("sad", "有点低落", "低落", "low", "😢", "degraded", {
            scaleY: -.08, scaleX: -.06, offsetY: .08, tilt: -.10,
        }, [], {
            face: "tears",
            tint: "saturate(0.50) brightness(0.88)",
            backFx: [effect("stormCloud")],
            spriteHint: "sad",
        }),
        mood("angry", "气鼓鼓", "生气", "low", "😤", "error", {
            offsetY: abs(-.08, 12), scaleX: sum(.045, abs(.05, 12)), scaleY: -.02, offsetX: noise(.02, 24, 5),
        }, [effect("steam", { anchor: "head", color: "#E2556A" })], {
            face: "angry_brow",
            tint: "saturate(1.38) contrast(1.08)",
            auraColor: "#E2556A",
            backFx: [effect("fireRing")],
            events: [dust(.5)],
            spriteHint: "angry",
        }),
        mood("scared", "吓一跳", "害怕", "low", "😨", "error", {
            offsetY: sum(jump(1.4, 0, .35, .11), noise(.012, 28, 6)), offsetX: noise(.022, 32, 6),
        }, [effect("sweat", { count: 1 })], {
            face: "shock_face",
            backFx: [effect("speedBurst")],
            flying: true,
            spriteHint: "surprised",
        }),
        mood("cold", "好冷呀", "好冷", "low", "❄️", "yawn", {
            scaleX: -.04, scaleY: -.04, tilt: sin(.04, 2.2),
        }, [prop("cup", "mouth", { scale: 1.3 }), effect("steam", { anchor: "mouth", color: "#FFFFFF" }),
            rain("snowflake", 8, ["#E6F6FF", "#BFE4FA"])], {
            auraColor: "#BFE4FA",
        }),
        mood("hot", "热化了", "好热", "low", "☀️", "yawn", {
            offsetY: sin(.015, 1.6), tilt: sin(.06, 1.6),
        }, [prop("fan", "hand", { scale: 1.35 }), prop("popsicle", "side", { dy: .12, scale: 1.2 }),
            effect("sweat", { count: 1 })], {
            face: "sparkle_blush",
            auraColor: "#FFD872",
            backFx: [effect("heatWave")],
        }),
        mood("sick", "不太舒服", "不适", "low", "🤒", "degraded", {
            tilt: sin(.16, 1.2), offsetY: .05, scaleY: -.08,
        }, [symbols("~")], {
            face: "fever_patch",
            tint: "saturate(0.55) hue-rotate(46deg) brightness(0.94)",
        }),
    ];

    const states = [
        action("s_drag_panic", "慌张拖拽", "😰", "dragging", {
            spin: sin(.35, 16), offsetX: sin(.04, 16), pivotY: .35,
        }, [effect("sweat", { count: 4 })], {
            face: "shock_face",
            backFx: [effect("speedBurst")],
        }),
        action("s_dizzy", "转晕了", "💫", "degraded", {
            spin: sin(.28, 3.6), offsetX: sin(.09, 3.6), offsetY: cos(.04, 3.6), pivotY: .55,
        }, [effect("orbit", { color: GOLD, count: 6 }), symbols("@", "✦")], {
            face: "spiral_eyes",
        }),
        action("s_splat", "摔扁了", "💥", "degraded", {
            scaleY: keys([[0, -.08], [.22, .06], [.58, 0]]),
            scaleX: keys([[0, .04], [.22, .06], [.58, 0]]),
            offsetY: keys([[0, .09], [.15, .06], [.35, -.08], [.65, 0]]),
        }, [effect("shockLines", { anchor: "floor" }), symbols("✦", "✧")], {
            face: "spiral_eyes",
            backFx: [effect("puddleMelt")],
            events: [dust(9)],
        }),
        action("s_surprise", "惊喜", "❗", "full", {
            offsetY: jump(9, 0, .42, .20), scaleY: keys([[0, .11], [.2, .07], [.5, -.07], [.8, 0]]),
        }, [badge("！", "head")], {
            face: "shock_face",
            backFx: [effect("speedBurst")],
            spriteHint: "surprised",
        }),
        action("s_tickle", "挠痒痒", "😆", "pat", {
            skewX: sin(.03, 15), tilt: sin(.20, 15), offsetX: noise(.04, 20, 7), offsetY: abs(-.07, 15),
        }, [symbols("哈", "嘻")], {
            spriteFrames: [{ at: 0, sprite: "pat" }, { at: .25, sprite: "pass" }],
            spriteLoop: .5,
            face: "sparkle_blush",
        }),
        action("s_hold", "被抱住", "🤲", "dragging", {
            offsetY: sum(-.10, sin(.03, 2.5)), scaleX: .04, scaleY: -.05, tilt: sin(.08, 2.5),
        }, [effect("blush")], {
            face: "heart_eyes",
            auraColor: "#F7B9D0",
            flying: true,
        }),
        action("s_stare", "盯着看", "👀", "thinking", {
            scaleX: .10, scaleY: .10, offsetY: -.05, tilt: sin(.04, .9),
        }, [symbols("·", "…")], {
            face: "glasses_glint",
        }),
        action("s_pat_shy", "摸摸害羞", "☺️", "pat", {
            tilt: sum(.22, sin(.06, 5)), scaleY: -.08, pivotY: .90,
        }, [rain("petals", 6, ["#F49AB8", "#FFC7DA"])], {
            face: "heart_eyes",
            spriteHint: "shy",
        }),
        action("s_pat_melt", "摸到融化", "🥰", "pat", {
            offsetY: sum(-.04, sin(.025, 2)), tilt: sin(.08, 2),
            scaleX: sin(.045, 2), scaleY: sin(.06, 2),
        }, [effect("cloudPad"), rain("hearts", 10, ["#F49AB8", "#FFC7DA"])], {
            face: "sparkle_blush",
            auraColor: "#F49AB8",
            backFx: [effect("puddleMelt")],
        }),
        action("s_chat_typing", "正在输入", "⌨️", "chat", {
            tilt: sum(.10, sin(.05, 4)), offsetX: .04,
        }, [effect("badge", { anchor: "head", texts: ["·", "··", "···"], cycle: .45 })]),
        action("s_chat_answer", "正在回答", "💬", "chat", {
            offsetY: abs(-.05, 10), scaleY: abs(.06, 10), tilt: sin(.09, 5),
        }, [symbols("…", "✦")], {
            auraColor: "#6AD6FF",
        }),
        action("s_chat_error", "聊天出错", "😅", "error", {
            tilt: decay(.24, 16, 2.2, 1.8), offsetX: decay(.05, 18, 2.2, 1.8),
        }, [badge("网络开小差", "head", { color: "#E2556A" })], {
            face: "sweat_face",
            tint: "saturate(0.7)",
        }),
        action("s_focus_start", "开始专注", "🎯", "full", {
            offsetY: jump(9, .08, .55, .16),
        }, [badge("专注开工！", "head")], {
            face: "headphones",
            backFx: [effect("spotlight")],
        }),
        action("s_focus_loop", "专注中", "💻", "running", {
            offsetY: abs(-.025, 10), tilt: sin(.035, 10),
        }, [prop("laptop", "floor", { scale: 1.35 })], {
            face: "headphones",
            backFx: [effect("codeRain")],
        }),
        action("s_focus_sprint", "专注冲刺", "🔥", "running", {
            offsetY: abs(-.06, 20), offsetX: sin(.04, 20),
        }, [prop("clock", "side", { scale: 1.4 })], {
            face: "angry_brow",
            tint: "saturate(1.25)",
            backFx: [effect("fireRing"), effect("speedBurst")],
        }),
        action("s_focus_paused", "专注暂停", "⏸", "thinking", {
            tilt: -.14, offsetY: sin(-.02, 1.4),
        }, [badge("等你回来…", "head")], {
            backFx: [effect("pulseRing", { color: "#CBD8F3", scale: .8 })],
        }),
        action("s_short_break", "短暂休息", "☕", "stretch", {
            scaleY: sin(.105, 2.2), tilt: sin(.16, 1.1),
        }, [prop("cup", "hand", { scale: 1.35 }), symbols("♪", "✦")], {
            face: "headphones",
            backFx: [effect("stageWave")],
        }),
        action("s_nap", "小睡片刻", "💤", "yawn", {
            offsetY: sum(-.10, sin(.035, 1.0)), spin: sin(.12, .8), pivotY: .5,
        }, [prop("pillow", "floor", { scale: 1.4 }), effect("zzz", { count: 2 })], {
            face: "mask_sleep",
            backFx: [effect("zenLotus", { color: "#CBD8F3" })],
            flying: true,
            spriteHint: "sleep",
        }),
        action("s_session_done", "完成一轮", "🏅", "pass", {
            offsetY: hop([{ start: .1, end: .65, rise: .18 }, { start: .85, end: 1.45, rise: .16 }], 2.0), flip: square(1, 3.14),
        }, [rain("coin", 10)], {
            spriteFrames: [{ at: 0, sprite: "pass" }, { at: .7, sprite: "full" }],
            spriteLoop: 2.0,
            face: "crown",
            auraColor: "#FFD872",
            backFx: [effect("spotlight")],
            events: [sparks(2.0, [GOLD, "#FF92C2"], 10)],
            spriteHint: "happy",
        }),
        action("s_remind_water", "喝水提醒", "💧", "hum", {
            tilt: pos(.22, 3.2), offsetY: pos(-.04, 3.2),
        }, [prop("cup", "mouth", { scale: 1.5 }), effect("bubbles", { anchor: "mouth", count: 5 }), badge("喝口水～", "head")], {
            auraColor: "#6AD6FF",
        }),
        action("s_remind_eye", "护眼提醒", "👀", "thinking", {
            flip: square(1, 1.2), offsetX: sin(.08, 1.2), tilt: sin(.10, 1.2),
        }, [rain("petals", 6, ["#7ED3A3", "#B9E6D3"]), badge("远眺一下～", "head")], {
            auraColor: "#B9E6D3",
            backFx: [effect("rainbowArch")],
        }),
        action("s_remind_stretch", "伸展提醒", "🤸", "stretch", {
            scaleY: sin(.10, 3.5), skewX: sin(.03, 1.75), tilt: sin(.22, 1.75),
        }, [symbols("1", "2"), badge("起来动动！", "head")], {
            spriteFrames: [{ at: 0, sprite: "stretch" }, { at: .9, sprite: "full" }],
            spriteLoop: 1.8,
        }),
        action("s_bored", "等得无聊", "😐", "idle", {
            flip: square(1, 1.6), offsetX: sin(.15, 1.6), offsetY: abs(-.04, 6.4),
        }, [symbols("…", "~")]),
        action("s_sleepy", "犯困", "🥱", "yawn", {
            tilt: sum(.14, sin(.09, 1.0)), scaleY: sin(.06, 1.0), offsetY: .04,
        }, [effect("zzz", { count: 2 })], {
            face: "sleep_eyes",
            tint: "brightness(0.90)",
            spriteHint: "sleep",
        }),
        action("s_asleep", "睡着了", "😴", "yawn", {
            tilt: sum(.09, sin(.025, .9)), offsetY: sum(.05, sin(.022, .9)),
        }, [prop("pillow", "floor", { scale: 1.5 }), effect("blanket"), effect("zzz", { count: 4 })], {
            spriteFrames: [{ at: 0, sprite: "blink" }],
            tint: "brightness(0.82) saturate(0.82)",
            backFx: [effect("starfield")],
            spriteHint: "sleep",
        }),
        action("s_wake", "睡醒啦", "🌤️", "yawn", {
            scaleY: keys([[0, -.08], [.55, .11], [1.1, .05], [1.4, 0]]), offsetY: keys([[0, .06], [.55, -.10], [1.1, 0]]),
        }, [symbols("✦", "✧")], {
            spriteFrames: [{ at: 0, sprite: "yawn" }, { at: .5, sprite: "stretch" }, { at: 1.0, sprite: "full" }],
            spriteLoop: 0,
            auraColor: "#FFE078",
            backFx: [effect("spotlight")],
        }),
        action("s_late_night", "深夜提醒", "🌙", "yawn", {
            offsetY: sum(-.06, sin(.02, 1.0)), tilt: sin(.12, 1.0),
        }, [prop("lantern", "hand"), badge("早点睡哦", "head")], {
            face: "mask_sleep",
            tint: "brightness(0.82) saturate(0.85)",
            backFx: [effect("starfield")],
        }),
        action("s_gift", "收到礼物", "🎁", "pass", {
            offsetY: abs(-.11, 5.2), tilt: sin(.14, 5.2),
        }, [prop("giftBox", "floor", { scale: 1.55 }), badge("新版本！", "head")], {
            spriteFrames: [{ at: 0, sprite: "pass" }, { at: .5, sprite: "full" }],
            spriteLoop: 1.2,
            face: "star_eyes",
            auraColor: "#FF92C2",
            backFx: [effect("spotlight")],
            events: [sparks(1.2, PRISM, 6)],
        }),
        action("s_downloading", "下载中", "⬇️", "running", {
            offsetY: sum(-.06, sin(.03, 5)), scaleY: sin(.06, 5),
        }, [badge("下载中…", "head")], {
            backFx: [effect("codeRain"), effect("pulseRing", { anchor: "center" })],
            flying: true,
        }),
        action("s_offline", "离线了", "📴", "error", {
            scaleY: -.08, offsetY: .05, tilt: -.12,
        }, [badge("已离线", "head")], {
            face: "sweat_face",
            tint: "saturate(0.45) brightness(0.88)",
            backFx: [effect("stormCloud")],
        }),
        action("s_enter", "闪亮登场", "✨", "pass", {
            alpha: keys([[0, 0], [.26, 1]]),
            offsetY: hop([{ start: .02, end: .63, rise: .18 }, { start: .72, end: 1.25, rise: .10 }], 9),
            flip: keys([[0, -1], [.20, -1], [.4, 1]]),
        }, [effect("confetti", { count: 12, speed: 1.5 })], {
            face: "star_eyes",
            backFx: [effect("magicCircle")],
            events: [sparks(9, null, 10)],
        }),
        action("s_hello", "你好呀", "👋", "chat", {
            scaleX: .10, scaleY: .10, tilt: sin(.22, 6), offsetY: abs(-.07, 6),
        }, [badge("Hi~ 欢迎回来", "head")], {
            spriteFrames: [{ at: 0, sprite: "chat" }, { at: .4, sprite: "full" }],
            spriteLoop: 1.2,
            auraColor: "#FFE078",
        }),
    ];

    const ids = (entries) => Object.freeze(entries.map(({ id }) => id));
    const SHARED_IDS = ids(shared);
    const EXCLUSIVE_IDS = ids(Object.values(exclusive).flat());
    const MOOD_IDS = ids(moods);
    const STATE_IDS = ids(states);
    const lowWeight = new Set(["u_sweat", "u_sulk", "u_shiver", "u_sneeze"]);
    const interactionTags = ["idle", "interact"];

    function register(entries, category, scope, tags) {
        const definitions = {};
        for (const {
            id, label, icon, sprite, channels, fx, events, flying,
            backFx, face, tint, auraColor, spriteFrames, spriteLoop, spriteHint,
        } of entries) {
            const motion = category === "mood" ? `m_${id}` : id;
            motions.defineMotion(motion, { channels, events, flying });
            definitions[id] = {
                label, icon, sprite, motion, fx, category, scope, tags,
                weight: lowWeight.has(id) ? .4 : 1,
                backFx, face, tint, auraColor, spriteFrames, spriteLoop, spriteHint,
            };
        }
        art.registerActions(definitions);
    }

    register(shared, "shared", "shared", interactionTags);
    register(moods, "mood", "shared", ["mood"]);
    register(states, "state", "shared", ["state"]);

    for (const [id, entries] of Object.entries(exclusive)) {
        register(entries, "signature", id, interactionTags);
        const character = art.PET_CHARACTERS[id];
        character.signatureActions = [...character.signatureActions, ...ids(entries)];
        character.idleActions = [...new Set([...character.idleActions, ...ids(entries), ...SHARED_IDS])];
    }

    const legacyGroups = { idle: "calm", full: "positive", pass: "positive", degraded: "low", stretch: "calm", hum: "calm" };
    for (const preset of art.PET_MOOD_PRESETS) preset.group = legacyGroups[preset.id];
    art.PET_MOOD_PRESETS.push(...moods.map(({ id, label, short, group }) => ({ id, label, short, group })));

    const api = { SHARED_IDS, EXCLUSIVE_IDS, MOOD_IDS, STATE_IDS };
    if (typeof window !== "undefined") window.DeskPetCatalog = api;
    if (typeof module !== "undefined") module.exports = api;
})();
