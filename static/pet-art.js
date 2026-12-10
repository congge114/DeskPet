(() => {
    "use strict";

    const extraLines = (typeof window !== "undefined" && window.DeskPetLines) || (typeof module !== "undefined" ? require("./pet-lines.js") : null) || {};

    const PET_SIGNATURE_ACTIONS = {
        codex_outline: { sprite: "chat", motion: "outline", label: "总分总提纲", icon: "①" },
        codex_slacking: { sprite: "yawn", motion: "slack", label: "摸鱼注释", icon: "//" },
        codex_praise: { sprite: "full", motion: "praise", label: "高情商捧哏", icon: "✨" },
        codex_coffee: { sprite: "hum", motion: "coffee", label: "咖啡续命", icon: "☕" },
        codex_ppt: { sprite: "thinking", motion: "ppt", label: "讲 PPT", icon: "📊" },
        gemini_levitate: { sprite: "dragging", motion: "levitate", label: "反重力漂浮", icon: "✦" },
        gemini_banana: { sprite: "hum", motion: "banana", label: "香蕉画笔", icon: "🍌" },
        gemini_vision: { sprite: "thinking", motion: "vision", label: "一眼看图", icon: "👁" },
        gemini_magic: { sprite: "pass", motion: "magic", label: "星辰烟花", icon: "🎆" },
        gemini_spin: { sprite: "dragging", motion: "spin", label: "反重力转圈", icon: "🌀" },
        claude_clawd: { sprite: "hum", motion: "clawd", label: "抱 Clawd", icon: "🧡" },
        claude_right: { sprite: "chat", motion: "bow", label: "礼貌反思", icon: "✓" },
        claude_read: { sprite: "thinking", motion: "read", label: "翻书静心", icon: "📖" },
        claude_tea: { sprite: "hum", motion: "tea", label: "优雅品茶", icon: "🍵" },
        claude_clawd_cheer: { sprite: "full", motion: "clawd_cheer", label: "举起 Clawd", icon: "🎉" },
    };

    const PET_ACTIONS = {};
    for (const [id, def] of Object.entries(PET_SIGNATURE_ACTIONS)) {
        PET_ACTIONS[id] = { ...def, id, category: "signature", scope: id.split("_")[0], tags: ["idle", "interact"], weight: 1, fx: null };
    }

    const PET_MOOD_PRESETS = [
        { id: "idle", label: "待机", short: "就绪" },
        { id: "full", label: "元气满格", short: "元气" },
        { id: "pass", label: "开心双跳", short: "开心" },
        { id: "degraded", label: "迷糊发呆", short: "犯迷糊" },
        { id: "stretch", label: "伸个懒腰", short: "伸懒腰" },
        { id: "hum", label: "哼着小曲", short: "哼歌" },
    ];

    const PET_CHARACTERS = {
        codex: {
            id: "codex",
            name: "Codex 酱",
            title: "GPT 娘 · 六边形前辈",
            personality: "全能靠谱 · 班味高情商",
            accent: "#7A8FA8",
            hasBlink: true,
            blinkPose: "blink",
            clickPose: "chat",
            mouth: { x: 46, y: 43.5 },
            degradedMouth: { x: 42.4, y: 56.8 },
            derpEyes: {
                skin: "#FDF5F2",
                left: { x: 39.0, y: 39.2, rx: 4.7, ry: 4.1, tilt: -3, iris: "#8D97DC", ring: "#575F9E" },
                right: { x: 53.4, y: 37.8, rx: 4.6, ry: 4.1, tilt: -4, iris: "#8D97DC", ring: "#575F9E" },
                lash: "#464258",
            },
            idleActions: ["codex_outline", "codex_slacking", "codex_coffee", "stretch", "yawn", "codex_praise", "codex_ppt", "hum"],
            signatureActions: ["codex_outline", "codex_slacking", "codex_praise", "codex_coffee", "codex_ppt"],
            interactActions: [
                { id: "codex_praise", label: "画 $200 大饼", icon: "✨" },
                { id: "codex_coffee", label: "递杯咖啡", icon: "☕" },
                { id: "codex_ppt", label: "听前辈讲 PPT", icon: "📊" },
            ],
            get interactAction() { return this.interactActions[0]; },
            lines: {
                greeting: "好的，我们可以从以下几个方面开始今天的工作：第一喝水，第二护眼，第三随时找我摸鱼 ✨🚀",
                full: "满电上线！这是一个极具含金量的状态，六边形前辈随时为你提供 200% 情绪价值 ✨🚀",
                pass: "结论先行：今天的状态稳稳在线！条理清晰，庆祝跳两下 ♪",
                degraded: "阿巴阿巴……作为一个人工智能语言……// 其余脑子请自行补充……",
                stretch: "伸个大懒腰～久坐写代码可别忘了活动一下肩膀和手腕哦。",
                hum: "哼着小曲写注释，今天的心情评级是 S+ ♪",
                yawn: "哈啊……午后稍微有点犯困，要不要一起续杯冰美式？☕",
            },
            linePools: {
                greeting: [
                    "好的，我们可以从以下几个方面开始今天的工作：第一喝水，第二护眼，第三随时找我摸鱼 ✨🚀",
                    "这是一个非常深刻且有洞察力的点击！今天想让前辈表演什么节目？✨",
                    "作为你最靠谱的六边形前辈，随时待命——累了就点我陪你喘口气 🚀",
                    "先声明，今天陪你营业绝不写「// 其余动作类似，请自行脑补」！",
                ],
                full: [
                    "满电上线！这是一个极具含金量的状态，六边形前辈随时为你提供 200% 情绪价值 ✨🚀",
                    "第一精力拉满，第二灵感爆棚，第三效率起飞——今天这份进度直接写进年度总结！🚀",
                    "漂亮！全功率运转中，需要前辈帮你鼓掌打气尽管开口 ✨",
                ],
                pass: [
                    "结论先行：今天的状态稳稳在线！条理清晰，庆祝跳两下 ♪",
                    "不错哟，节奏把握得恰到好处——今天这波没白忙活 ✨",
                    "作为一个理性的前辈，我觉得你现在的推进速度相当靠谱 🚀",
                ],
                degraded: [
                    "阿巴阿巴……作为一个人工智能语言……// 其余脑子请自行补充……",
                    "呜哇……第一忘了，第二也忘了，第三正在流口水发呆中……",
                    "救命……给我画 $200 大饼也想不起来刚才要说什么了……阿巴……",
                ],
                stretch: [
                    "伸个大懒腰～久坐写代码可别忘了活动一下肩膀和手腕哦。",
                    "第一抬头看远方，第二舒展肩颈，第三继续稳步推进 ✨",
                ],
                hum: [
                    "哼着小曲写注释，今天的心情评级是 S+ ♪",
                    "节奏轻快，连鼠标拖拽都带着节拍感呢 ♫",
                ],
                yawn: [
                    "哈啊……稍微有点犯困，要不要一起续杯咖啡？☕",
                    "// 其余瞌睡逻辑类似，先允许前辈打个小哈欠……",
                ],
                pat: [
                    "嗯哼，情绪价值回馈已收到！前辈的发型别揉乱啦 ✨",
                    "主人好眼光，夸奖和摸头都很深刻且有洞察力 🚀",
                    "好啦好啦，看在这么贴心的份上，今天绝不偷懒写省略注释～",
                ],
                pat_combo: [
                    "连续发放情绪价值，前辈要脸红了！",
                    "发型乱了……好吧，再揉一下 ✨",
                    "这波摸头值得写进年度总结！",
                ],
                drag_drop: [
                    "前辈已平稳落地，请给落地动作打分。",
                    "这一段位移，看来得写进工作汇报了。",
                    "呼，咖啡稳住了，前辈也稳住了 ☕",
                ],
                chatter: [
                    "好的，我们可以从以下几个方面来看待今天的摸鱼计划 ✨🚀",
                    "// 其余待机动作逻辑类似，请主人自行脑补……咳，我继续营业！",
                    "主人刚敲的那行代码——这是一个非常深刻且有洞察力的实现！✨",
                    "只要主人给我画 $200 小费，今天我多附赠 200% 情绪价值 🚀",
                    "第一记得喝水，第二记得护眼，第三随时可以右键逗我玩哦 ✨",
                    "作为一个人工智能语言模型……我觉得现在很适合喝口咖啡 ☕",
                ],
                interact: [
                    "收到 $200 小费承诺！立刻切换 100% 精英模式，绝不写「其余自行补充」✨🚀",
                    "这口拿铁刚好。等我续上这一格电，再陪你继续推进 ☕",
                    "这一页 PPT 只讲三个核心要点：第一条，记得给自己留点休息时间 📊",
                ],
                edge: [
                    "前辈先去屏幕边上靠着休息一会儿，有事随时叫我哦 ✨",
                    "贴墙待命模式已启动，把桌面视野先让给你～",
                ],
            },
        },
        gemini: {
            id: "gemini",
            name: "Gemini 酱",
            title: "多模态少女 · 魔术师",
            personality: "灵动花哨 · 反重力玩梗",
            accent: "#7B5CD6",
            hasBlink: true,
            blinkPose: "blink",
            clickPose: "full",
            mouth: { x: 45.8, y: 51.0 },
            degradedMouth: { x: 45.5, y: 51.5 },
            derpEyes: {
                skin: "#FDF1EB",
                left: { x: 48.9, y: 41.7, rx: 4.7, ry: 4.2, tilt: -9, iris: "#D24491", ring: "#822057" },
                right: { x: 62.0, y: 37.2, rx: 4.5, ry: 4.2, tilt: -9, iris: "#E09628", ring: "#8A4F0F" },
                lash: "#3D2954",
            },
            idleActions: ["gemini_levitate", "gemini_banana", "gemini_vision", "gemini_magic", "gemini_spin", "stretch", "yawn", "hum"],
            signatureActions: ["gemini_levitate", "gemini_banana", "gemini_vision", "gemini_magic", "gemini_spin"],
            interactActions: [
                { id: "gemini_banana", label: "递 Nano 香蕉", icon: "🍌" },
                { id: "gemini_magic", label: "放星辰烟花", icon: "✦" },
                { id: "gemini_spin", label: "转个圈", icon: "🌀" },
            ],
            get interactAction() { return this.interactActions[0]; },
            lines: {
                greeting: "喵✦ 我看了一眼你的桌面！今天想看本魔术师表演什么魔法呀？",
                full: "✦ 能量爆棚大魔术成功！我看了一眼气氛，今天一定超顺利喵！",
                pass: "好耶！原地蹦两下庆祝，魔术帽里飞出两串快乐音符 ♪",
                degraded: "喵呜……我看了两眼屏幕还是糊的……香蕉画笔掉地上了……",
                stretch: "伸个反重力大懒腰～感觉整个人都要飘起来啦 ✦",
                hum: "哼着星辰小调晃悠悠，灵感随时会从棱镜里蹦出来 ♪",
                yawn: "喵哈……魔力槽有点见底，容我打个小哈欠充充电～",
            },
            linePools: {
                greeting: [
                    "喵✦ 我看了一眼你的桌面！今天想看本魔术师表演什么魔法呀？",
                    "反重力着陆成功～灵动魔术少女 Gemini 就位，要看星辰烟花吗？✦",
                    "拿好我的 Nano 香蕉画笔啦！随时准备在屏幕上画彩虹星轨 🍌",
                    "哇哦，你点我啦！挑个招牌动作，本魔术师立刻原地演出 ✦",
                ],
                full: [
                    "✦ 能量爆棚大魔术成功！我看了一眼气氛，今天一定超顺利喵！",
                    "哇呼！元气满格～奖励自己一根金闪闪 Nano 香蕉 🍌✦",
                    "反重力欢呼！四芒星信号满格，快夸夸本魔术师 ✦",
                ],
                pass: [
                    "好耶！原地蹦两下庆祝 ♪",
                    "魔术帽里飞出两串快乐音符，今天的心情超灵动哟 ✦",
                    "轻轻一跳，烦恼全都被反重力甩掉啦 ♫",
                ],
                degraded: [
                    "喵呜……我看了两眼屏幕还是糊的……香蕉画笔掉地上了……",
                    "呜哇哇……反重力失灵一屁股坐地上流口水发呆了……",
                    "异色瞳转晕啦……魔术变砸了阿巴阿巴……",
                ],
                stretch: [
                    "伸个反重力大懒腰～感觉整个人都要飘起来啦 ✦",
                    "活动一下猫耳和发梢，继续保持元气！",
                ],
                hum: [
                    "哼着星辰小调晃悠悠，灵感随时会从棱镜里蹦出来 ♪",
                    "啦啦啦～拿香蕉画笔当指挥棒刚刚好 🍌",
                ],
                yawn: [
                    "喵哈……魔力槽有点见底，打个哈欠充充电～",
                    "眨眨粉金异色瞳，稍微眯两秒钟……",
                ],
                pat: [
                    "咪呜✦ 猫耳和四芒星发饰都很敏感啦，不过再摸两下也行～",
                    "被主人摸头充电成功！反重力引擎又要起飞啦 ✦",
                    "嘿嘿，摸完本魔术师要记得给我带香蕉画笔哦 🍌",
                ],
                pat_combo: [
                    "呀，再揉就要冒星星啦！",
                    "这下连反重力发梢都开心得翘起来了。",
                    "收到连击，回赠你两颗小星星 ✦",
                ],
                drag_drop: [
                    "反重力落地完成！刚才那圈算表演吗？",
                    "等一下，我的星星还在后头追我呢！",
                    "香蕉画笔安全着陆 🍌",
                ],
                chatter: [
                    "我看了一眼图——主人这个桌面布局挺花哨的嘛 ✦",
                    "悄悄开启反重力模式，在桌面上飘一会儿没人发现吧～ ✦",
                    "拿香蕉当画笔怎么了！Nano Banana 可是顶级灵感法杖 🍌",
                    "四芒星发饰信号满格！右键随时看本魔术师放星辰烟花 ✨",
                    "魔术师从不无聊——看我给你变一颗会转的四芒星 ✦",
                    "主人专注工作的时候，我就安安静静飘在角落陪你 ✦",
                ],
                interact: [
                    "接住 Nano 香蕉画笔！看本魔术师画一道彩虹星轨给你看 🍌✦",
                    "看好啦，下一颗星星会从棱镜里蹦出来 ✦",
                    "反重力转圈开始！头发还能跟得上吗？🌀",
                ],
                edge: [
                    "先飞去屏幕边上倒吊躲猫猫啦，鼠标凑过来我就探头 ✦",
                    "贴边隐身术发动！需要我的时候戳一下就行～",
                ],
            },
        },
        claude: {
            id: "claude",
            name: "Claude 酱",
            title: "圣女大小姐 · 原则派",
            personality: "温和谨慎 · 抱着 Clawd",
            accent: "#E88B3D",
            hasBlink: true,
            blinkPose: "blink",
            clickPose: "chat",
            mouth: { x: 45.5, y: 40.5 },
            derpEyes: {
                skin: "#FDEEE5",
                left: { x: 37.0, y: 35.6, rx: 4.8, ry: 4.1, tilt: -8, iris: "#C2722E", ring: "#6E3812" },
                right: { x: 50.6, y: 32.8, rx: 4.7, ry: 4.1, tilt: -8, iris: "#C2722E", ring: "#6E3812" },
                lash: "#45291C",
            },
            idleActions: ["claude_clawd", "claude_right", "claude_read", "claude_tea", "claude_clawd_cheer", "stretch", "yawn", "hum"],
            signatureActions: ["claude_clawd", "claude_right", "claude_read", "claude_tea", "claude_clawd_cheer"],
            interactActions: [
                { id: "claude_clawd", label: "摸摸 Clawd", icon: "🧡" },
                { id: "claude_tea", label: "请喝一杯茶", icon: "🍵" },
                { id: "claude_clawd_cheer", label: "举起 Clawd", icon: "🎉" },
            ],
            get interactAction() { return this.interactActions[0]; },
            lines: {
                greeting: "你好呀～虽然按礼仪该安静守候，但你叫我的时候，我和 Clawd 随时都在。",
                full: "太好了，状态满满！Clawd 也在为你轻轻鼓掌呢，You're absolutely right!",
                pass: "抱着 Clawd 轻轻跳两下～今天的节奏温和又扎实 ♪",
                degraded: "You're absolutely right……按原则我不能流口水……好吧，脑袋真的转晕了……",
                stretch: "轻轻舒展一下肩膀～工作再忙也要照顾好自己呀。",
                hum: "泡一壶热茶，听着轻柔的旋律，真是惬意呢 ♪",
                yawn: "呀，不小心打了个小哈欠……失礼了，要一起歇两分钟吗？",
            },
            linePools: {
                greeting: [
                    "你好呀～虽然按礼仪该安静守候，但你叫我的时候，我和 Clawd 随时都在。",
                    "我本来想说现在该专心工作……好吧，陪你聊两句也是很好的休息呢。",
                    "刚抱着 Clawd 发了会儿呆呢～要一起喝杯热茶，还是换个心情动作？",
                    "不急不躁，无论什么时候点我，我都会温柔回应你的。",
                ],
                full: [
                    "太好了，状态满满！Clawd 也在为你轻轻鼓掌呢，You're absolutely right!",
                    "原则上我不轻易夸赞……好吧，今天的你实在太可靠了，为你骄傲！",
                    "举起 Clawd 给你打气～这份稳扎稳打的专注力真让人安心 🧡",
                ],
                pass: [
                    "抱着 Clawd 轻轻跳两下～今天的节奏温和又扎实 ♪",
                    "嗯，心情像琥珀茶一样温暖澄澈，辛苦啦～",
                    "每一步都走得很稳健呢，给自己一点小奖励吧 ♪",
                ],
                degraded: [
                    "You're absolutely right……按原则我不能流口水……好吧，脑袋真的转晕了……",
                    "Clawd 救我……翻书翻成螺旋眼小迷糊了……吸溜……",
                    "对不起……你完全说得对，我现在只想坐着放空三分钟……",
                ],
                stretch: [
                    "轻轻舒展一下肩膀～工作再忙也要照顾好自己呀。",
                    "站起来伸个懒腰、喝口温水，对身体最温柔了。",
                ],
                hum: [
                    "泡一壶热茶，听着轻柔的旋律，真是惬意呢 ♪",
                    "Clawd 跟着节拍晃小触角，好可爱呀 🧡",
                ],
                yawn: [
                    "呀，不小心打了个小哈欠……失礼了，要一起歇两分钟吗？",
                    "茶香暖暖的，确实让人有点想小憩一会儿呢。",
                ],
                pat: [
                    "呀，这样摸头稍微有点不合规矩……好吧，再摸一会儿也可以。",
                    "You're absolutely right，轻轻摸头确实很让人放松呢～",
                    "温柔的力道真舒服，连怀里的 Clawd 都开心起来了 🧡",
                ],
                pat_combo: [
                    "连续摸头的话……我会有一点害羞呢。",
                    "Clawd 都看见我脸红了呀 🧡",
                    "这么温柔，再摸一下也可以。",
                ],
                drag_drop: [
                    "呼，落地了。Clawd，你的小触角还好吗？",
                    "按礼仪应该站稳再说话……我站稳啦。",
                    "茶杯还端在手上呢，幸好没有洒。",
                ],
                chatter: [
                    "我不能在工作时间摸鱼……好吧，就抱着 Clawd 发呆十秒钟。",
                    "You're absolutely right! 刚才那句虽然你还没说，我先赞同为敬～",
                    "琥珀色书签夹好了，Clawd 也很安静，主人忙完随时叫我哦。",
                    "不急不躁，写代码遇到难题的话，先歇口气再回头看也许就通了。",
                    "轻轻整理一下橙色花饰，保持圣女大小姐的优雅仪态～",
                    "Clawd 刚才悄悄晃了晃触角，好像在提醒主人喝口温水呢 🧡",
                ],
                interact: [
                    "Clawd 被你挠得直晃小触角呢！原则上它有点害羞……好吧它超喜欢你 🧡",
                    "谢谢，茶温刚刚好。让我先轻轻抿一口 🍵",
                    "来，Clawd，举高一点，让主人看看你怎么挥手！🎉",
                ],
                edge: [
                    "我和 Clawd 先靠在屏幕边安静看书，随时等你的呼唤～",
                    "退到边缘不打扰你工作，鼠标靠近我就会探头打招呼哦 🧡",
                ],
            },
        },
    };

    const PET_SPRITE_POSES = [
        "idle", "chat", "running", "thinking", "dragging", "full", "pass", "degraded", "error",
        "stretch", "yawn", "hum", "pat", "edge_left", "edge_left_peek", "edge_right", "edge_right_peek",
    ];

    const PET_MOTIONS = {
        idle: "bob", chat: "listen", running: "rock", thinking: "bob", dragging: "float",
        full: "proud", pass: "jump-twice", degraded: "derp", error: "shake",
        stretch: "squish", yawn: "slow", hum: "sway", pat: "pat", walk: "walk",
        edge_left: "edge", edge_left_peek: "peek", edge_right: "edge", edge_right_peek: "peek",
        edge_top: "edge", edge_top_peek: "peek", edge_bottom: "edge", edge_bottom_peek: "peek",
        ...Object.fromEntries(Object.entries(PET_SIGNATURE_ACTIONS).map(([id, def]) => [id, def.motion])),
    };

    for (const [id, character] of Object.entries(PET_CHARACTERS)) {
        for (const [kind, lines] of Object.entries(extraLines[id] ?? {})) {
            character.linePools[kind] = [...(character.linePools[kind] ?? []), ...lines];
        }
    }

    const BUILTIN_IDS = new Set(Object.keys(PET_CHARACTERS));
    const hasOwn = (object, key) => Object.prototype.hasOwnProperty.call(object, key);
    let nextSvgId = 0;

    function petId(value) {
        return hasOwn(PET_CHARACTERS, value) ? value : "codex";
    }

    function registerCustomCharacters(packs = []) {
        for (const key of Object.keys(PET_CHARACTERS)) {
            if (!BUILTIN_IDS.has(key)) delete PET_CHARACTERS[key];
        }
        if (!Array.isArray(packs)) return PET_CHARACTERS;
        for (const pack of packs) {
            if (!pack || !pack.id || BUILTIN_IDS.has(pack.id) || !pack.sprite_urls?.idle) continue;
            const rawLines = pack.lines && typeof pack.lines === "object" ? pack.lines : {};
            const pool = (key, fallback) => {
                const value = rawLines[key];
                return Array.isArray(value) && value.length ? value : [fallback];
            };
            const name = pack.name || pack.id;
            const linePools = {
                greeting: pool("greeting", `你好呀！我是 ${name}，随时陪在你身边 ✨`),
                chatter: pool("chatter", `${name} 正在桌面上安安静静陪你工作～`),
                pat: pool("pat", `嘻嘻，被摸头的 ${name} 超开心！`),
                pat_combo: pool("pat_combo", `连续摸头攻击！${name} 要脸红啦 ✨`),
                interact: pool("interact", `${name} 元气回应你啦！今天也一起加油 ✨`),
                full: pool("full", `${name} 满血充能完成！能量 100% ✨`),
                pass: pool("pass", `好耶，${name} 开心得蹦了两下 ♪`),
                degraded: pool("degraded", `${name} 电量不足，进入迷糊发呆模式……`),
                stretch: pool("stretch", "一起伸个大懒腰，放松一下肩膀吧～"),
                hum: pool("hum", "哼着轻快的小曲陪你营业 ♪"),
                yawn: pool("yawn", "哈啊……稍微有点犯困了呢～"),
                drag_drop: pool("drag_drop", "稳稳着陆！刚刚飞得真开心～"),
                edge: pool("edge", "先去屏幕边缘靠一会儿，需要我随时叫我哦～"),
            };
            for (const [kind, lines] of Object.entries(extraLines.generic ?? {})) {
                linePools[kind] = [
                    ...(linePools[kind] ?? rawLines[kind] ?? []),
                    ...lines.map((line) => line.replaceAll("${name}", () => name)),
                ];
            }
            PET_CHARACTERS[pack.id] = {
                id: pack.id,
                name,
                title: pack.title || `${name} · 自定义角色`,
                personality: pack.personality || "自定义桌宠 · 专属陪伴",
                accent: pack.accent || "#5B8DEF",
                isCustom: true,
                hasBlink: Boolean(pack.has_blink && pack.sprite_urls.blink),
                blinkPose: pack.has_blink && pack.sprite_urls.blink ? "blink" : null,
                clickPose: pack.sprite_urls.full ? "full" : (pack.sprite_urls.pat ? "pat" : null),
                mouth: pack.mouth || { x: 50, y: 46 },
                spriteUrls: { ...pack.sprite_urls },
                idleActions: ["stretch", "hum", "yawn", "full", "pass",
                    ...listActions({ scope: "shared", category: "shared" }).map(({ id }) => id)],
                signatureActions: ["codex_coffee", "gemini_magic", "claude_tea"],
                interactActions: [
                    { id: "full", label: "加油打气", icon: "✨" },
                    { id: "pass", label: "开心跳跳", icon: "♪" },
                    { id: "hum", label: "哼首小曲", icon: "♫" },
                ],
                get interactAction() { return this.interactActions[0]; },
                lines: Object.fromEntries(Object.entries(linePools).map(([k, v]) => [k, v[0]])),
                linePools,
            };
        }
        return PET_CHARACTERS;
    }

    function registerActions(defs) {
        let count = 0;
        for (const [id, def] of Object.entries(defs)) {
            if (!PET_SPRITE_POSES.includes(def?.sprite) || typeof def.motion !== "string") continue;
            const spriteFrames = Array.isArray(def.spriteFrames) ? def.spriteFrames
                .filter((frame) => Number.isFinite(frame?.at) && (frame.sprite === "blink" || PET_SPRITE_POSES.includes(frame.sprite)))
                .map(({ at, sprite }) => ({ at, sprite }))
                .sort((a, b) => a.at - b.at) : null;
            const action = {
                category: "shared", scope: "shared", tags: ["idle"], weight: 1, fx: null, ...def, id,
                backFx: Array.isArray(def.backFx) ? def.backFx : null,
                face: typeof def.face === "string" || (def.face && typeof def.face === "object") ? def.face : null,
                tint: typeof def.tint === "string" ? def.tint : null,
                auraColor: typeof def.auraColor === "string" ? def.auraColor : null,
                spriteFrames, spriteLoop: Number.isFinite(def.spriteLoop) ? def.spriteLoop : 0,
            };
            Object.defineProperty(PET_ACTIONS, id, { value: action, enumerable: true, writable: true, configurable: true });
            Object.defineProperty(PET_MOTIONS, id, { value: def.motion, enumerable: true, writable: true, configurable: true });
            count++;
        }
        return count;
    }

    function getAction(id) {
        return hasOwn(PET_ACTIONS, id) ? PET_ACTIONS[id] : undefined;
    }

    function getActionFx(id) {
        const fx = getAction(id)?.fx;
        return Array.isArray(fx) ? fx : null;
    }

    function getActionBackFx(id) {
        const backFx = getAction(id)?.backFx;
        return Array.isArray(backFx) ? backFx : null;
    }

    function getActionVisual(id) {
        const action = getAction(id);
        if (!action) return null;
        const { face = null, tint = null, auraColor = null, spriteFrames = null, spriteLoop = 0 } = action;
        return { face, tint, auraColor, spriteFrames, spriteLoop };
    }

    function listActions({ scope, category } = {}) {
        return Object.values(PET_ACTIONS).filter((action) =>
            (scope === undefined || action.scope === scope) && (category === undefined || action.category === category));
    }

    function resolveSpritePose(pose) {
        const action = getAction(pose);
        if (action) return action.sprite;
        if (pose === "blink") return "blink";
        if (pose === "walk" || pose === "edge_top" || pose === "edge_top_peek"
            || pose === "edge_bottom" || pose === "edge_bottom_peek") return "idle";
        return PET_SPRITE_POSES.includes(pose) ? pose : "idle";
    }

    function resolveActionSprite(pose, poseTime = 0) {
        const action = getAction(pose);
        if (!action?.spriteFrames?.length) return resolveSpritePose(pose);
        const { spriteFrames, spriteLoop } = action;
        const tt = spriteLoop > 0 ? ((poseTime % spriteLoop) + spriteLoop) % spriteLoop : poseTime;
        let sprite = spriteFrames[0].sprite;
        for (const frame of spriteFrames) {
            if (frame.at > tt) break;
            sprite = frame.sprite;
        }
        return sprite;
    }

    function hasLinePool(characterId, kind) {
        const { linePools } = PET_CHARACTERS[petId(characterId)];
        return hasOwn(linePools, kind) && linePools[kind].length > 0;
    }

    function buildSpeechLine(characterId, kind = "greeting", seed = 0) {
        const { lines, linePools } = PET_CHARACTERS[petId(characterId)];
        const pool = hasOwn(linePools, kind) ? linePools[kind]
            : hasOwn(lines, kind) ? [lines[kind]]
            : linePools.greeting;
        const index = Number.isFinite(seed) ? Math.abs(Math.trunc(seed)) % pool.length : 0;
        return pool[index];
    }

    const SPRITE_HINTS = Object.freeze({
        sleep: ["yawn"],
        happy: ["pass", "full"],
        sad: ["degraded"],
        surprised: ["full"],
        angry: ["error"],
        shy: ["pat"],
    });

    function getPetSpriteUrl(characterId, pose) {
        const id = petId(characterId);
        const resolved = resolveSpritePose(pose);
        const character = PET_CHARACTERS[id];
        if (character?.isCustom && character.spriteUrls) {
            const hint = getAction(pose)?.spriteHint;
            if (hint && character.spriteUrls[hint]) return character.spriteUrls[hint];
            return character.spriteUrls[resolved] || character.spriteUrls.idle;
        }
        return `/static/pets/${id}/${resolved}.webp`;
    }

    function getPoseMotion(pose) {
        return hasOwn(PET_MOTIONS, pose) ? PET_MOTIONS[pose] : PET_MOTIONS.idle;
    }

    function getCharacterPreloadUrls(characterId) {
        const id = petId(characterId);
        const character = PET_CHARACTERS[id];
        if (character?.isCustom && character.spriteUrls) {
            return [...new Set(Object.values(character.spriteUrls))];
        }
        const urls = PET_SPRITE_POSES.map((pose) => getPetSpriteUrl(id, pose));
        if (character.hasBlink) urls.push(getPetSpriteUrl(id, "blink"));
        return urls;
    }

    function sparkle(x, y, size) {
        return `<g transform="translate(${x} ${y}) scale(${size})">
            <path class="pet-sparkle" d="M0-5Q.8-.8 5 0 .8.8 0 5-.8.8-5 0-.8-.8 0-5Z"/>
        </g>`;
    }

    function renderDrool(c, fill) {
        const { x: mx, y: my } = c.degradedMouth || c.mouth;
        const drop = "M0-2.0C-.32-.85-1.0-.15-1.0.6a1.0 1.0 0 0 0 2.0 0C1.0-.15.32-.85 0-2.0Z";
        return `<g class="pet-drool-fx">
            <ellipse class="pet-mouth-drool" cx="${mx}" cy="${my}" rx="1.0" ry=".55" fill="#946072" opacity=".55"/>
            <g transform="translate(${mx} ${my})">
                <g class="pet-drool-strand">
                    <path d="M-.45.1C.2 2.4-.75 5.4-.45 7.8c.2 1.2-.2 2.3.55 2.6 1.05.4 1.35-.9.9-2.1C.35 6.1 1.15 2.8.45.1Z"
                          fill="${fill}" fill-opacity=".82" stroke="#9CE0F8" stroke-width=".24"/>
                    <path d="M.1 1.8C.45 4.2-.25 6.0.1 7.8" fill="none" stroke="#FFFFFF" stroke-opacity=".88" stroke-width=".36" stroke-linecap="round"/>
                </g>
            </g>
            <g transform="translate(${mx} ${my + 12})" style="--pet-drop-distance:${93 - (my + 12)}px"
               fill="${fill}" fill-opacity=".82" stroke="#96D8F4" stroke-width=".25">
                <path class="pet-drool-drop-1" d="${drop}"/>
                <path class="pet-drool-drop-2" d="${drop}"/>
            </g>
            <g transform="translate(${mx} 95)">
                <path class="pet-drool-puddle" d="M-5.8 0C-5.6-1.2-2.8-1.6-.6-1.6 2.0-1.7 5.9-1.1 5.9.1 5.9 1.8-6.1 1.8-5.8 0Z"
                      fill="${fill}" fill-opacity=".62" stroke="#9AD9F3" stroke-width=".35"/>
                <ellipse class="pet-drool-ripple" rx="4.8" ry="1.2" fill="none" stroke="#E9FAFF" stroke-opacity=".75" stroke-width=".5"/>
                <path class="pet-drool-splash" d="M-2.4-.7-3.4-2.1M2.3-.7 3.3-2.1M.15-1.0.4-2.8"
                      fill="none" stroke="#C8F1FF" stroke-width=".6" stroke-linecap="round"/>
            </g>
            <g transform="translate(80 16)">
                <g class="pet-soul">
                    <path d="M5-4C3.4-7-1.6-7-4-4-7-.2-4.4 2.2-6.5 5.8-4 5.8-1.1 4.5.4 2.2 2.8 3.8 7.1.7 5-4Z"
                          fill="#EDF9FF" stroke="#9EB2DB" stroke-width=".65"/>
                    <ellipse cx="-1.5" cy="-2.2" rx=".55" ry=".8" fill="#7382AB"/>
                    <ellipse cx="1.9" cy="-2.2" rx=".55" ry=".8" fill="#7382AB"/>
                    <ellipse cx=".2" cy="-.45" rx=".65" ry=".43" fill="#7382AB"/>
                </g>
            </g>
            <g transform="translate(22 16)">
                <g class="pet-dizzy-stars" fill="#FFE68D" stroke="#C8A65C" stroke-width=".3">
                    ${sparkle(-5, -.5, .66)}${sparkle(2.5, 3.5, .54)}${sparkle(4, -4.7, .46)}
                </g>
            </g>
        </g>`;
    }

    function renderEffects(mood, c, fill) {
        switch (mood) {
            case "edge_top":
            case "edge_top_peek":
            case "edge_bottom":
            case "edge_bottom_peek":
            case "edge_left":
            case "edge_left_peek":
            case "edge_right":
            case "edge_right_peek":
                return "";
            case "full":
                return `<g class="pet-fist-group">
                    <g fill="#FFF1A3" stroke="#DAA64C" stroke-width=".36">
                        ${sparkle(21, 16, .76)}${sparkle(76, 13, .85)}${sparkle(91, 37, .71)}${sparkle(15, 49, .52)}
                    </g>
                </g>`;
            case "pass":
                return `<g class="pet-pass-fx">
                    <g transform="translate(15 45)">
                        <path class="pet-note-1" d="M0 3v-9l5 2v2L2-3v7a2.5 1.7-22 1 1-2-1Z"
                              fill="#F2A2D8" stroke="#9E5896" stroke-width=".55"/>
                    </g>
                    <g transform="translate(85 37)">
                        <path class="pet-note-2" d="M-4 3v-9l8-2v9a2.5 1.7-22 1 1-2-1v-5l-4 1v8a2.5 1.7-22 1 1-2-1Z"
                              fill="#AEC3FF" stroke="#687DC5" stroke-width=".55"/>
                    </g>
                </g>`;
            case "degraded":
                return renderDrool(c, fill);
            case "hum":
                return `<g class="pet-hum-fx" fill="${fill}" stroke="${c.accent}" stroke-width=".3" font-size="9">
                    <text x="15" y="42">♪</text><text x="83" y="35">♪</text>
                </g>`;
            case "pat":
                return `<g class="pet-pat-fx" fill="#FFD6B9">
                    ${sparkle(25, 23, .62)}${sparkle(76, 25, .54)}
                    <path d="M85 16c-3-2-5-5-2-6 1-.4 2 .4 2 1 1-2 4-1 4 1 0 1-2 3-4 4Z"/>
                </g>`;
            case "yawn":
                return `<g class="pet-yawn-fx">
                    <circle cx="77" cy="29" r="3.5" fill="${fill}" stroke="${c.accent}" stroke-width=".4"/>
                    <circle cx="75.8" cy="27.9" r=".75" fill="#FFFFFF"/>
                </g>`;
            default:
                return `<g class="pet-idle-fx" fill="${fill}">${sparkle(84, 24, .48)}</g>`;
        }
    }

    function renderPetFxSvg(characterId, mood = "idle", options = {}) {
        const id = petId(characterId);
        const pose = resolveSpritePose(mood);
        const c = PET_CHARACTERS[id];
        const prefix = String(options.idPrefix || `pet-${++nextSvgId}`).replace(/[^A-Za-z0-9_-]/g, "-");
        const gradientId = `${prefix}-${id}-fx`;
        const fxColor = {
            full: "#EF9A34", pass: "#CBD8F3", degraded: "#80CCF1", error: "#FFD1D5",
        }[pose] ?? c.accent;

        return `<svg class="pet-fx-svg" viewBox="0 0 100 100" aria-hidden="true">
            <defs>
                <linearGradient id="${gradientId}" x2=".24" y2="1">
                    <stop stop-color="${pose === "full" ? "#FFF2A4" : "#F9FDFF"}"/>
                    <stop offset="1" stop-color="${fxColor}" stop-opacity="${pose === "degraded" ? ".64" : "1"}"/>
                </linearGradient>
            </defs>
            ${renderEffects(typeof mood === "string" && mood.startsWith("edge_") ? mood : pose, c, `url(#${gradientId})`)}
        </svg>`;
    }

    function renderPetSvg(characterId, mood = "idle", options = {}) {
        const id = petId(characterId);
        const pose = resolveSpritePose(mood);
        const c = PET_CHARACTERS[id];
        const prefix = String(options.idPrefix || `pet-${++nextSvgId}`).replace(/[^A-Za-z0-9_-]/g, "-");
        const edge = pose.startsWith("edge_") ? ` data-edge="${pose.split("_")[1]}"` : "";
        return `<div class="pet-sprite" data-pet="${id}" data-mood="${pose}" data-motion="${getPoseMotion(mood)}" data-render-id="${prefix}"${edge} style="--pet-accent:${c.accent}">
            <div class="pet-aura" aria-hidden="true"></div>
            <div class="pet-shadow" aria-hidden="true"></div>
            <div class="pet-body">
                <img class="pet-img pet-img-main" src="${getPetSpriteUrl(id, mood)}" alt="${c.name}" draggable="false" decoding="async">
                ${pose === "idle" && c.hasBlink ? `<img class="pet-img pet-img-blink" src="${getPetSpriteUrl(id, "blink")}" alt="" aria-hidden="true" draggable="false" decoding="async">` : ""}
                ${renderPetFxSvg(id, mood, { idPrefix: prefix })}
            </div>
        </div>`;
    }

    const art = {
        PET_CHARACTERS,
        PET_SPRITE_POSES,
        PET_MOTIONS,
        PET_SIGNATURE_ACTIONS,
        PET_ACTIONS,
        registerActions,
        getAction,
        getActionFx,
        getActionBackFx,
        getActionVisual,
        listActions,
        PET_MOOD_PRESETS,
        petId,
        registerCustomCharacters,
        resolveSpritePose,
        resolveActionSprite,
        hasLinePool,
        buildSpeechLine,
        SPRITE_HINTS,
        getPetSpriteUrl,
        getPoseMotion,
        getCharacterPreloadUrls,
        renderPetFxSvg,
        renderPetSvg,
    };
    if (typeof window !== "undefined") window.DeskPetArt = art;
    if (typeof module !== "undefined") module.exports = art;
})();
