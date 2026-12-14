(() => {
    "use strict";

    const requestFrame = (callback) => typeof requestAnimationFrame === "function"
        ? requestAnimationFrame(callback)
        : setTimeout(() => callback(performance.now()), 16);
    const cancelFrame = (id) => {
        if (typeof requestAnimationFrame !== "function") clearTimeout(id);
        else if (typeof cancelAnimationFrame === "function") cancelAnimationFrame(id);
    };
    const art = window.DeskPetArt;
    const sound = window.DeskPetSound;
    const behavior = window.DeskPetBehavior;
    const WALK_SPEED_PX_PER_SEC = 210;
    const petScales = { sm: .85, md: 1, lg: 1.18 };
    const randomDelay = (min, max) => min + Math.random() * (max - min);
    const nearestSide = ({ x, width, screen_width }) => x + width / 2 < screen_width / 2 ? "left" : "right";
    const onSecondaryScreen = (bounds, pet = null) => {
        if (pet) {
            const cx = pet.x + pet.width / 2;
            const cy = pet.y + pet.height / 2;
            return cx < 0 || cx > bounds.screen_width || cy < (bounds.work_top ?? 0) || cy > bounds.screen_height;
        }
        return (
            (bounds.x < 0 && (bounds.desktop_min_x ?? -Infinity) < 0) ||
            (bounds.x + bounds.width > bounds.screen_width && (bounds.desktop_max_x ?? Infinity) > bounds.screen_width) ||
            (bounds.y < 0 && bounds.desktop_min_y < 0) ||
            (bounds.y + bounds.height > bounds.screen_height && bounds.desktop_max_y > bounds.screen_height)
        );
    };
    const wallX = (side, { screen_width, width }) => side === "left" ? 0 : Math.max(0, screen_width - width);
    const wallY = (side, { screen_height, height, work_top = 0 }) =>
        side === "top" ? work_top : Math.max(work_top, screen_height - height);
    const isHorizontalEdge = (side) => side === "left" || side === "right";
    const clampPosition = (value, min, max) => Math.max(min, Math.min(value, max));

    function petDimensions(scale) {
        return { width: Math.round(176 * scale), height: Math.round(198 * scale) };
    }

    function petOffset(side, vSide, bounds, scale) {
        const pet = petDimensions(scale);
        return {
            x: side === "left" ? 0 : Math.max(0, bounds.width - pet.width),
            y: vSide === "top" ? 0 : Math.max(0, bounds.height - pet.height),
        };
    }

    function petScreenRect(bounds, side, vSide, scale) {
        const offset = petOffset(side, vSide, bounds, scale);
        return { x: bounds.x + offset.x, y: bounds.y + offset.y, ...petDimensions(scale) };
    }

    function desiredVSide(petY, { screen_height, work_top = 0 }, scale) {
        return petY + petDimensions(scale).height / 2 < (work_top + screen_height) / 2 ? "top" : "bottom";
    }

    function edgeDistances(bounds, side, vSide, scale) {
        const pet = petScreenRect(bounds, side, vSide, scale);
        return {
            left: pet.x,
            right: bounds.screen_width - pet.x - pet.width,
            top: pet.y - (bounds.work_top ?? 0),
            bottom: bounds.screen_height - pet.y - pet.height,
        };
    }

    function nearestEdge(bounds, side, vSide, scale) {
        const distances = edgeDistances(bounds, side, vSide, scale);
        return Object.keys(distances).reduce((nearest, edge) => distances[edge] < distances[nearest] ? edge : nearest);
    }

    function buildSpeechBubblePath(width, height, side, vside, inset = 0) {
        if (width < 80 || height < 60) return "";
        const tailHeight = 13;
        const bottom = height - tailHeight - inset;
        const radius = Math.min(20, Math.floor((width - 2 * inset) / 4), Math.floor((bottom - inset) / 2));
        const left = inset;
        const top = inset;
        const right = width - inset;
        const rx = Math.max(inset + radius + 30, right - radius - 2);
        const lx = Math.max(inset + radius + 6, rx - 28);
        const tipX = Math.min(right - 7, rx + 11);
        const tipY = height - inset;
        const flipX = side === "left";
        const flipY = vside === "top";
        const point = (x, y) => [+(flipX ? width - x : x).toFixed(2), +(flipY ? height - y : y).toFixed(2)].join(" ");
        const arc = (x, y) => `A ${radius} ${radius} 0 0 ${flipX === flipY ? 1 : 0} ${point(x, y)}`;
        return [
            `M ${point(left + radius, top)}`,
            `L ${point(right - radius, top)}`,
            arc(right, top + radius),
            `L ${point(right, bottom - radius)}`,
            arc(right - radius, bottom),
            `L ${point(rx, bottom)}`,
            `C ${point(rx + 1.5, bottom + 5)} ${point(tipX - 3, tipY - 3.5)} ${point(tipX, tipY - 1.5)}`,
            `Q ${point(tipX + 1, tipY + .1)} ${point(tipX - 2.2, tipY - .4)}`,
            `C ${point(lx + 18, tipY - 1.2)} ${point(lx + 9, bottom + .5)} ${point(lx, bottom)}`,
            `L ${point(left + radius, bottom)}`,
            arc(left, bottom - radius),
            `L ${point(left, top + radius)}`,
            arc(left + radius, top),
            "Z",
        ].join(" ");
    }

    async function request(path, method = "GET", body) {
        const options = { method, cache: "no-store" };
        if (body !== undefined) {
            options.headers = { "Content-Type": "application/json" };
            options.body = JSON.stringify(body);
        }
        const response = await fetch(path, options);
        const data = await response.json().catch(() => null);
        if (response.ok) return data;
        const detail = typeof data?.detail === "string" ? data.detail : data?.detail?.[0]?.msg;
        throw new Error(detail || `请求失败（${response.status}）`);
    }

    function nativeCall(name, ...args) {
        return window.pywebview?.api?.[name]?.(...args);
    }

    function previewDimensions(mode, scale) {
        if (mode === "floating") return [364, 428];
        const canvasScale = Math.max(scale, .96);
        return [Math.min(520, Math.round(476 * canvasScale)), Math.min(560, Math.round(524 * canvasScale))];
    }

    document.addEventListener("alpine:init", () => {
        Alpine.data("deskPetCompanion", () => {
            let socket, reconnectTimer, speakTimer, quitTimer, dragFrame;
            let idleActionTimer, patHoverTimer, patTimer, chatterTimer, interactTimer;
            let panelCloseTimer, patComboTimer;
            let behaviorInterval, helloTimer, holdTimer, stareTimer, tickleTimer, chatPoseTimer, focusStartTimer;
            let edgeTimer, peekTimer, peekEndTimer, autoCollapseTimer, blurTimer, walkFrame, wakeFrame, resolveWakeFrame;
            let walkEpoch = 0, lastClickAt = -Infinity;
            let roamTimer, roamEpoch = null;
            let wakeGreetingRequest, welcomeBackPending = false;
            let recentIdlePicks = [], tickleEvents = [], lastTickleAt = -Infinity, lastLateNightAt = -Infinity;
            let cachedCompSigKey = "";
            let cachedCompSigActions = [];
            let cachedCompSharedActions = null;
            let cachedMoodGroups = null;
            const giftedVersions = new Set();
            const shakeDetector = behavior?.createShakeDetector();
            let sequencer;
            let animator, hitObserver, hitRoot, lastHitRects;
            let hitQueued = false, hitSending = false, pendingHitRects, hitRevision = 0;
            let patReadyAt = 0, headHover = false, peekHeld = false, petHovered = false;
            let panelInteractGuardUntil = 0;
            let previewPosition, previewSize = previewDimensions("pet", 1);
            let previewScreen = [window.innerWidth, window.innerHeight];
            let pointer = null;
            let lastSequence = 0, resizeEpoch = 0;
            let resizeQueue = Promise.resolve();
            let dragRelease = Promise.resolve();
            let edgeMotion = Promise.resolve();
            let stopped = false, quitting = false, animationsPaused = false;
            const systemTheme = matchMedia("(prefers-color-scheme: dark)");
            const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

            return {
                characters: art.PET_CHARACTERS,
                characterVersion: 0,
                actionTab: "mine",
                moodPresets: art.PET_MOOD_PRESETS,
                config: {},
                view: "collapsed",
                panelTab: "play",
                panelClosing: false,
                panelHovered: false,
                desktopMode: false,
                companionVisible: false,
                platform: /win/i.test(globalThis.navigator?.platform || globalThis.navigator?.userAgent) ? "windows" : "other",
                reducedMotionActive: reducedMotion.matches,
                pinnedMood: "idle",
                actionError: "",
                companionState: {
                    bonds: {}, accessory_catalog: [],
                    today: {
                        pats: 0, actions: 0, toys: 0, chats: 0, pomodoros: 0, water_cups: 0,
                        eye_breaks: 0, stretch_breaks: 0, todos_done: 0,
                    },
                    recent_days: [], todos: [], goodnight: null,
                },
                showBondDrawer: false,
                todoInput: "",
                todoBusy: false,
                breakPickPending: false,
                clipBusy: false,
                speaking: false,
                dragging: false,
                confirmQuit: false,
                idleAction: null,
                patting: false,
                patCombo: 0,
                lastPatAt: -Infinity,
                interactIndex: 0,
                interactPose: null,
                interactSpeech: "",
                chatterLine: "",
                outgoingChatterLine: "",
                speechSeed: 0,
                edgeState: "none",
                edgeSide: null,
                edgePeeking: false,
                walkFacing: null,
                bubbleSide: "right",
                bubbleVSide: "bottom",
                bubbleBoxW: 0,
                bubbleBoxH: 0,
                bubblePathD: "",
                bubbleStrokeD: "",
                bubbleInnerD: "",
                bubbleClipPath: "",
                updateState: { state: "idle", update_available: false, can_self_update: false, ignored: false },
                updateChecking: false,
                updateCheckTimer: null,
                lastActiveAt: Date.now(),
                behaviorPose: null,
                idleDepth: "idle",
                idleDepthRaw: "idle",
                timeSlot: null,
                holding: false,
                dragPanic: false,
                hoverStare: false,
                tickling: false,
                chatError: false,
                chatAnswering: false,
                focusStarting: false,
                online: true,
                waking: false,
                pomodoro: {
                    phase: "idle", running: false, paused: false,
                    remaining_sec: 1500, total_sec: 1500, progress: 0, completed_sessions: 0, task_label: "",
                },
                pomoStartPhase: "focus",
                reminders: { water_cups_today: 0, eye_breaks_today: 0, stretch_breaks_today: 0, active_reminder: null, schedules: {} },
                chatMessages: [],
                chatInput: "",
                chatSending: false,

                init() {
                    sequencer = behavior?.createSequencer({
                        onStep: (pose, index) => {
                            this.behaviorPose = pose;
                            if (index === 0 && art.hasLinePool?.(this.characterId, pose)) this.showChatter(pose, 3200);
                        },
                        onEnd: () => { this.behaviorPose = null; },
                    });
                    systemTheme.addEventListener("change", this._themeListener = () => this.applyTheme());
                    reducedMotion.addEventListener("change", this._motionListener = () => {
                        this.reducedMotionActive = reducedMotion.matches;
                        animator?.setReducedMotion?.(reducedMotion.matches);
                        if (reducedMotion.matches) this.cancelDesktopRoam();
                        this.scheduleIdleAction();
                        this.touchActivity();
                        if (reducedMotion.matches && this.edgeState !== "none") this.leaveEdgeCling({ hop: false });
                    });
                    document.addEventListener("visibilitychange", this._visibilityListener = () => this.syncAnimationVisibility());
                    window.__deskPetDiagnostics = () => animator?.getDiagnostics?.() ?? null;
                    window.addEventListener("pywebviewready", this._desktopListener = () => this.refreshDesktop());
                    window.addEventListener("deskpet:companion-shown", this._desktopListener);
                    window.addEventListener("deskpet:companion-hidden", this._hiddenListener = () => {
                        this.companionVisible = false;
                        this.pauseAnimations();
                        this.collapse(false, "hide");
                        this.touchActivity();
                    });
                    window.addEventListener("pagehide", this._pageListener = (event) => {
                        if (!event.persisted) this.destroy();
                    });
                    window.addEventListener("resize", this._resizeListener = () => {
                        lastHitRects = null;
                        hitRevision++;
                        this.queueHitRects();
                        if (this.desktopMode) return;
                        previewScreen = [window.innerWidth, window.innerHeight];
                        this.syncWindowSize();
                    });
                    window.addEventListener("blur", this._blurListener = () => this.onWindowBlur());
                    window.addEventListener("deskpet:outside-click", this._outsideClickListener = () => this.onOutsideClick());
                    window.addEventListener("deskpet:native-hover", this._nativeHoverListener = (event) => this.onNativeHover(event?.detail));
                    window.addEventListener("deskpet:native-drag-start", this._nativeDragStartListener = () => this.onNativeDragStart());
                    window.addEventListener("deskpet:native-drag-end", this._nativeDragEndListener = (event) => this.onNativeDragEnd(event.detail));
                    window.addEventListener("focus", this._focusListener = () => this.refreshNativeTransparency());
                    this._panelGuardListener = ({ target }) => {
                        if (target?.closest?.(".panel")) panelInteractGuardUntil = Date.now() + 500;
                    };
                    document.addEventListener("focusin", this._panelGuardListener, true);
                    document.addEventListener("mousedown", this._panelGuardListener, true);
                    this.$watch("animationKey", () => this.syncAnimator());
                    this.$watch("hitLayoutKey", () => this.queueHitRects());
                    for (const key of ["bubbleSide", "bubbleVSide", "mode", "showUpdateBanner"]) {
                        this.$watch(key, () => this.queueHitRects());
                    }
                    this.$watch("chatterLine", () => { if (this.platform === "windows") this.queueHitRects(); });
                    this.$watch("idleActionEligible", (eligible) => {
                        this.scheduleIdleAction();
                        if (eligible) this.scheduleRoam();
                    });
                    this.$watch("canPlayIdle", (eligible) => {
                        if (!eligible) this.clearPat();
                    });
                    this.$watch("characterId", () => {
                        this.interactIndex = 0;
                        this.loadChatHistory();
                    });
                    document.body.classList.toggle("browser-preview", !window.pywebview);
                    this.applyTheme();
                    this.$nextTick(() => {
                        if (stopped) return;
                        const Animator = window.DeskPetAnimator?.PetCanvasAnimator;
                        if (Animator && this.$refs.petCanvas) {
                            animator = new Animator(this.$refs.petCanvas, {
                                active: false, characterId: this.characterId, mood: this.mood, reducedMotion: reducedMotion.matches,
                            });
                            if (animationsPaused) animator.pause?.();
                            this.syncAnimator();
                        }
                        if (window.ResizeObserver) {
                            hitObserver = new window.ResizeObserver(() => {
                                this.syncBubbleGeometry();
                                this.syncHitRects();
                            });
                        }
                        this.syncBubbleGeometry();
                        this.syncHitRects();
                    });
                    this.syncWindowSize();
                    this.refreshDesktop();
                    this.loadInitialState().then(() => {
                        if (!stopped) helloTimer = setTimeout(() => this.greetAfterWake(), 1200);
                    });
                    this.scheduleIdleAction();
                    this.touchActivity();
                    this.tickBehavior();
                    this.startBehaviorTimer();
                },

                async loadInitialState() {
                    try {
                        const [packsData, config, pomo, rem, update, cs] = await Promise.all([
                            request("/api/characters").catch(() => ({ custom_packs: [] })),
                            request("/api/config"),
                            request("/api/pomodoro/status").catch(() => null),
                            request("/api/reminders/status").catch(() => null),
                            request("/api/update/status").catch(() => null),
                            request("/api/companion-state").catch(() => null),
                        ]);
                        if (stopped) return;
                        this.applyCustomCharacters(packsData?.custom_packs || []);
                        this.applyConfig(config, true);
                        if (pomo) this.pomodoro = pomo;
                        if (rem) this.reminders = rem;
                        if (update) this.updateState = update;
                        if (cs) this.companionState = cs;
                        if (config.auto_check_updates !== false && this.updateState.state === "idle") {
                            this.updateCheckTimer = setTimeout(() => {
                                if (!stopped && this.updateState.state === "idle") this.checkForUpdates(false);
                            }, 4000);
                        }
                        await this.loadChatHistory();
                    } catch (error) {
                        if (!stopped) this.reportError("无法加载桌宠设置", error);
                    }
                    if (!stopped) this.connectEvents();
                },

                destroy() {
                    if (stopped) return;
                    stopped = true;
                    for (const timer of [reconnectTimer, speakTimer, quitTimer, idleActionTimer,
                        patHoverTimer, patTimer, chatterTimer, interactTimer, edgeTimer, peekTimer, peekEndTimer,
                        autoCollapseTimer, blurTimer, panelCloseTimer, patComboTimer, roamTimer, this.updateCheckTimer,
                        helloTimer, holdTimer, stareTimer, tickleTimer, chatPoseTimer, focusStartTimer]) clearTimeout(timer);
                    this.stopBehaviorTimer();
                    this.cancelBehavior();
                    for (const frame of [dragFrame, walkFrame, wakeFrame]) cancelFrame(frame);
                    resolveWakeFrame?.();
                    animator?.destroy();
                    hitObserver?.disconnect();
                    socket?.close();
                    systemTheme.removeEventListener("change", this._themeListener);
                    reducedMotion.removeEventListener("change", this._motionListener);
                    document.removeEventListener("visibilitychange", this._visibilityListener);
                    delete window.__deskPetDiagnostics;
                    window.removeEventListener("pywebviewready", this._desktopListener);
                    window.removeEventListener("deskpet:companion-shown", this._desktopListener);
                    window.removeEventListener("deskpet:companion-hidden", this._hiddenListener);
                    window.removeEventListener("pagehide", this._pageListener);
                    window.removeEventListener("resize", this._resizeListener);
                    window.removeEventListener("blur", this._blurListener);
                    window.removeEventListener("deskpet:outside-click", this._outsideClickListener);
                    window.removeEventListener("deskpet:native-hover", this._nativeHoverListener);
                    window.removeEventListener("deskpet:native-drag-start", this._nativeDragStartListener);
                    window.removeEventListener("deskpet:native-drag-end", this._nativeDragEndListener);
                    window.removeEventListener("focus", this._focusListener);
                    document.removeEventListener("focusin", this._panelGuardListener, true);
                    document.removeEventListener("mousedown", this._panelGuardListener, true);
                },

                get mode() { return this.config.companion_mode ?? "pet"; },
                get companionSurface() { return this.config.companion_surface ?? "glass"; },
                get surfaceLabel() {
                    return { glass: "毛玻璃", solid: "实色", high_contrast: "高对比" }[this.companionSurface] || "毛玻璃";
                },
                get petScale() { return petScales[this.config.pet_size] ?? 1; },
                get edgeClingEnabled() { return this.config.pet_edge_cling_enabled !== false; },
                get chatterEnabled() { return this.config.pet_chatter_enabled !== false; },
                get edgeClingDelayMs() {
                    const sec = Number(this.config.pet_edge_cling_delay_sec);
                    return (Number.isFinite(sec) ? Math.max(10, Math.min(600, sec)) : 35) * 1000;
                },
                get characterId() { void this.characterVersion; return art.petId(this.config.pet_character); },
                get character() { void this.characterVersion; return this.characters[this.characterId]; },
                get characterList() { void this.characterVersion; return Object.values(this.characters); },
                get interactAction() { return this.character.interactActions[this.interactIndex]; },
                get signatureActionList() {
                    const key = `${this.characterId}:${this.characterVersion}`;
                    if (key !== cachedCompSigKey) {
                        cachedCompSigKey = key;
                        cachedCompSigActions = Object.freeze(
                            this.character.signatureActions.map((id) => art.getAction(id)).filter(Boolean),
                        );
                    }
                    return cachedCompSigActions;
                },
                get sharedActionList() {
                    if (!cachedCompSharedActions) {
                        cachedCompSharedActions = Object.freeze(art.listActions({ scope: "shared", category: "shared" }));
                    }
                    return cachedCompSharedActions;
                },
                get moodGroups() {
                    if (!cachedMoodGroups) {
                        cachedMoodGroups = Object.freeze([
                            { id: "positive", label: "积极" },
                            { id: "calm", label: "平静" },
                            { id: "low", label: "低落" },
                        ].map((group) => Object.freeze({
                            ...group,
                            items: Object.freeze(this.moodPresets.filter((item) => item.group === group.id)),
                        })));
                    }
                    return cachedMoodGroups;
                },
                get activeReminder() { return this.reminders?.active_reminder || null; },
                get livelinessLevel() { return this.config.pet_liveliness ?? "normal"; },
                get autoSleepEnabled() { return this.config.pet_auto_sleep !== false; },
                get timeAwareEnabled() { return this.config.pet_time_aware !== false; },
                get roamEnabled() { return this.config.pet_roam_enabled === true; },
                get wakeGreetingEnabled() { return this.config.pet_wake_greeting_enabled !== false; },
                get soundEnabled() { return this.config.sound_enabled === true; },
                get accessoryVisible() { return this.config.pet_accessory_visible !== false; },
                get currentBond() {
                    return this.companionState.bonds?.[this.characterId] || {
                        xp: 0, level: 1, title: "初次相伴", next_level_xp: 25,
                        unlocked_accessories: ["sprout"], equipped_accessory: "none",
                    };
                },
                get equippedAccessory() {
                    return this.accessoryVisible ? (this.currentBond.equipped_accessory || "none") : "none";
                },
                get activeTodosCount() { return this.companionState.todos.filter((todo) => !todo.done).length; },
                get contextPose() {
                    return behavior?.classifyContext({
                        view: this.view, reminderKind: this.activeReminder?.kind,
                        chatError: this.chatError, chatTyping: this.view === "chat" && this.chatInput.trim() && !this.chatSending,
                        chatAnswering: this.chatAnswering, pomodoro: this.pomodoro, focusStarting: this.focusStarting,
                        updateState: this.updateState.state, online: this.online,
                    });
                },
                get edgeMood() {
                    if (this.edgeState !== "clinging") return null;
                    if (this.idleDepthRaw === "asleep") return "sleep";
                    return this.edgePeeking ? "wave" : null;
                },
                get mood() {
                    if (this.dragging) return this.dragPanic ? "s_drag_panic" : "dragging";
                    if (this.holding) return "s_hold";
                    if (this.chatSending) return "thinking";
                    if (this.edgeState === "clinging") return `edge_${this.edgeSide}${this.edgePeeking ? "_peek" : ""}`;
                    if (this.edgeState === "walking") return "walk";
                    if (this.behaviorPose) return this.behaviorPose;
                    if (this.interactPose) return this.interactPose;
                    if (this.contextPose) return this.contextPose;
                    if (this.view === "chat") return this.pinnedMood !== "idle" ? this.pinnedMood : "chat";
                    if (this.patting) return behavior?.patTier(this.patCombo) ?? "pat";
                    if (this.tickling) return "s_tickle";
                    if (this.hoverStare) return "s_stare";
                    if (this.pinnedMood !== "idle") return this.pinnedMood;
                    return behavior?.DEPTH_POSE[this.idleDepth] ?? this.idleAction ?? "idle";
                },
                get animationKey() {
                    return [this.characterId, this.characterVersion, this.mood, this.edgeSide, this.edgeMood, this.walkFacing, this.speaking,
                        this.mode, this.desktopMode, this.companionVisible, this.bubbleSide, this.bubbleVSide,
                        this.patCombo, this.equippedAccessory, this.mood === "chat" ? this.speechSeed : 0].join(":");
                },
                get hitLayoutKey() {
                    return [this.platform, this.mode, this.view, this.panelTab, Boolean(this.activeReminder),
                        this.edgeState, this.bubbleSide, this.bubbleVSide, this.petScale].join(":");
                },
                get canPlayIdle() {
                    return !animationsPaused && this.mode === "pet" && this.view === "collapsed" && !this.dragging && !this.chatSending &&
                        !this.waking && this.edgeState === "none" && (!this.desktopMode || this.companionVisible);
                },
                get idleActionEligible() { return this.canPlayIdle && this.pinnedMood === "idle" && !this.pomodoro.running; },
                get speechLine() {
                    if (this.interactSpeech) return this.interactSpeech;
                    const kind = this.pinnedMood !== "idle" ? this.pinnedMood : "greeting";
                    return art.buildSpeechLine(this.characterId, kind, this.speechSeed);
                },
                get statusState() {
                    if (this.activeReminder) return "reminder";
                    if (this.pomodoro.running) return this.pomodoro.phase === "focus" ? "focus" : "break";
                    return ["full", "pass", "degraded"].includes(this.pinnedMood) ? this.pinnedMood : "idle";
                },
                get statusText() {
                    if (this.activeReminder) {
                        const labels = { water: "💧 记得喝水", eye: "👀 护眼时间", stretch: "🙆 起身伸懒腰" };
                        return labels[this.activeReminder.kind] || "健康提醒";
                    }
                    if (this.pomodoro.running) {
                        const tag = this.pomodoro.phase === "focus" ? "🍅" : "☕";
                        return `${tag} ${this.formatClock(this.pomodoro.remaining_sec)}${this.pomodoro.paused ? " 暂停" : ""}`;
                    }
                    const action = this.interactPose && art.getAction(this.interactPose);
                    if (action) return `${this.character.name} · ${action.label}`;
                    const preset = this.moodPresets.find((item) => item.id === this.pinnedMood);
                    return `${this.character.name} · ${preset?.short ?? "就绪"}`;
                },
                get floatingSubtitle() {
                    if (this.pomodoro.running) {
                        return `${this.pomodoroPhaseLabel} · ${this.formatClock(this.pomodoro.remaining_sec)}`;
                    }
                    const preset = this.moodPresets.find((item) => item.id === this.pinnedMood);
                    return this.pinnedMood !== "idle" ? `${preset?.label ?? ""} · ${this.character.personality}` : this.character.personality;
                },
                get pomodoroPhaseLabel() {
                    if (this.pomodoro.phase === "focus") return this.pomodoro.paused ? "专注（已暂停）" : "专注陪伴中";
                    if (this.pomodoro.phase === "short_break") return "短休放松中";
                    if (this.pomodoro.phase === "long_break") return "长休充电中";
                    return "番茄钟就绪";
                },
                get waterNextLabel() {
                    const rule = this.reminders?.schedules?.water;
                    if (!rule?.enabled) return "定时提醒已关闭";
                    if (rule.remaining_sec == null) return `每 ${rule.interval_min} 分钟提醒`;
                    const mins = Math.max(1, Math.ceil(rule.remaining_sec / 60));
                    return `约 ${mins} 分钟后提醒喝水`;
                },
                get chatProviderLabel() {
                    const p = this.config.ai_provider || "offline";
                    if (p === "offline") return "离线人设陪聊（可在设置接入 AI）";
                    const names = { openai_compat: "OpenAI 兼容", anthropic: "Anthropic", gemini: "Gemini", ollama: "本地 Ollama" };
                    return `${names[p] || p}${this.config.ai_model ? " · " + this.config.ai_model : ""}`;
                },

                syncAnimator() {
                    if (stopped || !animator) return;
                    animator.setState({
                        characterId: this.characterId, pose: this.mood, motion: art.getPoseMotion(this.mood),
                        edgeSide: this.edgeState === "clinging" ? this.edgeSide : null,
                        edgeMood: this.edgeMood,
                        walkFacing: this.walkFacing, speaking: this.speaking, runPhase: "idle",
                        bubbleSide: this.bubbleSide, patCombo: this.patCombo, chatVariant: this.speechSeed,
                        accessory: this.equippedAccessory,
                    });
                    animator.setActive(!animationsPaused);
                },
                stopBehaviorTimer() {
                    if (behaviorInterval !== undefined) {
                        if (typeof clearInterval === "function") clearInterval(behaviorInterval);
                        behaviorInterval = undefined;
                    }
                },
                startBehaviorTimer() {
                    if (!behavior || stopped || animationsPaused || document.hidden || this.mode !== "pet"
                        || (this.desktopMode && !this.companionVisible) || typeof setInterval !== "function") {
                        this.stopBehaviorTimer();
                        return;
                    }
                    if (behaviorInterval !== undefined) return;
                    behaviorInterval = setInterval(() => this.tickBehavior(), 15000);
                },
                syncAnimationVisibility() {
                    if (stopped) return;
                    const shouldResetEdge = this.mode !== "pet" || (this.desktopMode && !this.companionVisible);
                    if (shouldResetEdge || document.hidden) {
                        this.pauseAnimations({ resetEdge: shouldResetEdge });
                    } else this.resumeAnimations();
                },
                pauseIdleForDrag() {
                    this.cancelDesktopRoam();
                    for (const timer of [idleActionTimer, interactTimer, chatterTimer, speakTimer]) clearTimeout(timer);
                    this.idleAction = this.interactPose = null;
                    this.interactSpeech = this.chatterLine = this.outgoingChatterLine = "";
                    this.speaking = false;
                    this.clearPat();
                },
                pauseAnimations({ resetEdge = true } = {}) {
                    this.cancelDesktopRoam();
                    this.stopBehaviorTimer();
                    this.cancelBehavior();
                    const keepEdgeCling = !resetEdge && this.edgeState === "clinging" && Boolean(this.edgeSide);
                    if (animationsPaused) {
                        if (resetEdge && this.edgeState !== "none") {
                            this.edgeState = "none";
                            this.edgeSide = this.walkFacing = null;
                            this.edgePeeking = this.waking = false;
                        }
                        return;
                    }
                    animationsPaused = true;
                    this.pauseIdleForDrag();
                    for (const timer of [patComboTimer, edgeTimer, peekTimer, peekEndTimer, stareTimer, tickleTimer]) clearTimeout(timer);
                    stareTimer = undefined;
                    this.hoverStare = this.tickling = false;
                    tickleEvents = [];
                    this.patCombo = 0;
                    this.lastPatAt = -Infinity;
                    patReadyAt = 0;
                    petHovered = peekHeld = false;
                    ++walkEpoch;
                    cancelFrame(walkFrame);
                    cancelFrame(wakeFrame);
                    resolveWakeFrame?.();
                    if (keepEdgeCling) {
                        this.walkFacing = null;
                        this.edgePeeking = this.waking = false;
                    } else {
                        this.edgeState = "none";
                        this.edgeSide = this.walkFacing = null;
                        this.edgePeeking = this.waking = false;
                    }
                    animator?.pause?.();
                },
                resumeAnimations() {
                    if (!animationsPaused) {
                        this.startBehaviorTimer();
                        this.scheduleRoam();
                        return;
                    }
                    animationsPaused = false;
                    this.tickBehavior();
                    this.startBehaviorTimer();
                    this.syncAnimator();
                    if (this.edgeState === "clinging" && this.edgeSide) {
                        this.schedulePeek();
                    } else {
                        this.scheduleIdleAction();
                        this.touchActivity();
                    }
                    if (this.updateState.state === "available" && this.updateState.latest_version
                        && !giftedVersions.has(this.updateState.latest_version) && this.playBehavior("gift_open")) {
                        giftedVersions.add(this.updateState.latest_version);
                    }
                },
                queueHitRects() {
                    if (stopped || hitQueued) return;
                    hitQueued = true;
                    this.$nextTick(() => {
                        hitQueued = false;
                        this.syncBubbleGeometry();
                        this.syncHitRects();
                    });
                },
                syncBubbleGeometry() {
                    if (stopped || this.mode !== "pet") return;
                    const panel = this.$root.querySelector(".panel");
                    const width = panel?.offsetWidth || 0;
                    const height = panel?.offsetHeight || 0;
                    if (!width || !height) return;
                    const { bubbleSide, bubbleVSide } = this;
                    this.bubbleBoxW = width;
                    this.bubbleBoxH = height;
                    this.bubblePathD = buildSpeechBubblePath(width, height, bubbleSide, bubbleVSide);
                    this.bubbleStrokeD = buildSpeechBubblePath(width, height, bubbleSide, bubbleVSide, .625);
                    this.bubbleInnerD = buildSpeechBubblePath(width, height, bubbleSide, bubbleVSide, 1.5);
                    this.bubbleClipPath = this.bubblePathD ? `path("${this.bubblePathD}")` : "";
                },
                async syncHitRects() {
                    if (stopped || quitting || !this.$root) return;
                    const root = this.$root;
                    const rounded = this.platform === "windows" && this.mode === "floating";
                    const selector = this.mode === "floating" ? ".floating-pill" : ".pet-stage";
                    const elements = [root.querySelector(selector)];
                    if (this.view !== "collapsed" || (this.platform === "windows" && this.panelClosing)) {
                        elements.push(root.querySelector(".panel"));
                    }
                    if (this.platform === "windows" && this.mode === "pet" && this.view === "collapsed") {
                        elements.push(root.querySelector(".pet-chatter"));
                    }
                    if (hitObserver && hitRoot !== elements[0]) {
                        hitObserver.disconnect();
                        hitObserver.observe(root);
                        const panel = root.querySelector(".panel");
                        if (panel) hitObserver.observe(panel);
                        hitRoot = elements[0];
                        if (hitRoot) hitObserver.observe(hitRoot);
                    }
                    if (!window.pywebview?.api?.set_hit_rects) return;
                    pendingHitRects = elements.filter(Boolean).map((element) => {
                        let bounds;
                        if (this.platform === "windows" && element.classList?.contains?.("panel")
                            && Number.isFinite(element.offsetWidth) && element.offsetWidth > 0 && element.offsetHeight > 0) {
                            bounds = [element.offsetLeft, element.offsetTop, element.offsetWidth, element.offsetHeight];
                        } else {
                            const rect = element.getBoundingClientRect?.();
                            bounds = rect ? [rect.x, rect.y, rect.width, rect.height] : [0, 0, 0, 0];
                        }
                        return rounded ? [...bounds, 20, 0] : bounds;
                    }).filter(([, , width, height]) => width > 0 && height > 0);
                    if (hitSending) return;
                    hitSending = true;
                    try {
                        while (!stopped && pendingHitRects) {
                            const rects = pendingHitRects;
                            pendingHitRects = null;
                            const signature = JSON.stringify(rects);
                            if (signature !== lastHitRects) {
                                const revision = hitRevision;
                                await nativeCall("set_hit_rects", rects);
                                if (revision === hitRevision) lastHitRects = signature;
                            }
                        }
                    } catch {
                        lastHitRects = null;
                    } finally {
                        hitSending = false;
                    }
                },

                showChatter(kind = "chatter", durationMs = 4200, seed = null, explicitText = null) {
                    if (stopped || animationsPaused || this.mode !== "pet" || this.view !== "collapsed" || this.edgeState === "clinging") return;
                    if (kind === "chatter" && !this.chatterEnabled && !explicitText) return;
                    this.chatterLine = explicitText || art.buildSpeechLine(this.characterId, kind, seed ?? ++this.speechSeed);
                    clearTimeout(chatterTimer);
                    chatterTimer = setTimeout(() => this.clearChatter(), durationMs);
                },
                clearChatter() {
                    clearTimeout(chatterTimer);
                    if (this.chatterLine) this.outgoingChatterLine = this.chatterLine;
                    this.chatterLine = "";
                },

                playSignatureAction(actionId, customSpeech = null, recordInteraction = true) {
                    if (stopped) return;
                    if (recordInteraction) {
                        sound?.play?.("click");
                        this.recordBondEvent("action");
                    }
                    if (this.edgeState !== "none") this.leaveEdgeCling();
                    this.touchActivity();
                    this.interactPose = actionId;
                    const idx = this.character.interactActions.findIndex((item) => item.id === actionId);
                    let speech = customSpeech;
                    if (!speech) {
                        const hasActionLine = art.hasLinePool(this.characterId, actionId);
                        const kind = hasActionLine ? actionId : idx >= 0 ? "interact" : "chatter";
                        const seed = hasActionLine || idx < 0 ? ++this.speechSeed : idx;
                        speech = art.buildSpeechLine(this.characterId, kind, seed);
                    }
                    this.showInteractionLine(speech);
                    clearTimeout(interactTimer);
                    interactTimer = setTimeout(() => { this.interactPose = null; }, 3800);
                },

                showInteractionLine(speech) {
                    this.speak();
                    if (this.view === "collapsed") this.showChatter("interact", 4200, null, speech);
                    else {
                        this.interactSpeech = speech;
                        this.panelActivity();
                        clearTimeout(chatterTimer);
                        chatterTimer = setTimeout(() => {
                            if (this.interactSpeech === speech) this.interactSpeech = "";
                        }, 3800);
                    }
                },

                async recordBondEvent(kind) {
                    const characterId = this.characterId;
                    const res = await request("/api/companion-state/event", "POST", {
                        kind, character_id: characterId,
                    }).catch(() => null);
                    if (stopped || !res?.leveled_up) return;
                    sound?.play?.("level_up");
                    if (this.characterId === characterId) this.showInteractionLine(`✨ 羁绊升级到 Lv.${res.new_level}！`);
                },

                async equipAccessory(accId) {
                    this.actionError = "";
                    try {
                        const res = await request("/api/companion-state/accessory", "POST", {
                            character_id: this.characterId, accessory_id: accId,
                        });
                        this.updateCompanionState(res);
                        sound?.play?.("click");
                    } catch (error) {
                        this.reportError("更换头饰失败", error);
                    }
                },

                tossToy() {
                    if (stopped) return;
                    const toys = { codex: "coffee_bean", gemini: "banana", claude: "yarn_ball" };
                    if (this.edgeState !== "none") this.leaveEdgeCling();
                    this.touchActivity();
                    animator?.launchToy?.(toys[this.characterId] ?? "star_ball");
                    sound?.play?.("toy_throw");
                    setTimeout(() => { if (!stopped) sound?.play?.("toy_catch"); }, 850);
                    this.showInteractionLine("接住啦！再来一次～ ✨");
                    this.recordBondEvent("toy");
                },

                async sayGoodnight() {
                    this.actionError = "";
                    try {
                        const res = await request("/api/goodnight", "POST", {
                            character_id: this.characterId, pose: "s_asleep", note: this.todoInput.trim() || "",
                        });
                        if (stopped) return;
                        this.updateCompanionState(res);
                        this.selectPinnedMood("sleepy", "晚安啦～明天见，我会记住此刻陪你醒来 🌙");
                        sound?.play?.("pomodoro_done");
                    } catch (error) {
                        this.reportError("保存晚安失败", error);
                    }
                },

                triggerSignatureInteract() {
                    if (stopped || animationsPaused || this.dragging) return;
                    const action = this.interactAction;
                    const seed = this.interactIndex;
                    this.interactIndex = (this.interactIndex + 1) % this.character.interactActions.length;
                    const speech = art.buildSpeechLine(this.characterId, "interact", seed);
                    this.playSignatureAction(action.id, speech);
                },

                selectPinnedMood(moodId, customSpeech = null) {
                    if (stopped) return;
                    if (this.edgeState !== "none") this.leaveEdgeCling();
                    this.touchActivity();
                    this.interactPose = null;
                    clearTimeout(interactTimer);
                    this.pinnedMood = moodId;
                    this.speechSeed++;
                    const speech = customSpeech || art.buildSpeechLine(
                        this.characterId, moodId === "idle" ? "greeting" : moodId, this.speechSeed,
                    );
                    this.interactSpeech = customSpeech || "";
                    this.speak();
                    if (this.view === "collapsed") this.showChatter(moodId === "idle" ? "greeting" : moodId, 3800, this.speechSeed, speech);
                    else this.panelActivity();
                },

                async toggleEdgeClingAction() {
                    if (this.mode !== "pet") return;
                    if (this.edgeState === "none") {
                        this.collapse();
                        this.showChatter("edge", 2800);
                        await this.startEdgeWalk();
                    } else {
                        await this.leaveEdgeCling({ openBubble: false, hop: true });
                    }
                },

                scheduleIdleAction() {
                    clearTimeout(idleActionTimer);
                    if (!behavior || stopped || animationsPaused || reducedMotion.matches || !this.idleActionEligible ||
                        this.idleDepth === "sleepy" || this.idleDepth === "asleep") {
                        this.idleAction = null;
                        return;
                    }
                    const waitMs = randomDelay(...behavior.livelinessDelay(this.livelinessLevel, this.edgeClingEnabled));
                    idleActionTimer = setTimeout(() => {
                        if (!this.idleActionEligible) return;
                        if (this.patting || this.interactPose || this.behaviorPose) {
                            this.scheduleIdleAction();
                            return;
                        }
                        const poses = this.character.idleActions?.length ? this.character.idleActions : ["stretch", "yawn", "hum"];
                        const pick = behavior.pickIdleAction(poses, {
                            weightOf: (id) => art.getAction(id)?.weight ?? 1,
                            slot: this.timeAwareEnabled ? this.timeSlot : null,
                            recent: recentIdlePicks,
                        });
                        recentIdlePicks = [...recentIdlePicks, pick].slice(-3);
                        this.idleAction = pick;
                        const category = art.getAction(pick)?.category;
                        const isSignature = category === "signature" || category === "shared";
                        if (this.chatterEnabled && (!this.edgeClingEnabled || isSignature)) {
                            const chatterKind = art.hasLinePool?.(this.characterId, pick) ? pick : "chatter";
                            this.showChatter(chatterKind, 4200);
                        }
                        idleActionTimer = setTimeout(() => {
                            this.idleAction = null;
                            this.scheduleIdleAction();
                        }, randomDelay(3200, 4200));
                    }, waitMs);
                },

                petPointerEnter(event) {
                    if (event.pointerType !== "mouse" || pointer) return;
                    if (!petHovered) {
                        petHovered = true;
                        this.touchActivity();
                    }
                    this.petHoverMove(event);
                },
                petHoverMove(event) {
                    if (event.pointerType !== "mouse" || pointer) return;
                    const bounds = event.currentTarget.getBoundingClientRect();
                    if (!(bounds.width > 0 && bounds.height > 0)) return;
                    petHovered = true;
                    this.updatePetHover(event.clientX, event.clientY, bounds);
                },
                onNativeHover(detail) {
                    if (stopped) return;
                    if (!detail?.active || this.mode !== "pet") {
                        if (petHovered) this.petPointerLeave();
                        return;
                    }
                    if (pointer) return;
                    const bounds = this.$root?.querySelector?.(".pet-figure")?.getBoundingClientRect?.();
                    const { x, y } = detail;
                    const left = bounds?.left ?? bounds?.x ?? 0;
                    const top = bounds?.top ?? bounds?.y ?? 0;
                    const right = bounds?.right ?? left + bounds?.width;
                    const bottom = bounds?.bottom ?? top + bounds?.height;
                    if (!(bounds?.width > 0 && bounds?.height > 0 && Number.isFinite(x) && Number.isFinite(y)
                        && x >= left && x <= right && y >= top && y <= bottom)) {
                        if (petHovered) this.petPointerLeave();
                        return;
                    }
                    if (!petHovered) {
                        petHovered = true;
                        this.touchActivity();
                    }
                    this.updatePetHover(x, y, bounds);
                },
                updatePetHover(clientX, clientY, bounds) {
                    const left = bounds.left ?? bounds.x ?? 0;
                    const top = bounds.top ?? bounds.y ?? 0;
                    const x = Math.min(1, Math.max(0, (clientX - left) / bounds.width));
                    const y = Math.min(1, Math.max(0, (clientY - top) / bounds.height));
                    animator?.setHover?.(true);
                    animator?.setPointer(x * 2 - 1, y * 2 - 1);
                    if (this.edgeState === "clinging") {
                        if (!peekHeld) {
                            peekHeld = true;
                            clearTimeout(peekTimer);
                            clearTimeout(peekEndTimer);
                            this.edgePeeking = true;
                        }
                        return;
                    }
                    if (!this.canPlayIdle) return;
                    const now = Date.now();
                    if (now - this.lastActiveAt >= 300) this.touchActivity();
                    if (stareTimer === undefined) {
                        stareTimer = setTimeout(() => {
                            if (petHovered && !pointer && this.canPlayIdle && !this.patting) this.hoverStare = true;
                        }, 3000);
                    }
                    if (y >= .6 && now - lastTickleAt >= 8000) {
                        tickleEvents = tickleEvents.filter((time) => now - time <= 1500);
                        tickleEvents.push(now);
                        if (tickleEvents.length >= 25) {
                            tickleEvents = [];
                            lastTickleAt = now;
                            this.tickling = true;
                            this.showChatter("s_tickle", 2400);
                            tickleTimer = setTimeout(() => { this.tickling = false; }, 1800);
                        }
                    }
                    const overHead = y <= .45;
                    if (overHead === headHover) return;
                    headHover = overHead;
                    clearTimeout(patHoverTimer);
                    if (!overHead || Date.now() < patReadyAt) return;
                    patHoverTimer = setTimeout(() => {
                        if (!headHover || pointer || !this.canPlayIdle) return;
                        this.patting = true;
                        const now = Date.now();
                        this.patCombo = now - this.lastPatAt < 12000 ? this.patCombo + 1 : 1;
                        this.lastPatAt = now;
                        clearTimeout(patComboTimer);
                        patComboTimer = setTimeout(() => { this.patCombo = 0; }, 12000);
                        this.showChatter(this.patCombo > 1 ? "pat_combo" : "pat", 2800);
                        sound?.play?.(this.patCombo > 1 ? "pat_combo" : "pat");
                        this.recordBondEvent("pat");
                        if (this.patCombo === 6) this.playBehavior("pat_melt");
                        patReadyAt = now + 1600;
                        clearTimeout(patTimer);
                        patTimer = setTimeout(() => { this.patting = false; }, 1600);
                    }, 420);
                },
                petPointerLeave() {
                    petHovered = false;
                    clearTimeout(stareTimer);
                    stareTimer = undefined;
                    this.hoverStare = false;
                    tickleEvents = [];
                    animator?.setHover?.(false);
                    animator?.setPointer(0, 0);
                    headHover = false;
                    clearTimeout(patHoverTimer);
                    if (!peekHeld) return;
                    peekHeld = false;
                    this.edgePeeking = false;
                    this.schedulePeek();
                },
                clearPat() {
                    headHover = false;
                    clearTimeout(patHoverTimer);
                    clearTimeout(patTimer);
                    this.patting = false;
                },

                onPanelPointerDown() {
                    clearTimeout(blurTimer);
                    panelInteractGuardUntil = Date.now() + 500;
                    this.panelActivity();
                },
                backdropPointerDown(event) {
                    const target = event?.target;
                    const element = target?.closest ? target : target?.parentElement;
                    if (this.view !== "collapsed" && element?.closest && !element.closest(".panel, .pet-stage, .floating-pill")) {
                        this.collapse(false, "backdrop");
                    }
                },
                onWindowBlur() {
                    clearTimeout(blurTimer);
                    blurTimer = setTimeout(() => {
                        const now = Date.now();
                        if (!document.hasFocus() && this.view !== "collapsed" && !this.dragging &&
                            now >= panelInteractGuardUntil &&
                            !["SELECT", "INPUT", "TEXTAREA"].includes(document.activeElement?.tagName)) {
                            this.collapse(false, "blur");
                        }
                    }, 150);
                },
                onOutsideClick() {
                    const now = Date.now();
                    if (this.view !== "collapsed" && !this.dragging && now >= panelInteractGuardUntil) {
                        this.collapse(false, "outside_click");
                    }
                },
                panelActivity() {
                    this.touchActivity();
                    clearTimeout(autoCollapseTimer);
                    if (stopped || this.view !== "chat" || this.panelHovered) return;
                    const delay = this.panelTab === "chat" ? 60000 : 25000;
                    autoCollapseTimer = setTimeout(() => {
                        if (this.view === "chat" && !this.panelHovered && !this.chatSending && document.activeElement?.tagName !== "INPUT") {
                            this.collapse(false, "idle_timeout");
                        }
                    }, delay);
                },
                setPanelTab(tab) {
                    this.panelTab = tab;
                    this.panelActivity();
                    this.queueHitRects();
                    if (tab === "chat") this.scrollChatBottom();
                },
                formatClock(sec) {
                    const safe = Math.max(0, Math.floor(Number(sec) || 0));
                    const m = String(Math.floor(safe / 60)).padStart(2, "0");
                    const s = String(safe % 60).padStart(2, "0");
                    return `${m}:${s}`;
                },
                applyCustomCharacters(packs) {
                    art.registerCustomCharacters(packs);
                    this.characterVersion++;
                    if (window.DeskPetAnimator?.preloadCharacter) {
                        for (const pack of packs || []) {
                            if (pack?.id) window.DeskPetAnimator.preloadCharacter(pack.id);
                        }
                    }
                    this.syncAnimator();
                },
                scrollChatBottom() {
                    this.$nextTick(() => {
                        const el = this.$refs.chatLog;
                        if (el) el.scrollTop = el.scrollHeight;
                    });
                },
                async loadChatHistory() {
                    try {
                        const data = await request(`/api/chat/history?character_id=${encodeURIComponent(this.characterId)}`);
                        if (!stopped && data?.history) {
                            this.chatMessages = data.history;
                            this.scrollChatBottom();
                        }
                    } catch {}
                },
                async sendChat() {
                    const text = this.chatInput.trim();
                    if (!text || this.chatSending) return;
                    this.actionError = "";
                    clearTimeout(chatPoseTimer);
                    this.chatError = this.chatAnswering = false;
                    this.chatInput = "";
                    this.chatSending = true;
                    this.chatMessages = [...this.chatMessages, { role: "user", content: text }];
                    this.scrollChatBottom();
                    this.panelActivity();
                    try {
                        const result = await request("/api/chat/send", "POST", {
                            character_id: this.characterId,
                            message: text,
                        });
                        if (stopped) return;
                        this.chatMessages = result.history || [...this.chatMessages, { role: "assistant", content: result.reply }];
                        this.scrollChatBottom();
                        this.speak();
                        if (!result.mood || result.mood === "idle") {
                            this.chatAnswering = true;
                            chatPoseTimer = setTimeout(() => { this.chatAnswering = false; }, 3000);
                        } else if (art.getAction(result.mood) || Object.hasOwn(art.PET_MOTIONS, result.mood)) {
                            this.interactPose = result.mood;
                            clearTimeout(interactTimer);
                            interactTimer = setTimeout(() => { this.interactPose = null; }, 3400);
                        }
                    } catch (error) {
                        if (stopped) return;
                        this.chatError = true;
                        chatPoseTimer = setTimeout(() => { this.chatError = false; }, 4000);
                        this.reportError("发送聊天失败", error);
                    } finally {
                        this.chatSending = false;
                        this.panelActivity();
                    }
                },
                async clearChat() {
                    this.actionError = "";
                    try {
                        await request("/api/chat/clear", "POST", { character_id: this.characterId });
                        this.chatMessages = [];
                    } catch (error) {
                        this.reportError("清空对话失败", error);
                    }
                },
                async askClipboard(mode = "explain") {
                    if (this.clipBusy || this.chatSending) return;
                    this.clipBusy = true;
                    const readText = (result) => (typeof result === "string" ? result : result?.text)?.trim() || "";
                    try {
                        let text = "";
                        try {
                            const result = window.pywebview?.api?.read_clipboard_text
                                ? await nativeCall("read_clipboard_text")
                                : await request("/api/clipboard/read", "POST");
                            text = readText(result);
                        } catch {}
                        if (!text) text = readText(await navigator.clipboard?.readText?.());
                        if (!text) {
                            this.actionError = "剪贴板里暂时没有可读取的文字";
                            return;
                        }
                        if (stopped || this.chatSending) return;
                        const prompts = {
                            explain: "请简明解释以下内容：\n",
                            translate: "请翻译以下内容（中英互译）：\n",
                            polish: "请润色以下文字使其更流畅自然：\n",
                            summarize: "请用 3 条要点总结以下内容：\n",
                        };
                        this.chatInput = (prompts[mode] ?? prompts.explain) + text;
                        await this.sendChat();
                    } catch {
                        this.actionError = "剪贴板里暂时没有可读取的文字";
                    } finally {
                        this.clipBusy = false;
                    }
                },
                updateCompanionState(res) {
                    if (!stopped) this.companionState = res.state ?? res.companion_state ?? res;
                },
                async addTodo() {
                    const text = this.todoInput.trim();
                    if (!text || this.todoBusy || this.activeTodosCount >= 5) return;
                    this.todoBusy = true;
                    this.actionError = "";
                    try {
                        const res = await request("/api/todos", "POST", { text });
                        this.updateCompanionState(res);
                        this.todoInput = "";
                        sound?.play?.("click");
                    } catch (error) {
                        this.reportError("添加待办失败", error);
                    } finally {
                        this.todoBusy = false;
                    }
                },
                async toggleTodo(todo) {
                    if (this.todoBusy) return;
                    this.todoBusy = true;
                    this.actionError = "";
                    try {
                        const res = await request(`/api/todos/${encodeURIComponent(todo.id)}`, "PATCH", {
                            done: !todo.done, character_id: this.characterId,
                        });
                        this.updateCompanionState(res);
                        if (res.awarded) {
                            sound?.play?.("todo_done");
                            this.playSignatureAction("u_cheer", "太棒啦！「" + todo.text + "」搞定！给你撒礼花 🎉", false);
                        }
                    } catch (error) {
                        this.reportError("更新待办失败", error);
                    } finally {
                        this.todoBusy = false;
                    }
                },
                async deleteTodo(todoId) {
                    if (this.todoBusy) return;
                    this.todoBusy = true;
                    this.actionError = "";
                    try {
                        const res = await request(`/api/todos/${encodeURIComponent(todoId)}`, "DELETE");
                        this.updateCompanionState(res);
                    } catch (error) {
                        this.reportError("删除待办失败", error);
                    } finally {
                        this.todoBusy = false;
                    }
                },
                pinTodoToPomodoro(todo) {
                    this.pomoStartPhase = "focus";
                    return this.startPomodoro(todo.text);
                },
                async startPomodoro(taskLabel) {
                    this.actionError = "";
                    try {
                        const pomodoro = await request("/api/pomodoro/start", "POST", {
                            phase: this.pomoStartPhase, task_label: taskLabel,
                        });
                        if (stopped) return;
                        this.pomodoro = pomodoro;
                        this.leaveEdgeCling({ hop: false });
                        this.speak();
                        if (pomodoro.phase === "focus") {
                            this.focusStarting = true;
                            clearTimeout(focusStartTimer);
                            focusStartTimer = setTimeout(() => { this.focusStarting = false; }, 1600);
                            this.playBehavior("focus_start");
                        }
                    } catch (error) {
                        this.reportError("启动番茄钟失败", error);
                    }
                },
                async pausePomodoro() {
                    try { this.pomodoro = await request("/api/pomodoro/pause", "POST"); }
                    catch (error) { this.reportError("暂停失败", error); }
                },
                async resumePomodoro() {
                    try { this.pomodoro = await request("/api/pomodoro/resume", "POST"); }
                    catch (error) { this.reportError("继续失败", error); }
                },
                async skipPomodoro() {
                    try { this.pomodoro = await request("/api/pomodoro/skip", "POST"); }
                    catch (error) { this.reportError("跳过失败", error); }
                },
                async resetPomodoro() {
                    try { this.pomodoro = await request("/api/pomodoro/reset", "POST"); }
                    catch (error) { this.reportError("重置失败", error); }
                },
                async ackReminder(kind = "water") {
                    this.actionError = "";
                    try {
                        this.reminders = await request("/api/reminders/ack", "POST", { kind });
                        this.playSignatureAction(kind === "water" ? "full" : "pass",
                            kind === "water" ? `喝水打卡成功！今日已喝 ${this.reminders.water_cups_today} 杯 💧` : "太棒了，健康打卡完成 ✨", false);
                    } catch (error) {
                        this.reportError("打卡失败", error);
                    }
                },
                async pickBreakActivity(kind) {
                    if (!this.breakPickPending) return;
                    this.breakPickPending = false;
                    this.actionError = "";
                    try {
                        this.reminders = await request("/api/reminders/ack", "POST", { kind });
                        if (stopped) return;
                        const lines = {
                            water: "喝杯水，慢慢放松一下 💧",
                            eye: "看看远处，让眼睛歇一会儿 👀",
                            stretch: "伸个懒腰，活动一下肩颈 🤸",
                        };
                        sound?.play?.("reminder");
                        this.playSignatureAction(`s_remind_${kind}`, lines[kind], false);
                    } catch (error) {
                        this.breakPickPending = true;
                        this.reportError("休息打卡失败", error);
                    }
                },
                async snoozeReminder(kind = "water") {
                    try {
                        this.reminders = await request("/api/reminders/snooze", "POST", { kind, minutes: 10 });
                    } catch (error) {
                        this.reportError("延后提醒失败", error);
                    }
                },

                reportError(label, error) { this.actionError = `${label} · ${error.message}`; },
                applyTheme() {
                    const theme = this.config.theme ?? "light";
                    document.documentElement.dataset.theme = theme === "system" ? (systemTheme.matches ? "dark" : "light") : theme;
                    document.documentElement.dataset.surface = this.companionSurface;
                },
                applyConfig(settings, firstLoad = false) {
                    if (stopped) return;
                    const previous = this.config;
                    const previousMode = this.mode;
                    if (settings.companion_mode && settings.companion_mode !== "pet") {
                        this.leaveEdgeCling();
                        this.bubbleVSide = "bottom";
                    }
                    if (settings.pet_edge_cling_enabled === false && this.edgeSide) this.leaveEdgeCling();
                    if (settings.pet_chatter_enabled === false) this.clearChatter();
                    this.config = { ...previous, ...settings };
                    sound?.setEnabled?.(this.soundEnabled);
                    sound?.setVolume?.(Number(this.config.sound_volume ?? 0.35));
                    if (this.roamEnabled && previous.pet_roam_enabled !== true) this.scheduleRoam();
                    if (!this.roamEnabled) this.cancelDesktopRoam();
                    if (this.mode !== previousMode) {
                        this.syncAnimationVisibility();
                        lastHitRects = null;
                        hitRevision++;
                        this.queueHitRects();
                    }
                    this.applyTheme();
                    if (this.config.pet_character !== previous.pet_character) {
                        recentIdlePicks = [];
                        this.actionTab = "mine";
                        this.interactIndex = 0;
                        this.interactPose = null;
                        this.interactSpeech = "";
                        this.clearChatter();
                        if (!firstLoad) this.playBehavior("character_enter");
                    }
                    if (firstLoad || this.mode !== previous.companion_mode || this.config.pet_size !== previous.pet_size) {
                        this.syncWindowSize();
                        this.touchActivity();
                    }
                    if (this.config.pet_edge_cling_enabled !== previous.pet_edge_cling_enabled
                        || this.config.pet_edge_cling_delay_sec !== previous.pet_edge_cling_delay_sec) {
                        this.scheduleIdleEdge();
                        this.scheduleIdleAction();
                    }
                    if (this.config.pet_liveliness !== previous.pet_liveliness) this.scheduleIdleAction();
                    if (this.config.pet_auto_sleep !== previous.pet_auto_sleep) this.tickBehavior();
                },
                async saveConfig(patch) {
                    this.actionError = "";
                    try {
                        this.applyConfig(await request("/api/config", "PUT", patch));
                    } catch (error) {
                        this.reportError("保存设置失败", error);
                    }
                },
                async switchMode() {
                    const companion_mode = this.mode === "pet" ? "floating" : "pet";
                    if (companion_mode === "floating") await this.leaveEdgeCling();
                    return this.saveConfig({ companion_mode });
                },
                choosePet(id) { return this.saveConfig({ pet_character: id }); },
                characterLabel(pet) {
                    const builtin = { codex: "Codex", gemini: "Gemini", claude: "Claude" };
                    return builtin[pet.id] || pet.name;
                },
                cycleSurface() {
                    const surfaces = ["glass", "solid", "high_contrast"];
                    const next = (surfaces.indexOf(this.companionSurface) + 1) % surfaces.length;
                    return this.saveConfig({ companion_surface: surfaces[next] });
                },

                async refreshNativeTransparency() {
                    try {
                        const reduced = await nativeCall("get_reduce_transparency");
                        if (!stopped && typeof reduced === "boolean") {
                            document.documentElement.toggleAttribute("data-reduce-transparency", reduced);
                        }
                    } catch {}
                },
                async refreshDesktop() {
                    const native = Boolean(window.pywebview?.api);
                    document.body.classList.toggle("browser-preview", !native);
                    this.desktopMode = native;
                    this.syncAnimationVisibility();
                    this.queueHitRects();
                    this.touchActivity();
                    if (!native) return;
                    this.refreshNativeTransparency();
                    try {
                        const status = await nativeCall("get_desktop_status");
                        if (stopped) return;
                        if (status?.platform) this.platform = status.platform;
                        this.companionVisible = Boolean(status?.companion_visible);
                        this.syncAnimationVisibility();
                        if (this.companionVisible) {
                            const bounds = await this.getCompanionBounds();
                            const petRect = this.mode === "pet" ? petScreenRect(bounds, this.bubbleSide, this.bubbleVSide, this.petScale) : null;
                            if (bounds?.ok && this.view === "collapsed" && this.edgeState === "none" && !pointer &&
                                    !(this.platform === "windows" && onSecondaryScreen(bounds, petRect))) {
                                const workTop = bounds.work_top ?? 0;
                                const outOfBounds = bounds.x < 0 || bounds.y < workTop
                                    || bounds.x + bounds.width > bounds.screen_width
                                    || bounds.y + bounds.height > bounds.screen_height;
                                if (this.mode === "pet" && !this.dragging && outOfBounds) {
                                    await this.normalizePetAnchor(bounds);
                                } else {
                                    this.bubbleSide = nearestSide(bounds);
                                }
                            }
                        }
                        this.syncWindowSize();
                        this.touchActivity();
                    } catch (error) {
                        this.reportError("无法读取桌面窗口状态", error);
                    }
                },
                syncWindowSize() {
                    const [width, height] = previewDimensions(this.mode, this.petScale);
                    if (!this.desktopMode && previewPosition) {
                        const old = this.previewBounds();
                        previewSize = [width, height];
                        const next = this.previewBounds();
                        const x = this.bubbleSide === "left" ? old.x : old.x + old.width - next.width;
                        const y = this.bubbleVSide === "top" ? old.y : old.y + old.height - next.height;
                        const clinging = this.edgeState === "clinging";
                        this.setPreviewPosition(
                            clinging && isHorizontalEdge(this.edgeSide) ? wallX(this.edgeSide, next) : x,
                            clinging && !isHorizontalEdge(this.edgeSide) ? wallY(this.edgeSide, next) : y,
                            this.mode === "pet",
                        );
                    } else {
                        previewSize = [width, height];
                    }
                    document.body.style.setProperty("--preview-width", `${width}px`);
                    document.body.style.setProperty("--preview-height", `${height}px`);
                    const epoch = ++resizeEpoch;
                    if (!this.companionVisible) return;
                    const transition = edgeMotion;
                    resizeQueue = resizeQueue.then(async () => {
                        await transition.catch(() => {});
                        if (!stopped && epoch === resizeEpoch && this.companionVisible) {
                            if (this.bubbleVSide === "top") {
                                return nativeCall("set_companion_expanded", this.view, null, null, this.bubbleSide, "top");
                            }
                            return nativeCall("set_companion_expanded", this.view, null, null, this.bubbleSide);
                        }
                    }).catch((error) => this.reportError("无法调整伴侣窗口", error));
                },
                speak() {
                    if (animationsPaused) return;
                    this.speaking = true;
                    clearTimeout(speakTimer);
                    speakTimer = setTimeout(() => { this.speaking = false; }, 1800);
                },
                setView(view) {
                    if (stopped) return;
                    const opening = view !== "collapsed" && this.view !== view;
                    const closing = view === "collapsed" && this.view !== "collapsed";
                    this.view = view;
                    if (closing) this.panelHovered = false;
                    if (view !== "collapsed" || closing) {
                        clearTimeout(panelCloseTimer);
                        this.panelClosing = closing && !reducedMotion.matches;
                        if (this.panelClosing) {
                            panelCloseTimer = setTimeout(() => {
                                this.panelClosing = false;
                                if (this.platform === "windows") this.queueHitRects();
                            }, 190);
                        }
                    }
                    this.confirmQuit = false;
                    clearTimeout(quitTimer);
                    if (opening) {
                        this.cancelDesktopRoam();
                        this.speechSeed++;
                        this.interactSpeech = "";
                        this.clearChatter();
                    }
                    if (view !== "collapsed") this.speak();
                    else this.interactSpeech = "";
                    this.panelActivity();
                    this.queueHitRects();
                    this.syncWindowSize();
                },
                collapse(restoreFocus = false, reason = "manual") {
                    if (this.view === "collapsed") return;
                    if (reason !== "manual") {
                        const detail = { reason, mode: this.mode, view: this.view, time: Date.now() };
                        const events = window.__deskPetCompanionEvents ??= [];
                        events.push({ event: "collapse", ...detail });
                        if (events.length > 50) events.splice(0, events.length - 50);
                        console.debug("Companion collapse", detail);
                        Promise.resolve().then(() => nativeCall("log_companion_event", "collapse", detail)).catch(() => {});
                    }
                    this.actionError = "";
                    this.setView("collapsed");
                    if (restoreFocus) {
                        this.$root?.querySelector(this.mode === "pet" ? ".pet-stage" : ".floating-grip")?.focus();
                    }
                },
                toggleBubble() {
                    sound?.play?.("click");
                    if (this.mode === "pet") animator?.triggerClickFeedback?.();
                    if (this.edgeState !== "none" || this.waking) return this.leaveEdgeCling({ openBubble: true });
                    if (this.view !== "collapsed") this.collapse();
                    else this.setView("chat");
                },
                async hideCompanion() {
                    try {
                        await this.leaveEdgeCling();
                        const result = window.pywebview?.api?.hide_companion
                            ? await nativeCall("hide_companion")
                            : await request("/api/desktop/companion/hide", "POST");
                        if (result?.ok === false) throw new Error("窗口不可用");
                        this.companionVisible = false;
                        this.pauseAnimations();
                        this.collapse(false, "hide");
                        this.touchActivity();
                    } catch (error) {
                        this.reportError("无法隐藏窗口", error);
                    }
                },
                get updateBusy() {
                    return ["downloading", "verifying", "installing", "restarting", "applying"].includes(this.updateState.state);
                },
                get updateAvailableBanner() {
                    return Boolean(this.updateState.update_available && !this.updateState.ignored);
                },
                get showUpdateBanner() {
                    return this.updateBusy || this.updateAvailableBanner;
                },
                get updateStageText() {
                    const labels = {
                        downloading: "正在下载更新…",
                        verifying: "正在验证更新…",
                        installing: "正在安装更新…",
                        applying: "正在应用更新…",
                        restarting: "正在重启…",
                    };
                    return labels[this.updateState.state] || "正在更新…";
                },
                get updateProgressValue() {
                    return Math.max(0, Math.min(100, Number(this.updateState.progress_percent ?? this.updateState.progress) || 0));
                },
                async checkForUpdates(force = true) {
                    if (this.updateChecking || this.updateBusy) return;
                    this.updateChecking = true;
                    try {
                        const update = await request("/api/update/check", "POST", { force });
                        if (update?.state) this.updateState = update;
                    } catch (error) {
                        if (force) this.reportError("无法检查更新", error);
                    } finally {
                        this.updateChecking = false;
                    }
                },
                async installUpdate() {
                    if (this.updateBusy || !this.updateAvailableBanner || !this.updateState.can_self_update) return;
                    try {
                        const update = await request("/api/update/install", "POST");
                        if (update?.state) this.updateState = update;
                    } catch (error) {
                        this.reportError("无法安装更新", error);
                    }
                },
                async ignoreUpdate() {
                    const version = this.updateState.latest_version;
                    if (this.updateBusy || !version) return;
                    try {
                        const update = await request("/api/update/ignore", "POST", { version });
                        if (update?.state) this.updateState = update;
                        else if (this.updateState.latest_version === version) this.updateState.ignored = true;
                    } catch (error) {
                        this.reportError("无法忽略更新", error);
                    }
                },
                openUpdateDetails() {
                    const url = this.updateState.release_url;
                    if (this.desktopMode) {
                        if (!url) return this.openSettingsWindow();
                        return request("/api/update/open-release", "POST")
                            .catch(() => this.openSettingsWindow());
                    }
                    if (typeof url === "string" && /^https?:\/\//i.test(url)) {
                        window.open(url, "_blank", "noopener,noreferrer");
                    } else {
                        this.openSettingsWindow();
                    }
                },
                onUpdateFooterClick() {
                    if (this.updateAvailableBanner) {
                        if (this.updateState.can_self_update) return this.installUpdate();
                        return this.openUpdateDetails();
                    }
                    return this.checkForUpdates();
                },
                async openSettingsWindow() {
                    lastClickAt = -Infinity;
                    if (!this.desktopMode) {
                        location.assign("/");
                        return;
                    }
                    try {
                        this.collapse();
                        await nativeCall("open_settings_window");
                    } catch (error) {
                        this.reportError("无法打开设置窗口", error);
                    }
                },
                async quitApp() {
                    if (!this.confirmQuit) {
                        this.confirmQuit = true;
                        quitTimer = setTimeout(() => { this.confirmQuit = false; }, 4000);
                        return;
                    }
                    clearTimeout(quitTimer);
                    quitting = true;
                    pendingHitRects = null;
                    try {
                        try {
                            await request("/api/desktop/quit", "POST");
                        } catch (httpError) {
                            if (window.pywebview?.api?.quit_app) await nativeCall("quit_app");
                            else throw httpError;
                        }
                        this.destroy();
                    } catch (error) {
                        quitting = false;
                        this.confirmQuit = false;
                        this.reportError("无法退出", error);
                    }
                },

                previewBounds() {
                    const [screen_width, screen_height] = previewScreen;
                    const width = Math.min(previewSize[0], screen_width);
                    const height = Math.min(previewSize[1], screen_height);
                    const { x, y } = previewPosition ?? { x: (screen_width - width) / 2, y: (screen_height - height) / 2 };
                    return { ok: true, x, y, width, height, screen_width, screen_height, work_top: 0 };
                },
                setPreviewPosition(x, y, allowFlushEdge, freeDrag = false) {
                    const bounds = this.previewBounds();
                    const { width, height, screen_width, screen_height, work_top } = bounds;
                    const margin = allowFlushEdge ? 0 : 8;
                    let minX = margin, maxX = screen_width - width - margin;
                    let minY = work_top + margin, maxY = screen_height - height - margin;
                    if (freeDrag && this.mode === "pet" && this.view === "collapsed") {
                        const offset = petOffset(this.bubbleSide, this.bubbleVSide, bounds, this.petScale);
                        const pet = petDimensions(this.petScale);
                        minX = -offset.x;
                        maxX = screen_width - offset.x - pet.width;
                        minY = work_top - offset.y;
                        maxY = screen_height - offset.y - pet.height;
                    }
                    const nx = Math.round(clampPosition(x, minX, maxX));
                    const ny = Math.round(clampPosition(y, minY, maxY));
                    previewPosition = { x: nx, y: ny };
                    document.body.style.setProperty("--preview-x", `${nx}px`);
                    document.body.style.setProperty("--preview-y", `${ny}px`);
                    let edge = null;
                    if (allowFlushEdge) {
                        if (nx <= 2) edge = "left";
                        else if (nx >= screen_width - width - 2) edge = "right";
                        else if (ny <= work_top + 2) edge = "top";
                        else if (ny >= screen_height - height - 2) edge = "bottom";
                    }
                    return { ok: true, x: nx, y: ny, edge, screen_width, screen_height, work_top };
                },
                getCompanionBounds() {
                    return this.desktopMode ? nativeCall("get_companion_bounds") : this.previewBounds();
                },
                async moveCompanion(x, y, allowFlushEdge, anchorSide, anchorVertical) {
                    if (!this.desktopMode) return this.setPreviewPosition(x, y, allowFlushEdge);
                    const args = [x, y, allowFlushEdge];
                    if (anchorSide !== undefined || anchorVertical !== undefined) args.push(anchorSide ?? null);
                    if (anchorVertical !== undefined) args.push(anchorVertical);
                    return nativeCall("move_companion_to", ...args);
                },
                async normalizePetAnchor(bounds) {
                    const pet = petScreenRect(bounds, this.bubbleSide, this.bubbleVSide, this.petScale);
                    const nextSide = nearestSide({ ...bounds, ...pet });
                    const nextVSide = desiredVSide(pet.y, bounds, this.petScale);
                    const offset = petOffset(nextSide, nextVSide, bounds, this.petScale);
                    const x = clampPosition(pet.x - offset.x, 0, wallX("right", bounds));
                    const y = clampPosition(pet.y - offset.y, wallY("top", bounds), wallY("bottom", bounds));
                    if (this.bubbleSide === nextSide && this.bubbleVSide === nextVSide && bounds.x === x && bounds.y === y) return;
                    this.bubbleSide = nextSide;
                    this.bubbleVSide = nextVSide;
                    const result = await this.moveCompanion(x, y, true, nextSide, nextVSide);
                    if (!result?.ok) throw new Error("无法移动桌宠");
                },
                playBehavior(name) {
                    if (stopped || animationsPaused) return false;
                    return Boolean(sequencer?.play(name));
                },
                cancelBehavior() {
                    sequencer?.cancel();
                    this.behaviorPose = null;
                },
                tickBehavior() {
                    if (!behavior || stopped) return;
                    const now = Date.now();
                    const idleMs = now - this.lastActiveAt;
                    const previousSlot = this.timeSlot;
                    const previousDepth = this.idleDepth;
                    this.timeSlot = behavior.timeSlot(new Date(now).getHours());
                    this.idleDepthRaw = behavior.idleDepth(idleMs, { autoSleep: this.autoSleepEnabled });
                    this.idleDepth = this.idleActionEligible ? this.idleDepthRaw : "idle";
                    if (this.idleDepth !== previousDepth && ["sleepy", "asleep"].includes(this.idleDepth)) {
                        this.scheduleIdleAction();
                    }
                    if (previousSlot !== "late_night" && this.timeSlot === "late_night" && this.timeAwareEnabled &&
                        idleMs >= 60000 && now - lastLateNightAt >= 1800000 && !animationsPaused) {
                        this.playBehavior("late_night");
                        lastLateNightAt = now;
                    }
                },
                touchActivity() {
                    const previousDepth = this.idleDepth;
                    this.lastActiveAt = Date.now();
                    this.idleDepth = this.idleDepthRaw = "idle";
                    if (previousDepth === "asleep") this.playBehavior("wake_up");
                    if (previousDepth === "sleepy" || previousDepth === "asleep") this.scheduleIdleAction();
                    this.scheduleIdleEdge();
                    this.scheduleRoam();
                },
                scheduleRoam() {
                    clearTimeout(roamTimer);
                    if (stopped || animationsPaused || reducedMotion.matches || !this.roamEnabled ||
                        !this.canPlayIdle || pointer || this.edgeState !== "none" ||
                        this.pinnedMood !== "idle" || this.pomodoro.running) return;
                    roamTimer = setTimeout(() => this.startDesktopRoam(), randomDelay(25000, 45000));
                },
                cancelDesktopRoam() {
                    clearTimeout(roamTimer);
                    if (roamEpoch === null) return;
                    const ownsWalk = roamEpoch === walkEpoch;
                    roamEpoch = null;
                    if (!ownsWalk) return;
                    ++walkEpoch;
                    cancelFrame(walkFrame);
                    if (this.edgeState === "walking") {
                        this.edgeState = "none";
                        this.walkFacing = null;
                    }
                },
                async startDesktopRoam() {
                    const canStart = () => !stopped && this.roamEnabled && this.canPlayIdle &&
                        !pointer && this.edgeState === "none" && !reducedMotion.matches &&
                        this.pinnedMood === "idle" && !this.pomodoro.running;
                    if (!canStart() || roamEpoch !== null) return;
                    clearTimeout(roamTimer);
                    const epoch = roamEpoch = ++walkEpoch;
                    const valid = () => !stopped && epoch === walkEpoch;
                    try {
                        await resizeQueue;
                        await edgeMotion.catch(() => {});
                        if (!valid() || !canStart()) return;
                        const bounds = await this.getCompanionBounds();
                        if (!valid() || !canStart()) return;
                        if (!bounds?.ok) throw new Error("无法读取窗口位置");
                        const pet = petScreenRect(bounds, this.bubbleSide, this.bubbleVSide, this.petScale);
                        if (this.platform === "windows" && onSecondaryScreen(bounds, pet)) return;
                        const minX = 12;
                        const maxX = Math.max(minX, wallX("right", bounds) - 12);
                        const distance = randomDelay(90, 220);
                        let direction = Math.random() < .5 ? -1 : 1;
                        const leftSpace = bounds.x - minX;
                        const rightSpace = maxX - bounds.x;
                        if (direction < 0 && leftSpace < distance && rightSpace > leftSpace ||
                            direction > 0 && rightSpace < distance && leftSpace > rightSpace) direction *= -1;
                        const targetX = clampPosition(Math.round(bounds.x + direction * distance), minX, maxX);
                        if (targetX === bounds.x) return;
                        this.cancelBehavior();
                        this.edgeState = "walking";
                        this.walkFacing = targetX < bounds.x ? "left" : "right";
                        let position = bounds.x;
                        let sent = bounds.x;
                        let previousTime = performance.now();
                        const step = async (time) => {
                            if (!valid()) return;
                            if (animationsPaused || pointer || reducedMotion.matches || !this.roamEnabled ||
                                this.view !== "collapsed" || this.pinnedMood !== "idle" || this.pomodoro.running) {
                                this.cancelDesktopRoam();
                                return;
                            }
                            const remaining = targetX - position;
                            const elapsed = Math.max(0, Math.min(time - previousTime, 64));
                            position += Math.sign(remaining) * Math.min(Math.abs(remaining), WALK_SPEED_PX_PER_SEC * .65 * elapsed / 1000);
                            previousTime = time;
                            const nextX = clampPosition(Math.round(position), minX, maxX);
                            if (nextX !== sent) {
                                sent = nextX;
                                try {
                                    edgeMotion = this.moveCompanion(nextX, bounds.y, false, this.bubbleSide, this.bubbleVSide);
                                    if (!(await edgeMotion)?.ok) throw new Error("无法移动桌宠");
                                } catch (error) {
                                    if (valid()) {
                                        this.cancelDesktopRoam();
                                        this.edgeMoveFailed(error);
                                    }
                                    return;
                                }
                            }
                            if (!valid()) return;
                            if (position !== targetX) {
                                walkFrame = requestFrame(step);
                                return;
                            }
                            this.cancelDesktopRoam();
                            if (this.chatterEnabled && Math.random() < .35) {
                                this.showChatter(Math.random() < .5 ? "u_wonder" : "u_wave", 2800);
                            }
                            this.scheduleRoam();
                        };
                        walkFrame = requestFrame(step);
                    } catch (error) {
                        if (valid()) {
                            this.cancelDesktopRoam();
                            this.edgeMoveFailed(error);
                        }
                    } finally {
                        if (valid() && this.edgeState === "none") {
                            roamEpoch = null;
                            this.scheduleRoam();
                        }
                    }
                },
                scheduleIdleEdge() {
                    clearTimeout(edgeTimer);
                    if (stopped || animationsPaused || reducedMotion.matches || !this.edgeClingEnabled || !this.canPlayIdle || pointer) return;
                    edgeTimer = setTimeout(() => {
                        if (!stopped && !reducedMotion.matches && this.edgeClingEnabled && this.canPlayIdle && !pointer) {
                            this.startEdgeWalk();
                        }
                    }, Math.max(0, this.lastActiveAt + this.edgeClingDelayMs - Date.now()));
                },
                async startEdgeWalk(preferredEdge = null) {
                    this.cancelDesktopRoam();
                    if (stopped || !this.canPlayIdle || pointer) return;
                    this.cancelBehavior();
                    const epoch = ++walkEpoch;
                    const valid = () => !stopped && epoch === walkEpoch;
                    try {
                        await resizeQueue;
                        await edgeMotion.catch(() => {});
                        if (!valid()) return;
                        const bounds = await this.getCompanionBounds();
                        if (!valid() || !this.canPlayIdle || pointer) return;
                        if (!bounds?.ok) throw new Error("无法读取窗口位置");
                        const pet = petScreenRect(bounds, this.bubbleSide, this.bubbleVSide, this.petScale);
                        if (this.platform === "windows" && onSecondaryScreen(bounds, pet)) return;
                        const side = preferredEdge ?? nearestEdge(bounds, this.bubbleSide, this.bubbleVSide, this.petScale);
                        const horizontal = isHorizontalEdge(side);
                        this.edgeState = "walking";
                        this.edgeSide = side;
                        this.walkFacing = horizontal ? side : null;
                        this.bubbleSide = horizontal ? side : nearestSide({ ...bounds, ...pet });
                        this.bubbleVSide = horizontal ? desiredVSide(pet.y, bounds, this.petScale) : side;
                        const offset = petOffset(this.bubbleSide, this.bubbleVSide, bounds, this.petScale);
                        edgeMotion = this.moveCompanion(pet.x - offset.x, pet.y - offset.y, true,
                            this.bubbleSide, this.bubbleVSide);
                        const origin = await edgeMotion;
                        if (!valid()) return;
                        if (!origin?.ok) throw new Error("无法移动桌宠");
                        if (reducedMotion.matches) {
                            await this.enterEdgeCling(side, horizontal ? origin.y : origin.x);
                            return;
                        }
                        const target = horizontal ? wallX(side, bounds) : wallY(side, bounds);
                        let position = horizontal ? origin.x : origin.y;
                        let sent = Math.round(position);
                        let previousTime = performance.now();
                        const step = async (time) => {
                            if (!valid()) return;
                            const remaining = Math.abs(target - position);
                            if (remaining <= 1) {
                                await this.enterEdgeCling(side, horizontal ? origin.y : origin.x);
                                return;
                            }
                            const speed = WALK_SPEED_PX_PER_SEC * Math.max(.28, Math.min(1, remaining / 42));
                            const elapsed = Math.max(0, Math.min(time - previousTime, 64));
                            const distance = Math.min(remaining, speed * elapsed / 1000);
                            previousTime = time;
                            position += Math.sign(target - position) * distance;
                            const next = Math.round(position);
                            if (next !== sent) {
                                sent = next;
                                try {
                                    edgeMotion = this.moveCompanion(horizontal ? next : origin.x, horizontal ? origin.y : next,
                                        true, this.bubbleSide, this.bubbleVSide);
                                    if (!(await edgeMotion)?.ok) throw new Error("无法移动桌宠");
                                } catch (error) {
                                    if (valid()) this.edgeMoveFailed(error);
                                    return;
                                }
                            }
                            if (valid()) walkFrame = requestFrame(step);
                        };
                        walkFrame = requestFrame(step);
                    } catch (error) {
                        if (valid()) this.edgeMoveFailed(error);
                    }
                },
                async enterEdgeCling(side, coord) {
                    const epoch = ++walkEpoch;
                    const valid = () => !stopped && epoch === walkEpoch;
                    cancelFrame(walkFrame);
                    clearTimeout(edgeTimer);
                    this.edgeState = "walking";
                    this.edgeSide = side;
                    const horizontal = isHorizontalEdge(side);
                    if (horizontal) this.bubbleSide = side;
                    else this.bubbleVSide = side;
                    try {
                        const bounds = await this.getCompanionBounds();
                        if (!valid()) return;
                        if (!bounds?.ok) throw new Error("无法读取窗口位置");
                        const x = horizontal ? wallX(side, bounds) : coord;
                        const y = horizontal ? coord : wallY(side, bounds);
                        edgeMotion = this.moveCompanion(x, y, true, this.bubbleSide, this.bubbleVSide);
                        const result = await edgeMotion;
                        if (!valid()) return;
                        if (!result?.ok) throw new Error("无法贴到屏幕边缘");
                        this.edgeState = "clinging";
                        this.walkFacing = null;
                        this.edgePeeking = peekHeld = false;
                        this.schedulePeek();
                    } catch (error) {
                        if (valid()) this.edgeMoveFailed(error);
                    }
                },
                edgeMoveFailed(error) {
                    this.edgeState = "none";
                    this.edgeSide = this.walkFacing = null;
                    this.touchActivity();
                    this.reportError("无法移动桌宠", error);
                },
                schedulePeek() {
                    clearTimeout(peekTimer);
                    clearTimeout(peekEndTimer);
                    if (stopped || animationsPaused || reducedMotion.matches || this.edgeState !== "clinging" || peekHeld) return;
                    peekTimer = setTimeout(() => {
                        if (this.edgeState !== "clinging" || peekHeld) return;
                        this.edgePeeking = true;
                        peekEndTimer = setTimeout(() => {
                            this.edgePeeking = false;
                            this.schedulePeek();
                        }, 2600);
                    }, randomDelay(9000, 15000));
                },
                async hopFromWall(side, bounds) {
                    const epoch = walkEpoch;
                    const { x, y } = bounds;
                    const horizontal = isHorizontalEdge(side);
                    const wall = horizontal ? wallX(side, bounds) : wallY(side, bounds);
                    const origin = horizontal ? x : y;
                    const target = wall + (side === "left" || side === "top" ? 28 : -28);
                    const start = performance.now();
                    const duration = reducedMotion.matches ? 0 : 180;
                    let last = origin;
                    let progress = 0;
                    do {
                        const time = duration === 0 ? start : await new Promise((resolve) => {
                            resolveWakeFrame = resolve;
                            wakeFrame = requestFrame(resolve);
                        });
                        resolveWakeFrame = null;
                        if (stopped || animationsPaused || epoch !== walkEpoch) return;
                        progress = duration === 0 ? 1 : Math.max(0, Math.min(1, (time - start) / duration));
                        const next = Math.round(origin + (target - origin) * (1 - (1 - progress) ** 3));
                        if (next !== last) {
                            last = next;
                            const result = await this.moveCompanion(horizontal ? next : x, horizontal ? y : next,
                                true, this.bubbleSide, this.bubbleVSide);
                            if (!result?.ok) throw new Error("无法离开屏幕边缘");
                        }
                    } while (progress < 1);
                },
                async leaveEdgeCling({ openBubble = false, hop = true } = {}) {
                    if (roamEpoch !== null) this.cancelDesktopRoam();
                    ++walkEpoch;
                    cancelFrame(walkFrame);
                    clearTimeout(peekTimer);
                    clearTimeout(peekEndTimer);
                    const side = this.edgeSide;
                    const wasClinging = this.edgeState === "clinging";
                    this.edgeState = "none";
                    this.edgeSide = this.walkFacing = null;
                    this.edgePeeking = peekHeld = false;
                    if (side && hop) {
                        const epoch = walkEpoch;
                        this.waking = wasClinging;
                        const pending = edgeMotion;
                        edgeMotion = (async () => {
                            try {
                                await pending.catch(() => {});
                                if (stopped || animationsPaused || epoch !== walkEpoch) return;
                                const bounds = await this.getCompanionBounds();
                                if (!bounds?.ok || stopped || animationsPaused || epoch !== walkEpoch) return;
                                const atWall = isHorizontalEdge(side) ? Math.abs(bounds.x - wallX(side, bounds)) <= 2
                                    : Math.abs(bounds.y - wallY(side, bounds)) <= 2;
                                if (wasClinging || atWall) {
                                    this.waking = true;
                                    await this.hopFromWall(side, bounds);
                                }
                            } catch (error) {
                                if (!stopped) this.reportError("无法移动桌宠", error);
                            } finally {
                                if (!stopped) {
                                    this.waking = false;
                                    this.touchActivity();
                                }
                            }
                        })();
                    }
                    if (openBubble && !stopped && this.view === "collapsed") this.setView("chat");
                    await edgeMotion.catch(() => {});
                },

                pointerDown(event, options = {}) {
                    if (event.button !== 0 || !event.isPrimary || pointer) return;
                    this.cancelDesktopRoam();
                    try { event.currentTarget?.setPointerCapture?.(event.pointerId); } catch {}
                    const drag = pointer = {
                        id: event.pointerId, x: event.screenX, y: event.screenY, dx: 0, dy: 0,
                        target: event.currentTarget, noClick: Boolean(options?.noClick),
                        lastX: event.screenX, lastY: event.screenY, lastTime: event.timeStamp,
                        ready: null, motion: null, framePending: false, version: 0,
                        maxDistance: 0, peakSpeed: 0, cleanup: null,
                    };
                    shakeDetector?.reset();
                    holdTimer = setTimeout(() => {
                        if (pointer === drag && !drag.ready && drag.maxDistance < 5 && this.canPlayIdle) {
                            this.holding = drag.held = true;
                            drag.noClick = true;
                        }
                    }, 650);
                    if (typeof window?.addEventListener === "function") {
                        const onWinMove = (e) => { if (pointer === drag && e.currentTarget !== drag.target) this.pointerMove(e); };
                        const onWinUp = (e) => { if (pointer === drag) this.pointerUp(e); };
                        const onWinCancel = (e) => { if (pointer === drag) this.pointerCancel(e); };
                        window.addEventListener("pointermove", onWinMove, true);
                        window.addEventListener("pointerup", onWinUp, true);
                        window.addEventListener("pointercancel", onWinCancel, true);
                        drag.cleanup = () => {
                            window.removeEventListener("pointermove", onWinMove, true);
                            window.removeEventListener("pointerup", onWinUp, true);
                            window.removeEventListener("pointercancel", onWinCancel, true);
                        };
                    }
                    const windows = this.desktopMode && this.platform === "windows";
                    if (this.edgeState === "walking") this.leaveEdgeCling({ hop: !windows });
                    if (windows) {
                        drag.winPending = true;
                        drag.winPromise = dragRelease.then(() => resizeQueue)
                            .then(() => nativeCall("begin_drag", this.bubbleSide, this.bubbleVSide, true))
                            .catch(() => null).then((origin) => {
                                drag.winPending = false;
                                if (origin?.native_drag) drag.nativeDrag = true;
                                if (pointer === drag && !drag.nativeDrag) {
                                    if (drag.cancelled) this.finishPointer({ pointerId: drag.id }, false);
                                    else this.updatePointerDrag(drag);
                                }
                                return origin;
                            });
                    }
                    this.clearPat();
                    this.touchActivity();
                },
                pointerMove(event) {
                    const drag = pointer;
                    if (!drag || drag.id !== event.pointerId || event === drag.lastEvent) return;
                    drag.lastEvent = event;
                    drag.dx = event.screenX - drag.x;
                    drag.dy = event.screenY - drag.y;
                    const dt = Math.max(8, event.timeStamp - drag.lastTime) / 1000;
                    const vx = (event.screenX - drag.lastX) / dt;
                    const vy = (event.screenY - drag.lastY) / dt;
                    drag.maxDistance = Math.max(drag.maxDistance, Math.hypot(drag.dx, drag.dy));
                    drag.peakSpeed = Math.max(drag.peakSpeed, Math.hypot(vx, vy));
                    drag.shake ||= shakeDetector?.push(vx, event.timeStamp);
                    this.dragPanic = drag.peakSpeed >= 1400;
                    drag.lastX = event.screenX;
                    drag.lastY = event.screenY;
                    drag.lastTime = event.timeStamp;
                    if (drag.nativeDrag || drag.winPending) {
                        if (this.dragging || Math.hypot(drag.dx, drag.dy) >= 5) animator?.setDragVelocity(vx, vy);
                        return;
                    }
                    this.updatePointerDrag(drag, vx, vy);
                },
                updatePointerDrag(drag, vx = 0, vy = 0) {
                    if (!drag.ready) {
                        if (Math.hypot(drag.dx, drag.dy) < 5) return;
                        this.cancelBehavior();
                        clearTimeout(holdTimer);
                        this.holding = false;
                        lastClickAt = -Infinity;
                        this.dragging = true;
                        this.pauseIdleForDrag();
                        const wake = this.leaveEdgeCling();
                        drag.ready = dragRelease.then(() => wake).then(() => resizeQueue).then(() => {
                            if (drag.winPromise) return drag.winPromise;
                            return this.desktopMode
                                ? nativeCall("begin_drag", this.bubbleSide, this.bubbleVSide) : this.previewBounds();
                        }).catch(() => {});
                    }
                    animator?.setDragVelocity(vx, vy);
                    drag.version++;
                    this.queueDrag(drag);
                },
                async moveDrag(drag, origin) {
                    if (stopped || !origin?.ok) return;
                    if (this.desktopMode) await nativeCall("drag_to_offset", drag.dx, drag.dy);
                    else this.setPreviewPosition(origin.x + drag.dx, origin.y + drag.dy, false, true);
                },
                queueDrag(drag) {
                    if (drag.framePending || drag.motion) return;
                    drag.framePending = true;
                    dragFrame = requestFrame(async () => {
                        drag.framePending = false;
                        const version = drag.version;
                        drag.motion = drag.ready.then((origin) => {
                            if (pointer === drag) return this.moveDrag(drag, origin);
                        }).catch(() => {});
                        await drag.motion;
                        drag.motion = null;
                        if (pointer === drag && version !== drag.version) this.queueDrag(drag);
                    });
                },
                finishPointer(event, clicked) {
                    const drag = pointer;
                    if (!drag || drag.id !== event.pointerId) return;
                    if (drag.nativeDrag || drag.winPending) {
                        const releaseDistance = Math.hypot(event.screenX - drag.x, event.screenY - drag.y);
                        if (this.dragging || drag.maxDistance >= 5 || releaseDistance >= 5) {
                            if (drag.winPending) {
                                drag.winPromise.then(() => {
                                    if (!drag.nativeDrag) this.finishPointer({ pointerId: drag.id }, clicked);
                                });
                            }
                            return;
                        }
                    }
                    this.clearPointer(drag);
                    if (!drag.ready) {
                        if (drag.winPromise) {
                            dragRelease = drag.winPromise.then(() => nativeCall("end_drag")).catch(() => {});
                        }
                        this.finishPointerClick(clicked, drag);
                        return;
                    }
                    const snapEpoch = walkEpoch;
                    dragRelease = drag.ready.then(async (origin) => {
                        await drag.motion;
                        try {
                            await this.moveDrag(drag, origin);
                        } finally {
                            if (this.desktopMode) await nativeCall("end_drag");
                        }
                    }).catch(() => {}).then(() => this.finishDragDrop(drag, clicked, snapEpoch))
                        .catch((error) => { if (!stopped) this.edgeMoveFailed(error); });
                },
                clearPointer(drag) {
                    pointer = null;
                    clearTimeout(holdTimer);
                    this.holding = false;
                    cancelFrame(dragFrame);
                    try { drag.cleanup?.(); } catch {}
                    drag.cleanup = null;
                    try {
                        if (drag.target?.hasPointerCapture?.(drag.id)) drag.target.releasePointerCapture(drag.id);
                    } catch {}
                },
                finishPointerClick(clicked, drag = null) {
                    if (clicked && drag?.held) {
                        this.showChatter("s_hold", 2600);
                    } else if (clicked && !drag?.noClick) {
                        const now = Date.now();
                        if (now - lastClickAt < 280) this.openSettingsWindow();
                        else {
                            lastClickAt = now;
                            this.toggleBubble();
                        }
                    }
                    this.touchActivity();
                },
                async finishDragDrop(drag, clicked, snapEpoch, position = null) {
                    if (stopped || pointer?.ready || pointer?.nativeDrag) return;
                    this.dragging = false;
                    this.dragPanic = false;
                    this.touchActivity();
                    if (pointer || snapEpoch !== walkEpoch) return;
                    if (this.mode === "pet" && this.view === "collapsed") {
                        let bounds = await this.getCompanionBounds();
                        if (stopped || pointer || snapEpoch !== walkEpoch) return;
                        if (bounds?.ok && this.mode === "pet" && this.view === "collapsed") {
                            if (position) bounds = { ...bounds, x: position.x, y: position.y };
                            const scale = this.petScale;
                            const pet = petScreenRect(bounds, this.bubbleSide, this.bubbleVSide, scale);
                            if (!(this.platform === "windows" && onSecondaryScreen(bounds, pet))) {
                                const distances = edgeDistances(bounds, this.bubbleSide, this.bubbleVSide, scale);
                                const edge = nearestEdge(bounds, this.bubbleSide, this.bubbleVSide, scale);
                                if (this.edgeClingEnabled && this.canPlayIdle && distances[edge] <= 20) {
                                    const horizontal = isHorizontalEdge(edge);
                                    if (horizontal) this.bubbleVSide = desiredVSide(pet.y, bounds, scale);
                                    else this.bubbleSide = nearestSide({ ...bounds, ...pet });
                                    const offset = petOffset(this.bubbleSide, this.bubbleVSide, bounds, scale);
                                    return this.enterEdgeCling(edge, horizontal ? pet.y - offset.y : pet.x - offset.x);
                                }
                                await this.normalizePetAnchor(bounds);
                            }
                        }
                    }
                    if (drag.shake) this.playBehavior("dizzy_recover");
                    else if (drag.dy >= 220) this.playBehavior("splat_recover");
                    else if (clicked && (drag.maxDistance >= 90 || drag.peakSpeed >= 650)) this.showChatter("drag_drop");
                },
                onNativeDragStart() {
                    if (!pointer || !(pointer.winPending || pointer.nativeDrag)) return;
                    this.cancelBehavior();
                    clearTimeout(holdTimer);
                    this.holding = false;
                    pointer.nativeDrag = true;
                    this.dragging = true;
                    this.pauseIdleForDrag();
                    lastClickAt = -Infinity;
                    this.leaveEdgeCling({ hop: false });
                },
                onNativeDragEnd(detail) {
                    const drag = pointer;
                    if (!drag || !(drag.winPending || drag.nativeDrag)) return;
                    this.clearPointer(drag);
                    this.dragging = false;
                    this.dragPanic = false;
                    if (detail?.dragged) {
                        dragRelease = this.finishDragDrop({ ...drag, ...detail, shake: drag.shake }, true, walkEpoch, detail)
                            .catch((error) => { if (!stopped) this.edgeMoveFailed(error); });
                    } else {
                        this.finishPointerClick(true, drag);
                    }
                },
                pointerUp(event) { this.finishPointer(event, true); },
                pointerCancel(event) {
                    if (event?.type === "lostpointercapture" && this.platform === "windows" && pointer?.id === event.pointerId) {
                        return;
                    }
                    if (pointer?.id === event.pointerId && (pointer.nativeDrag || pointer.winPending)) {
                        pointer.cancelled = true;
                        return;
                    }
                    this.finishPointer(event, false);
                },

                connectEvents() {
                    if (stopped) return;
                    const url = new URL("/ws/events", location.href);
                    url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
                    if (lastSequence) url.searchParams.set("last_seq", lastSequence);
                    socket = new WebSocket(url);
                    socket.addEventListener("open", () => { if (!stopped) this.online = true; });
                    socket.addEventListener("message", (message) => {
                        let frame;
                        try { frame = JSON.parse(message.data); } catch { return; }
                        if (frame.event === "heartbeat" || frame.seq <= lastSequence) return;
                        lastSequence = frame.seq;
                        this.handleEvent(frame);
                    });
                    socket.addEventListener("close", () => {
                        this.online = false;
                        if (!stopped) reconnectTimer = setTimeout(() => this.connectEvents(), 1350);
                    });
                    socket.addEventListener("error", () => socket.close());
                },
                async greetAfterWake(welcomeBack = false) {
                    if (stopped) return;
                    welcomeBackPending ||= welcomeBack;
                    if (wakeGreetingRequest) return;
                    wakeGreetingRequest = request("/api/goodnight/consume", "POST", {}).catch(() => null);
                    const result = await wakeGreetingRequest;
                    const returning = welcomeBackPending;
                    wakeGreetingRequest = null;
                    welcomeBackPending = false;
                    if (stopped || (returning && !this.wakeGreetingEnabled)) return;
                    if ((returning || result?.consumed) && this.edgeState !== "none") this.leaveEdgeCling({ hop: false });
                    if (result?.consumed && result.bookmark) {
                        const note = result.bookmark.note;
                        const line = note ? `早安～昨晚记着「${note}」，我醒来陪你啦 ☀️` : "早安！昨晚睡得好香，今天也一起加油 ☀️";
                        this.playBehavior("wake_up");
                        this.showChatter("s_wake", 6000, null, line);
                    } else {
                        this.playBehavior("hello");
                        if (returning) {
                            this.showChatter("greeting", 5000, null, "欢迎回来！刚离开一会儿我就探头等你啦 ✨");
                        }
                    }
                },
                handleEvent({ event, payload }) {
                    if (stopped) return;
                    if (event === "config.updated") {
                        this.applyConfig(payload);
                    } else if (event === "system.wake") {
                        if (!this.wakeGreetingEnabled) return;
                        clearTimeout(helloTimer);
                        return this.greetAfterWake(true);
                    } else if (event === "update.status" && payload) {
                        const becameAvailable = this.updateState.state !== "available" && payload.state === "available";
                        this.updateState = payload;
                        if (becameAvailable && payload.latest_version && !giftedVersions.has(payload.latest_version)) {
                            if (this.playBehavior("gift_open")) giftedVersions.add(payload.latest_version);
                        }
                    } else if (event === "pet.action" && payload?.action) {
                        this.handleRemoteAction(payload.action, payload.speech || null);
                    } else if (event === "characters.updated") {
                        this.applyCustomCharacters(payload?.custom_packs || []);
                    } else if (event === "companion.state" && payload) {
                        this.companionState = payload;
                    } else if (event === "pomodoro.updated" && payload) {
                        this.pomodoro = payload;
                    } else if (event === "pomodoro.completed" && payload) {
                        this.pomodoro = payload;
                        this.pomoStartPhase = payload.next_phase || "short_break";
                        const finishedFocus = payload.finished_phase === "focus";
                        sound?.play?.("pomodoro_done");
                        const line = finishedFocus
                            ? `🍅 第 ${payload.completed_sessions} 轮专注完成！快休息一下喝口水吧 ✨`
                            : "☕ 休息结束，随时可以开启下一轮专注！";
                        if (finishedFocus) {
                            this.breakPickPending = true;
                            this.playBehavior("session_done");
                        } else this.playSignatureAction("pass", line, false);
                        if (this.view === "collapsed") this.showChatter(finishedFocus ? "s_session_done" : "full", 6000, null, line);
                    } else if (event === "reminder.updated" && payload) {
                        this.reminders = payload;
                    } else if (event === "reminder.triggered" && payload) {
                        this.reminders = { ...this.reminders, active_reminder: payload };
                        sound?.play?.("reminder");
                        if (this.edgeState !== "none") this.leaveEdgeCling({ openBubble: false, hop: true });
                        this.playSignatureAction(payload.pose || "hum", payload.message, false);
                        if (this.view === "collapsed") this.showChatter("interact", 7000, null, payload.message);
                    }
                },
                handleRemoteAction(action, speech = null) {
                    if (action === "edge_walk") {
                        if (this.mode === "pet" && this.edgeState === "none") this.startEdgeWalk();
                        return;
                    }
                    if (action === "edge_leave") {
                        if (this.edgeState !== "none") this.leaveEdgeCling({ openBubble: false, hop: true });
                        return;
                    }
                    if (action === "interact") {
                        this.triggerSignatureInteract();
                        return;
                    }
                    const category = art.getAction(action)?.category;
                    if (category === "mood") {
                        this.selectPinnedMood(action, speech);
                    } else if (category) {
                        this.playSignatureAction(action, speech);
                    } else if (Object.hasOwn(art.PET_MOTIONS, action)) {
                        this.selectPinnedMood(action, speech);
                    }
                },
            };
        });
    });
})();
