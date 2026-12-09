(() => {
    "use strict";

    const root = typeof window === "undefined" ? globalThis : window;
    const art = root.DeskPetArt ?? (typeof module !== "undefined" ? require("./pet-art.js") : null);
    const motions = root.DeskPetMotions ?? (typeof module !== "undefined" ? require("./pet-motions.js") : null);
    const { sin, absSin: abs, posSin: pos, hop, keys, noise, sum } = motions.curves;
    const PRISM = ["#D680FF", "#6AD6FF", "#FFE078", "#FF92C2"];
    const GOLD = "#FFD872";
    const MINT = "#B9E6D3";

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

    function action(id, label, icon, sprite, channels, fx, motionOptions) {
        return { id, label, icon, sprite, channels, fx, ...motionOptions };
    }

    const shared = [
        action("u_wave", "挥手打招呼", "👋", "chat", { tilt: sin(.06, 6), offsetY: abs(-.012, 6) }, [symbols("✦", "✧")]),
        action("u_nod", "点头赞同", "🙆", "chat", { offsetY: pos(.022, 7.5), tilt: pos(-.03, 7.5) }, [badge("嗯嗯！")]),
        action("u_headshake", "摇摇头", "🙅", "idle", { offsetX: sin(.022, 9), tilt: sin(.03, 9) }, [symbols("~", "?")]),
        action("u_shy", "害羞捂脸", "☺️", "pat", { scaleY: -.03, offsetY: .012, tilt: noise(.025, 6, 1) }, [
            effect("blush"), effect("symbols", { glyphs: ["♥", "♡"], colors: ["#F49AB8", "#F7C1D4"] }),
        ], { spriteHint: "shy" }),
        action("u_heart", "比心", "🫶", "full", { offsetY: abs(-.03, 3.2) }, [
            prop("heartBig", "hand"), rain("hearts", 8, ["#F49AB8", "#FFC7DA"]),
        ], { spriteHint: "happy" }),
        action("u_dance", "小碎步跳舞", "💃", "hum", {
            offsetX: loop(.8, [0, -.03], [.4, .03], [.8, -.03]), offsetY: abs(-.035, 7.85), tilt: sin(.05, 3.9),
        }, [symbols("♪", "♫")], { events: [dust(.4)] }),
        action("u_spin", "原地转圈", "🌀", "pass", { tilt: sin(.09, 5), offsetY: abs(-.04, 5), squash: pos(.06, 5) }, [effect("speedLines")]),
        action("u_cheer", "加油打气", "📣", "full", { offsetY: jump(.7, 0, .5, .09) }, [prop("pompom", "hand"), badge("加油！")]),
        action("u_clap", "鼓掌", "👏", "pass", { offsetY: abs(-.012, 12), scaleY: sin(.015, 12) }, [symbols("👏", "✦")]),
        action("u_peekaboo", "躲猫猫", "🙈", "idle", {
            offsetY: loop(3.2, [0, 0], [.6, .10], [1.8, .10], [2.1, -.03], [2.4, 0]),
            alpha: loop(3.2, [0, 1], [.6, .25], [1.8, .25], [2.1, 1]),
        }, [badge("哇！")], { spriteHint: "surprised" }),
        action("u_sneeze", "打喷嚏", "🤧", "yawn", {
            tilt: loop(2.6, [0, 0], [.8, -.08], [1, .12], [1.4, 0]),
            offsetY: loop(2.6, [0, 0], [.8, .02], [1, -.04], [1.4, 0]),
        }, [effect("shockLines", { anchor: "mouth" })], { events: [dust(2.6, 1)] }),
        action("u_hiccup", "打嗝", "🫧", "idle", { offsetY: jump(1.4, 0, .25, .05) }, [effect("bubbles", { anchor: "mouth", count: 4 })]),
        action("u_shiver", "冷到发抖", "🥶", "degraded", { offsetX: noise(.008, 30, 2), tilt: sin(.02, 38), scaleY: -.02 }, [
            rain("snowflake", 10, ["#DDF3FF", "#BFE4FA"]),
        ]),
        action("u_sweat", "紧张流汗", "😅", "error", { tilt: sin(.012, 20) }, [effect("sweat", { anchor: "head" })]),
        action("u_sulk", "生闷气", "😤", "error", { squash: sum(.06, sin(.02, 3)), scaleY: -.025 }, [
            effect("steam", { anchor: "head" }), badge("哼", "side", { color: "#E2556A" }),
        ], { spriteHint: "angry" }),
        action("u_wonder", "好奇张望", "🤔", "thinking", {
            offsetX: loop(3.6, [0, 0], [.6, -.03], [1.4, -.03], [2, .03], [2.8, .03], [3.2, 0]), tilt: sin(.05, 1.75),
        }, [symbols("?", "!")]),
        action("u_idea", "灵光一闪", "💡", "full", { offsetY: jump(2.4, .2, .7, .08) }, [
            prop("bulb", "head"), effect("pulseRing", { anchor: "head" }),
        ], { events: [sparks(2.4, ["#FFE078", "#FFF4B8"], 6, .45)] }),
        action("u_stargaze", "望星空", "🌌", "thinking", { tilt: -.06, offsetY: sin(-.008, 1.6) }, [
            effect("orbit", { colors: ["#FFE078", "#CBD8F3"] }),
        ]),
        action("u_meditate", "冥想", "🧘", "hum", { offsetY: sum(-.05, sin(.012, 1.6)) }, [
            effect("pulseRing", { anchor: "center", color: MINT }),
        ], { flying: true }),
        action("u_doze", "打瞌睡点头", "😪", "yawn", {
            offsetY: loop(2.4, [0, 0], [1.6, .03], [1.75, -.01], [2, 0]),
            tilt: loop(2.4, [0, 0], [1.6, .06], [1.75, -.02], [2, 0]),
        }, [effect("zzz", { anchor: "head" })], { spriteHint: "sleep" }),
    ];

    const exclusive = {
        codex: [
            action("codex_typing", "狂敲键盘", "⌨️", "running", { offsetY: abs(-.008, 16), tilt: sin(.012, 8) }, [prop("laptop", "floor"), symbols("{ }", "</>")]),
            action("codex_meeting", "开会点头", "🗓", "chat", { offsetY: pos(.015, 4) }, [badge("收到，对齐一下")]),
            action("codex_deadline", "赶 DDL", "🔥", "error", { offsetX: noise(.01, 14, 3), tilt: sin(.03, 11) }, [prop("flame", "head"), prop("clock", "side")]),
            action("codex_review", "代码审查", "🔍", "thinking", { tilt: sin(.03, 1.4), offsetX: sin(.012, 1.4) }, [
                prop("magnifier", "hand"), effect("symbols", { glyphs: ["✓", "✗"], colors: ["#5DB884", "#E2556A"] }),
            ]),
            action("codex_debug", "抓 Bug", "🐛", "running", {
                offsetX: loop(1.6, [0, 0], [.5, .04], [.6, .035], [1, 0]), offsetY: jump(1.6, .4, .65, .05),
            }, [prop("bug", "floor")]),
            action("codex_kpi", "汇报 KPI", "📈", "full", { tilt: pos(-.05, 3) }, [prop("barChart", "side")]),
            action("codex_overtime", "加班中", "🌙", "yawn", { scaleY: -.02, tilt: sin(.02, 1.2) }, [prop("moon", "head"), badge("22:00", "side")]),
            action("codex_payday", "发工资啦", "💰", "pass", { offsetY: abs(-.06, 5.5) }, [rain("coin", 10)], {
                events: [sparks(1, ["#FFD76F", "#FFF0A3"], 6)],
            }),
            action("codex_email", "回邮件", "✉️", "chat", { offsetX: sin(.01, 3) }, [prop("envelope", "hand"), effect("trail")]),
            action("codex_donut", "下午茶摸鱼", "🍩", "hum", { tilt: sin(.03, 2), offsetY: pos(-.012, 2) }, [
                prop("donut", "mouth"), effect("steam", { anchor: "mouth" }),
            ]),
        ],
        gemini: [
            action("gemini_hat", "帽子变兔子", "🎩", "full", { offsetY: jump(2.2, .3, .8, .07) }, [
                prop("topHat", "side"), prop("rabbit", "side", { dy: -.08 }),
            ], { events: [sparks(2.2, PRISM, 6, .6)] }),
            action("gemini_cards", "扑克魔术", "🃏", "chat", { tilt: sin(.04, 3) }, [prop("cards", "hand")]),
            action("gemini_prism", "棱镜分光", "🔮", "thinking", { offsetY: sum(-.04, sin(.01, 2)) }, [
                prop("prism", "hand"), effect("beam", { colors: PRISM }),
            ], { flying: true }),
            action("gemini_teleport", "瞬移", "✨", "dragging", {
                alpha: loop(2.4, [0, 1], [.4, 0], [.9, 0], [1.3, 1]),
                offsetX: loop(2.4, [0, 0], [.4, 0], [.41, .08], [1.3, .08], [1.31, 0]),
            }, [effect("afterimage")], { events: [sparks(2.4, PRISM, 8, .4)] }),
            action("gemini_mirror", "分身术", "👯", "pass", { offsetX: sin(.02, 2) }, [effect("afterimage")]),
            action("gemini_comet", "骑彗星", "☄️", "dragging", {
                offsetY: sum(-.12, sin(.02, 2.4)), offsetX: sin(.05, 1.2), tilt: sin(.08, 1.2),
            }, [prop("comet", "floor"), effect("trail", { colors: PRISM })], { flying: true }),
            action("gemini_catpaw", "招财猫爪", "🐾", "pat", { tilt: pos(.05, 5) }, [prop("paw", "hand")]),
            action("gemini_rainbow", "彩虹桥", "🌈", "full", { offsetY: abs(-.03, 2.5) }, [prop("rainbow", "head")]),
            action("gemini_translate", "多语问候", "🌐", "chat", { tilt: sin(.03, 2.4) }, [
                effect("badge", { anchor: "head", texts: ["你好", "Hello", "こんにちは"], cycle: 1.2 }),
            ]),
            action("gemini_dream", "星梦漂浮", "💫", "yawn", { offsetY: sum(-.08, sin(.015, 1.4)), tilt: sin(.04, .7) }, [
                prop("moon", "head"), effect("zzz", { colors: PRISM }),
            ], { flying: true }),
        ],
        claude: [
            action("claude_write", "写信", "✒️", "thinking", { tilt: sin(.015, 3) }, [prop("quill", "hand"), prop("paper", "floor")]),
            action("claude_garden", "浇花", "🌷", "hum", { tilt: -.05 }, [prop("wateringCan", "hand"), prop("flower", "floor")]),
            action("claude_knit", "织围巾", "🧶", "hum", { tilt: sin(.02, 4) }, [prop("yarn", "floor")]),
            action("claude_clawd_dance", "和 Clawd 跳舞", "🦀", "pass", { offsetX: sin(.025, 3), offsetY: abs(-.04, 6) }, [
                prop("clawd", "floor"), symbols("♪", "♫"),
            ]),
            action("claude_poem", "吟诗", "📜", "chat", { tilt: sin(.02, 1.2) }, [badge("春眠不觉晓…")]),
            action("claude_deep", "深度思考", "💭", "thinking", { tilt: -.03, offsetY: sin(-.006, 1) }, [effect("thoughtBubble", { anchor: "head" })]),
            action("claude_sorry", "抱歉深鞠躬", "🙇", "error", {
                offsetY: loop(3, [0, 0], [.6, .04], [1.8, .04], [2.4, 0]),
                tilt: loop(3, [0, 0], [.6, -.09], [1.8, -.09], [2.4, 0]),
            }, [effect("sweat", { anchor: "head" })]),
            action("claude_hug", "拥抱", "🤗", "pat", { squash: pos(.05, 2.2), offsetY: pos(.01, 2.2) }, [prop("heartBig", "center")]),
            action("claude_stars", "数星星", "⭐", "yawn", { tilt: -.05 }, [effect("orbit"), symbols("1", "2")]),
            action("claude_cookie", "烤饼干", "🍪", "full", { offsetY: abs(-.02, 3) }, [prop("cookie", "hand"), effect("steam", { anchor: "hand" })]),
        ],
    };

    function mood(id, label, short, group, icon, sprite, channels, fx, motionOptions) {
        return { ...action(id, label, icon, sprite, channels, fx, motionOptions), short, group };
    }

    const moods = [
        mood("happy", "开开心心", "开心", "positive", "😊", "pass", { offsetY: abs(-.02, 3) }, [symbols("♪", "✦")], { spriteHint: "happy" }),
        mood("excited", "超级兴奋", "兴奋", "positive", "🎉", "full", { offsetY: abs(-.05, 6) }, [effect("speedLines")], {
            spriteHint: "happy",
            events: [sparks(1.5, null, 4)],
        }),
        mood("shy", "有点害羞", "害羞", "positive", "☺️", "pat", { tilt: noise(.02, 3, 4), scaleY: -.02 }, [effect("blush")], { spriteHint: "shy" }),
        mood("proud", "得意洋洋", "得意", "positive", "🌟", "full", { tilt: -.04, offsetY: -.01 }, [effect("orbit", { color: GOLD })]),
        mood("love", "满心喜欢", "喜欢", "positive", "💕", "pat", { offsetY: sin(-.01, 2) }, [rain("hearts", 6)]),
        mood("calm", "心平气和", "平静", "calm", "🌿", "idle", { offsetY: sin(-.006, 1.2) }, [effect("pulseRing", { color: "#D9E9E5", scale: .8 })]),
        mood("focused", "专注模式", "专注", "calm", "🎯", "thinking", { tilt: sin(.008, 1) }, [symbols("…", "✦")]),
        mood("curious", "好奇宝宝", "好奇", "calm", "🔎", "thinking", { tilt: sin(.05, 1.2) }, [symbols("?", "?")]),
        mood("zen", "佛系躺平", "佛系", "calm", "🧘", "hum", { offsetY: sum(-.03, sin(.01, 1)) }, [effect("pulseRing", { color: MINT })], { flying: true }),
        mood("sleepy", "困困的", "困倦", "low", "😴", "yawn", { offsetY: sin(.01, .8), tilt: sin(.03, .8) }, [effect("zzz")], { spriteHint: "sleep" }),
        mood("bored", "好无聊", "无聊", "low", "😐", "idle", { scaleY: -.02, tilt: sin(.02, .6) }, [badge("…")]),
        mood("confused", "一脸困惑", "困惑", "low", "😵‍💫", "degraded", { tilt: sin(.06, 1.5) }, [symbols("?", "？")]),
        mood("sad", "有点低落", "低落", "low", "😢", "degraded", { scaleY: -.03, offsetY: .012 }, [rain("drops", 5, ["#A9CFEF"])], { spriteHint: "sad" }),
        mood("angry", "气鼓鼓", "生气", "low", "😤", "error", { squash: .07, offsetX: noise(.006, 18, 5) }, [
            effect("steam", { anchor: "head", color: "#E2556A" }),
        ], { spriteHint: "angry" }),
        mood("scared", "吓一跳", "害怕", "low", "😨", "error", { offsetX: noise(.01, 24, 6), scaleY: -.03 }, [
            effect("sweat", { anchor: "head" }), effect("shockLines"),
        ], { spriteHint: "surprised" }),
        mood("cold", "好冷呀", "好冷", "low", "❄️", "degraded", { tilt: sin(.015, 30) }, [rain("snowflake")]),
        mood("hot", "热化了", "好热", "low", "☀️", "yawn", { scaleY: sin(-.02, 1.5) }, [effect("sweat"), effect("steam")]),
        mood("sick", "不太舒服", "不适", "low", "🤒", "degraded", { tilt: sin(.03, .9), offsetY: .01 }, [symbols("~", "~")]),
    ];

    const states = [
        action("s_drag_panic", "慌张拖拽", "😰", "dragging", { tilt: sin(.12, 14), offsetX: sin(.02, 14) }, [effect("sweat"), effect("speedLines")]),
        action("s_dizzy", "转晕了", "💫", "degraded", { tilt: sin(.08, 3), offsetX: sin(.02, 3) }, [effect("orbit", { color: GOLD }), symbols("@", "~")]),
        action("s_splat", "摔扁了", "💥", "degraded", {
            squash: keys([[0, .25], [.5, .05], [1, 0]]), scaleY: keys([[0, -.2], [.5, -.03], [1, 0]]),
        }, [effect("shockLines", { anchor: "floor" })], { events: [dust(9)] }),
        action("s_surprise", "惊喜", "❗", "full", { offsetY: jump(9, 0, .35, .08) }, [badge("!")], { spriteHint: "surprised" }),
        action("s_tickle", "挠痒痒", "😆", "pat", { offsetX: noise(.012, 16, 7), tilt: sin(.05, 12) }, [symbols("哈", "嘻")]),
        action("s_hold", "被抱住", "🤲", "dragging", { squash: .05, tilt: sin(.02, 3) }, [effect("blush")]),
        action("s_stare", "盯着看", "👀", "thinking", { tilt: sin(.02, .8) }, [symbols("👀", "✦")]),
        action("s_pat_shy", "摸摸害羞", "☺️", "pat", { scaleY: -.03, tilt: noise(.02, 5, 8) }, [effect("blush"), symbols("♥", "♡")], { spriteHint: "shy" }),
        action("s_pat_melt", "摸到融化", "🥰", "pat", { scaleY: sum(-.08, sin(.02, 2)), squash: .1 }, [rain("hearts"), effect("blush")]),
        action("s_chat_typing", "正在输入", "⌨️", "chat", { tilt: sin(.04, 2), offsetX: .01 }, [symbols("…", "…")]),
        action("s_chat_answer", "正在回答", "💬", "chat", { offsetY: abs(-.008, 9) }, [symbols("✦", "✧")]),
        action("s_chat_error", "聊天出错", "😅", "error", { tilt: sin(.03, 9) }, [effect("sweat")]),
        action("s_focus_start", "开始专注", "🎯", "full", { offsetY: jump(9, .1, .5, .06) }, [badge("开工！")]),
        action("s_focus_loop", "专注中", "💻", "running", { offsetY: abs(-.006, 14) }, [prop("laptop", "floor"), symbols("…", "✦")]),
        action("s_focus_sprint", "专注冲刺", "🔥", "running", { offsetY: abs(-.012, 18), tilt: sin(.02, 9) }, [effect("speedLines"), prop("flame", "head")]),
        action("s_focus_paused", "专注暂停", "⏸", "thinking", { tilt: -.03 }, [badge("等你回来")]),
        action("s_short_break", "短暂休息", "☕", "stretch", { scaleY: sin(.05, 1.8) }, [symbols("♪", "✦")]),
        action("s_nap", "小睡片刻", "💤", "yawn", { offsetY: sin(.01, .7), scaleY: sin(.015, .7) }, [prop("pillow", "floor"), effect("zzz")], { spriteHint: "sleep" }),
        action("s_session_done", "完成一轮", "🏅", "pass", {
            offsetY: hop([{ start: .1, end: .6, rise: .12 }, { start: .8, end: 1.3, rise: .1 }], 2.4),
        }, [rain("coin", 6)], { spriteHint: "happy", events: [sparks(2.4, [GOLD], 8)] }),
        action("s_remind_water", "喝水提醒", "💧", "hum", { tilt: pos(.06, 2.5) }, [prop("cup", "mouth"), effect("bubbles")]),
        action("s_remind_eye", "护眼提醒", "👀", "thinking", { offsetX: sin(.015, .8) }, [symbols("👀", "🌿")]),
        action("s_remind_stretch", "伸展提醒", "🤸", "stretch", { scaleY: sin(.06, 1.6), tilt: sin(.04, .8) }, [symbols("1", "2")]),
        action("s_bored", "等得无聊", "😐", "idle", { scaleY: -.02, tilt: sin(.03, .5) }, [badge("…")]),
        action("s_sleepy", "犯困", "🥱", "yawn", { offsetY: sin(.012, .6) }, [effect("zzz", { count: 2 })], { spriteHint: "sleep" }),
        action("s_asleep", "睡着了", "😴", "yawn", { scaleY: sin(.02, .5), offsetY: .015 }, [effect("zzz", { count: 3 }), prop("pillow", "floor")], { spriteHint: "sleep" }),
        action("s_wake", "睡醒啦", "🌤️", "stretch", { scaleY: keys([[0, -.04], [.6, .06], [1.2, 0]]) }, [symbols("✦", "♪")]),
        action("s_late_night", "深夜提醒", "🌙", "yawn", { tilt: sin(.03, .7) }, [prop("moon", "head"), badge("该睡啦", "side")]),
        action("s_gift", "收到礼物", "🎁", "full", { offsetY: abs(-.03, 4) }, [prop("giftBox", "floor")]),
        action("s_downloading", "下载中", "⬇️", "running", { tilt: sin(.015, 3) }, [effect("pulseRing", { anchor: "head" })]),
        action("s_offline", "离线了", "📴", "error", { tilt: sin(.02, 2) }, [symbols("?", "…")]),
        action("s_enter", "闪亮登场", "✨", "pass", {
            alpha: keys([[0, 0], [.4, 1]]), scaleY: keys([[0, -.2], [.4, .05], [.7, 0]]),
        }, [effect("pulseRing")], { events: [sparks(9, null, 8)] }),
        action("s_hello", "你好呀", "👋", "chat", { tilt: sin(.06, 6) }, [badge("Hi~")]),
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
        for (const { id, label, icon, sprite, channels, fx, events, flying, spriteHint } of entries) {
            const motion = category === "mood" ? `m_${id}` : id;
            motions.defineMotion(motion, { channels, events, flying });
            definitions[id] = { label, icon, sprite, motion, fx, category, scope, tags, weight: lowWeight.has(id) ? .4 : 1 };
            if (spriteHint) definitions[id].spriteHint = spriteHint;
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
