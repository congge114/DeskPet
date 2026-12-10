(() => {
    "use strict";

    const art = window.DeskPetArt;

    async function request(path, method = "GET", body) {
        const options = { method, cache: "no-store" };
        if (body instanceof FormData) {
            options.body = body;
        } else if (body !== undefined) {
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

    document.addEventListener("alpine:init", () => {
        Alpine.data("deskPetSettings", () => {
            let socket, reconnectTimer, statusTimer, quitTimer, updateCheckTimer, animator;
            let lastSequence = 0;
            let stopped = false;
            const systemTheme = matchMedia("(prefers-color-scheme: dark)");
            const reducedMotionQuery = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
            let onReducedMotionChange = null;

            return {
                appVersion: "1.3.1",
                activeTab: "characters",
                desktopMode: false,
                isWindows: /win/i.test(globalThis.navigator?.platform || globalThis.navigator?.userAgent || ""),
                reducedMotion: Boolean(reducedMotionQuery?.matches),
                confirmQuit: false,
                statusMessage: "",
                errorMessage: "",
                canvasReady: false,
                characterVersion: 0,
                customPacks: [],
                previewPose: "idle",
                previewSeed: 0,
                testingAi: false,
                aiTestResult: "",
                packBusy: false,
                templateBusy: false,
                showTemplateGuide: false,
                templateManifestText: "",
                updateState: {
                    current_version: "1.3.1",
                    state: "idle",
                    update_available: false,
                    can_self_update: false,
                    ignored: false,
                },
                updateChecking: false,
                updateError: "",
                config: {
                    auto_check_updates: true,
                    ignored_update_version: null,
                    theme: "light",
                    companion_mode: "pet",
                    pet_character: "codex",
                    pet_size: "md",
                    companion_on_top: true,
                    companion_hide_taskbar: true,
                    companion_surface: "glass",
                    launch_at_login: false,
                    launch_at_login_supported: true,
                    launch_at_login_reason: null,
                    pet_edge_cling_enabled: true,
                    pet_edge_cling_delay_sec: 35,
                    pet_chatter_enabled: true,
                    pet_liveliness: "normal",
                    pet_auto_sleep: true,
                    pet_time_aware: true,
                    pomodoro_focus_min: 25,
                    pomodoro_short_break_min: 5,
                    pomodoro_long_break_min: 15,
                    pomodoro_long_break_interval: 4,
                    water_reminder_enabled: true,
                    water_reminder_interval_min: 45,
                    eye_reminder_enabled: false,
                    eye_reminder_interval_min: 20,
                    stretch_reminder_enabled: false,
                    stretch_reminder_interval_min: 60,
                    reminder_mute_during_focus: false,
                    ai_provider: "offline",
                    ai_base_url: "https://api.openai.com/v1",
                    ai_model: "",
                    ai_api_key_set: false,
                    ai_system_prompt: "",
                },
                aiDraft: {
                    ai_provider: "offline",
                    ai_base_url: "https://api.openai.com/v1",
                    ai_model: "",
                    ai_api_key: "",
                    ai_system_prompt: "",
                },
                packForm: {
                    pack_id: "",
                    name: "",
                    personality: "",
                    accent: "#5B8DEF",
                    greeting: "",
                    system_prompt: "",
                },
                pomodoro: {
                    phase: "idle", running: false, paused: false,
                    remaining_sec: 1500, total_sec: 1500, progress: 0, completed_sessions: 0,
                },
                reminders: { water_cups_today: 0, eye_breaks_today: 0, stretch_breaks_today: 0, active_reminder: null, schedules: {} },
                moodPresets: art.PET_MOOD_PRESETS,
                themeOptions: [
                    { id: "light", label: "浅色" },
                    { id: "dark", label: "深色" },
                    { id: "system", label: "跟随系统" },
                ],
                surfaceOptions: [
                    { id: "glass", label: "液态玻璃" },
                    { id: "solid", label: "实色" },
                    { id: "high_contrast", label: "高对比" },
                ],
                sizeOptions: [
                    { id: "sm", label: "小巧 85%" },
                    { id: "md", label: "标准 100%" },
                    { id: "lg", label: "放大 118%" },
                ],
                edgeDelayOptions: [
                    { sec: 15, label: "15 秒" },
                    { sec: 35, label: "35 秒" },
                    { sec: 60, label: "1 分钟" },
                    { sec: 120, label: "2 分钟" },
                    { sec: 300, label: "5 分钟" },
                ],
                aiProviderOptions: [
                    { id: "offline", label: "离线陪聊" },
                    { id: "openai_compat", label: "OpenAI 兼容" },
                    { id: "anthropic", label: "Anthropic" },
                    { id: "gemini", label: "Gemini" },
                    { id: "ollama", label: "Ollama" },
                ],
                aiPresets: [
                    { label: "OpenAI", url: "https://api.openai.com/v1", model: "gpt-4o-mini" },
                    { label: "DeepSeek", url: "https://api.deepseek.com/v1", model: "deepseek-chat" },
                    { label: "OpenRouter", url: "https://openrouter.ai/api/v1", model: "openai/gpt-4o-mini" },
                    { label: "硅基流动", url: "https://api.siliconflow.cn/v1", model: "Qwen/Qwen2.5-72B-Instruct" },
                    { label: "Kimi", url: "https://api.moonshot.cn/v1", model: "moonshot-v1-8k" },
                ],

                init() {
                    const savedTab = localStorage.getItem("deskpet.settingsTab");
                    if (["characters", "appearance", "wellness", "ai_packs"].includes(savedTab)) {
                        this.activeTab = savedTab;
                    }
                    systemTheme.addEventListener("change", this._themeListener = () => this.applyTheme());
                    if (reducedMotionQuery) {
                        onReducedMotionChange = (event) => {
                            this.reducedMotion = Boolean(event.matches);
                            animator?.setReducedMotion?.(this.reducedMotion);
                        };
                        if (reducedMotionQuery.addEventListener) reducedMotionQuery.addEventListener("change", onReducedMotionChange);
                        else if (reducedMotionQuery.addListener) reducedMotionQuery.addListener(onReducedMotionChange);
                    }
                    window.addEventListener("pywebviewready", this._desktopListener = () => this.refreshDesktop());
                    window.addEventListener("focus", this._focusListener = () => this.refreshNativeTransparency());
                    window.addEventListener("pagehide", this._pageListener = (event) => {
                        if (!event.persisted) this.destroy();
                    });
                    this.$watch("config.pet_character", () => {
                        if (art.getAction(this.previewPose)?.category === "signature"
                            && !this.currentCharacter.signatureActions.includes(this.previewPose)) {
                            this.previewPose = "idle";
                        }
                        this.syncPreview();
                    });
                    this.$watch("previewPose", () => this.syncPreview());
                    this.$nextTick(() => {
                        const Animator = window.DeskPetAnimator?.PetCanvasAnimator;
                        if (Animator && this.$refs.previewCanvas) {
                            animator = new Animator(this.$refs.previewCanvas, {
                                active: true,
                                characterId: this.currentCharacter.id,
                                mood: this.previewPose,
                            });
                            this.canvasReady = Boolean(animator.ctx);
                            this.syncPreview();
                        }
                    });
                    this.applyTheme();
                    this.refreshDesktop();
                    this.loadInitial();
                },

                destroy() {
                    if (stopped) return;
                    stopped = true;
                    clearTimeout(reconnectTimer);
                    clearTimeout(statusTimer);
                    clearTimeout(quitTimer);
                    clearTimeout(updateCheckTimer);
                    animator?.destroy();
                    socket?.close();
                    systemTheme.removeEventListener("change", this._themeListener);
                    if (reducedMotionQuery && onReducedMotionChange) {
                        if (reducedMotionQuery.removeEventListener) reducedMotionQuery.removeEventListener("change", onReducedMotionChange);
                        else if (reducedMotionQuery.removeListener) reducedMotionQuery.removeListener(onReducedMotionChange);
                    }
                    window.removeEventListener("pywebviewready", this._desktopListener);
                    window.removeEventListener("focus", this._focusListener);
                    window.removeEventListener("pagehide", this._pageListener);
                },

                get characterList() { void this.characterVersion; return Object.values(art.PET_CHARACTERS); },
                get currentCharacter() { void this.characterVersion; return art.PET_CHARACTERS[art.petId(this.config.pet_character)]; },
                get signatureActions() {
                    return this.currentCharacter.signatureActions
                        .map((id) => art.getAction(id))
                        .filter(Boolean);
                },
                get sharedActions() {
                    return art.listActions({ scope: "shared", category: "shared" });
                },
                get stateActions() {
                    return art.listActions({ category: "state" });
                },
                get catalogStatsText() {
                    const signature = art.listActions({ category: "signature" }).length;
                    const shared = this.sharedActions.length;
                    const moods = this.moodPresets.length;
                    const states = window.DeskPetBehavior?.STATE_IDS?.length ?? 0;
                    const motions = window.DeskPetMotions?.listMotions?.().length ?? 0;
                    return `图鉴 · ${signature + shared} 个动作 · ${moods} 种心情 · ${states} 种情境 · ${motions} 条运动曲线`;
                },
                get previewLabel() {
                    const action = art.getAction(this.previewPose);
                    if (action) return action.label;
                    return this.moodPresets.find((item) => item.id === this.previewPose)?.label ?? "待机";
                },
                get previewSpeech() {
                    const action = art.getAction(this.previewPose);
                    let kind = this.previewPose === "idle" ? "greeting" : this.previewPose;
                    if (action?.category === "signature" && !art.hasLinePool(this.currentCharacter.id, kind)) {
                        kind = "interact";
                    } else if (action?.category === "state" || action?.category === "mood") {
                        kind = art.hasLinePool(this.currentCharacter.id, this.previewPose) ? this.previewPose : "greeting";
                    }
                    return art.buildSpeechLine(this.currentCharacter.id, kind, this.previewSeed);
                },
                get previewFallbackHtml() {
                    void this.characterVersion;
                    return art.renderPetSvg(this.currentCharacter.id, this.previewPose, { idPrefix: "settings-preview" });
                },

                setTab(tab) {
                    this.activeTab = tab;
                    localStorage.setItem("deskpet.settingsTab", tab);
                    if (tab === "characters") this.$nextTick(() => this.syncPreview());
                },
                spriteUrl(id, pose) { void this.characterVersion; return art.getPetSpriteUrl(id, pose); },
                formatClock(sec) {
                    const safe = Math.max(0, Math.floor(Number(sec) || 0));
                    return `${String(Math.floor(safe / 60)).padStart(2, "0")}:${String(safe % 60).padStart(2, "0")}`;
                },

                applyTheme() {
                    const theme = this.config.theme ?? "light";
                    document.documentElement.dataset.theme = theme === "system" ? (systemTheme.matches ? "dark" : "light") : theme;
                },
                applyCustomPacks(packs) {
                    this.customPacks = Array.isArray(packs) ? packs : [];
                    art.registerCustomCharacters(this.customPacks);
                    this.characterVersion++;
                    this.syncPreview();
                },
                syncAiDraftFromConfig() {
                    this.aiDraft = {
                        ai_provider: this.config.ai_provider || "offline",
                        ai_base_url: this.config.ai_base_url || "https://api.openai.com/v1",
                        ai_model: this.config.ai_model || "",
                        ai_api_key: "",
                        ai_system_prompt: this.config.ai_system_prompt || "",
                    };
                },
                syncPreview() {
                    if (!animator) return;
                    animator.setState({
                        characterId: this.currentCharacter.id,
                        pose: this.previewPose,
                        motion: art.getPoseMotion(this.previewPose),
                        edgeSide: null,
                        speaking: false,
                        restart: true,
                    });
                },
                selectPreviewPose(pose) {
                    this.previewPose = pose;
                    this.previewSeed++;
                    this.syncPreview();
                },
                flashStatus(text, duration = 2400) {
                    this.statusMessage = text;
                    clearTimeout(statusTimer);
                    statusTimer = setTimeout(() => { this.statusMessage = ""; }, duration);
                },

                async loadInitial() {
                    try {
                        const [health, packsData, cfg, pomo, rem, update, tpl] = await Promise.all([
                            request("/api/health"),
                            request("/api/characters"),
                            request("/api/config"),
                            request("/api/pomodoro/status"),
                            request("/api/reminders/status"),
                            request("/api/update/status"),
                            request("/api/characters/template").catch(() => null),
                        ]);
                        if (stopped) return;
                        if (tpl) this.templateManifestText = JSON.stringify(tpl, null, 2);
                        if (health?.version) this.appVersion = health.version;
                        this.applyCustomPacks(packsData?.custom_packs || []);
                        this.config = { ...this.config, ...cfg };
                        this.syncAiDraftFromConfig();
                        if (pomo) this.pomodoro = pomo;
                        if (rem) this.reminders = rem;
                        this.applyTheme();
                        this.syncPreview();
                        this.applyUpdateState(update);
                        this.connectEvents();
                        updateCheckTimer = setTimeout(() => {
                            if (this.config.auto_check_updates !== false && this.updateState.state === "idle") {
                                this.checkForUpdates(false, { silent: true });
                            }
                        }, 3500);
                    } catch (error) {
                        if (!stopped) this.errorMessage = `加载失败 · ${error.message}`;
                    }
                },

                get updateBusy() {
                    return ["downloading", "verifying", "extracting", "installing"].includes(this.updateState.state);
                },
                get updateAvailableBanner() {
                    return this.updateState.update_available && !this.updateState.ignored;
                },
                get showUpdateBanner() {
                    return this.updateBusy || this.updateAvailableBanner;
                },
                get updateBadge() {
                    if (this.updateBusy || this.updateChecking || this.updateState.state === "checking") {
                        return { text: this.updateStageText, tone: "info" };
                    }
                    if (this.updateState.state === "error") return { text: "更新失败", tone: "bad" };
                    if (this.updateState.ignored) return { text: "已忽略", tone: "dim" };
                    if (this.updateAvailableBanner) return { text: "有新版本", tone: "info" };
                    if (this.updateState.state === "up_to_date") return { text: "已是最新版", tone: "good" };
                    return { text: "尚未检查", tone: "dim" };
                },
                get updateStageText() {
                    return {
                        downloading: "正在下载更新",
                        verifying: "正在校验更新",
                        extracting: "正在解压更新",
                        installing: "正在安装并重启",
                    }[this.updateState.state] || "正在检查更新";
                },
                get updateProgressValue() {
                    return this.updateState.progress_percent ?? null;
                },
                get updateProgressText() {
                    return this.updateProgressValue === null ? this.updateStageText : `${Math.round(this.updateProgressValue)}%`;
                },
                applyUpdateState(status) {
                    if (status && !stopped) this.updateState = status;
                },
                async checkForUpdates(force = true, opts = {}) {
                    if (this.updateChecking || this.updateBusy || this.updateState.state === "checking") return;
                    this.updateChecking = true;
                    this.updateError = "";
                    try {
                        this.applyUpdateState(await request("/api/update/check", "POST", { force }));
                    } catch (error) {
                        if (!opts.silent) this.updateError = error.message;
                    } finally {
                        this.updateChecking = false;
                    }
                },
                async installUpdate() {
                    if (this.updateBusy || this.updateChecking || !this.updateState.can_self_update) return;
                    this.updateChecking = true;
                    this.updateError = "";
                    try {
                        this.applyUpdateState(await request("/api/update/install", "POST"));
                    } catch (error) {
                        this.updateError = error.message;
                        this.openUpdateSection();
                    } finally {
                        this.updateChecking = false;
                    }
                },
                ignoreCurrentUpdate() {
                    if (this.updateState.latest_version) return this.setIgnoredUpdate(this.updateState.latest_version);
                },
                clearIgnoredUpdate() {
                    return this.setIgnoredUpdate(null);
                },
                async setIgnoredUpdate(version) {
                    this.updateError = "";
                    try {
                        this.applyUpdateState(await request("/api/update/ignore", "POST", { version }));
                        this.config.ignored_update_version = version;
                    } catch (error) {
                        this.updateError = error.message;
                        this.openUpdateSection();
                    }
                },
                async openReleasePage(event) {
                    if (!this.desktopMode) return;
                    event.preventDefault();
                    this.updateError = "";
                    try {
                        await request("/api/update/open-release", "POST");
                    } catch (error) {
                        this.updateError = error.message;
                    }
                },
                openUpdateSection() {
                    this.setTab("appearance");
                    this.$nextTick(() => document.getElementById("update-card")?.scrollIntoView({ block: "nearest" }));
                },

                async saveConfig(patch) {
                    this.errorMessage = "";
                    const previousMode = this.config.companion_mode;
                    try {
                        const updated = await request("/api/config", "PUT", patch);
                        if (stopped) return;
                        this.config = { ...this.config, ...updated };
                        this.applyTheme();
                        this.syncPreview();
                        if (this.isWindows && this.config.companion_mode === "pet" && previousMode !== "pet" && this.reducedMotion) {
                            this.flashStatus("已切到桌宠：检测到 Windows 系统「动画效果」已关闭，可在 设置 → 辅助功能 → 视觉效果 开启", 6000);
                        } else {
                            this.flashStatus("已实时同步");
                        }
                    } catch (error) {
                        this.errorMessage = `保存设置失败 · ${error.message}`;
                    }
                },
                saveNumber(key, rawValue, min, max) {
                    const num = Math.max(min, Math.min(max, Math.round(Number(rawValue) || min)));
                    return this.saveConfig({ [key]: num });
                },
                async sendAction(action, speech = null) {
                    this.errorMessage = "";
                    try {
                        await request("/api/pet/action", "POST", speech ? { action, speech } : { action });
                        this.flashStatus("已发送到桌宠");
                    } catch (error) {
                        this.errorMessage = `发送动作失败 · ${error.message}`;
                    }
                },
                sendPreviewToPet() { return this.sendAction(this.previewPose, this.previewSpeech); },

                async pomoAction(action, body = undefined) {
                    this.errorMessage = "";
                    try {
                        this.pomodoro = await request(`/api/pomodoro/${action}`, "POST", body);
                    } catch (error) {
                        this.errorMessage = `番茄钟操作失败 · ${error.message}`;
                    }
                },
                async ackReminder(kind = "water") {
                    this.errorMessage = "";
                    try {
                        this.reminders = await request("/api/reminders/ack", "POST", { kind });
                        this.flashStatus("健康打卡 +1");
                    } catch (error) {
                        this.errorMessage = `打卡失败 · ${error.message}`;
                    }
                },
                async testReminder(kind) {
                    this.errorMessage = "";
                    try {
                        await request("/api/reminders/test", "POST", { kind });
                        this.flashStatus("已推送提醒到桌宠");
                    } catch (error) {
                        this.errorMessage = `触发提醒失败 · ${error.message}`;
                    }
                },

                selectAiProvider(provider) {
                    this.aiDraft.ai_provider = provider;
                    const defaults = {
                        openai_compat: "https://api.openai.com/v1",
                        anthropic: "https://api.anthropic.com/v1",
                        gemini: "https://generativelanguage.googleapis.com/v1beta",
                        ollama: "http://127.0.0.1:11434/v1",
                    };
                    if (defaults[provider]) this.aiDraft.ai_base_url = defaults[provider];
                },
                applyAiPreset(preset) {
                    this.aiDraft.ai_base_url = preset.url;
                    this.aiDraft.ai_model = preset.model;
                },
                async saveAiSettings() {
                    const patch = {
                        ai_provider: this.aiDraft.ai_provider,
                        ai_base_url: this.aiDraft.ai_base_url,
                        ai_model: this.aiDraft.ai_model.trim(),
                        ai_system_prompt: this.aiDraft.ai_system_prompt.trim() || null,
                    };
                    if (this.aiDraft.ai_api_key.trim()) {
                        patch.ai_api_key = this.aiDraft.ai_api_key.trim();
                    }
                    await this.saveConfig(patch);
                    this.aiDraft.ai_api_key = "";
                },
                async clearAiKey() {
                    await this.saveConfig({ ai_api_key: "" });
                    this.aiDraft.ai_api_key = "";
                },
                async testAiConnection() {
                    this.testingAi = true;
                    this.aiTestResult = "";
                    this.errorMessage = "";
                    try {
                        await this.saveAiSettings();
                        const res = await request("/api/chat/test", "POST");
                        this.aiTestResult = `✅ ${res.reply}`;
                    } catch (error) {
                        this.aiTestResult = "";
                        this.errorMessage = `AI 连接测试失败 · ${error.message}`;
                    } finally {
                        this.testingAi = false;
                    }
                },

                async createCustomCharacter() {
                    const idleInput = this.$refs.idleFile;
                    if (!idleInput?.files?.[0]) {
                        this.errorMessage = "请选择一张主立绘（idle PNG 或 WebP）";
                        return;
                    }
                    this.packBusy = true;
                    this.errorMessage = "";
                    try {
                        const fd = new FormData();
                        fd.append("pack_id", this.packForm.pack_id.trim());
                        fd.append("name", this.packForm.name.trim());
                        fd.append("personality", this.packForm.personality.trim());
                        fd.append("accent", this.packForm.accent);
                        fd.append("greeting", this.packForm.greeting.trim());
                        fd.append("system_prompt", this.packForm.system_prompt.trim());
                        fd.append("idle", idleInput.files[0]);
                        for (const [key, refName] of [["full", "fullFile"], ["pat", "patFile"], ["degraded", "degradedFile"]]) {
                            const file = this.$refs[refName]?.files?.[0];
                            if (file) fd.append(key, file);
                        }
                        const pack = await request("/api/characters/create", "POST", fd);
                        const list = await request("/api/characters");
                        this.applyCustomPacks(list.custom_packs || []);
                        await this.saveConfig({ pet_character: pack.id });
                        this.packForm = { pack_id: "", name: "", personality: "", accent: "#5B8DEF", greeting: "", system_prompt: "" };
                        for (const refName of ["idleFile", "fullFile", "patFile", "degradedFile"]) {
                            if (this.$refs[refName]) this.$refs[refName].value = "";
                        }
                        this.flashStatus(`角色「${pack.name}」已创建并切换`);
                    } catch (error) {
                        this.errorMessage = `创建角色失败 · ${error.message}`;
                    } finally {
                        this.packBusy = false;
                    }
                },
                async importZipPack(event) {
                    const file = event.target?.files?.[0];
                    if (!file) return;
                    this.packBusy = true;
                    this.errorMessage = "";
                    try {
                        const fd = new FormData();
                        fd.append("file", file);
                        const pack = await request("/api/characters/import", "POST", fd);
                        const list = await request("/api/characters");
                        this.applyCustomPacks(list.custom_packs || []);
                        await this.saveConfig({ pet_character: pack.id });
                        this.flashStatus(`已导入角色包「${pack.name}」`);
                    } catch (error) {
                        this.errorMessage = `导入角色包失败 · ${error.message}`;
                    } finally {
                        event.target.value = "";
                        this.packBusy = false;
                    }
                },
                async downloadPackTemplate(kind = "zip") {
                    this.errorMessage = "";
                    this.templateBusy = true;
                    try {
                        if (window.pywebview?.api?.save_character_template) {
                            const saved = await nativeCall("save_character_template", kind);
                            if (saved?.cancelled) return;
                            if (saved?.ok && saved.path) {
                                this.flashStatus(`已导出模板至 ${saved.path}`, 5200);
                                return;
                            }
                        }
                        const url = kind === "json" ? "/api/characters/template" : "/api/characters/template.zip";
                        const filename = kind === "json" ? "manifest.json" : "deskpet-character-template.zip";
                        const response = await fetch(url);
                        if (!response.ok) throw new Error(`请求失败（${response.status}）`);
                        const blob = await response.blob();
                        const objectUrl = URL.createObjectURL(blob);
                        const link = document.createElement("a");
                        link.href = objectUrl;
                        link.download = filename;
                        document.body.appendChild(link);
                        link.click();
                        link.remove();
                        setTimeout(() => URL.revokeObjectURL(objectUrl), 1500);
                        this.flashStatus(`已开始下载 ${filename}`);
                    } catch (error) {
                        this.errorMessage = `导出模板失败 · ${error.message}`;
                    } finally {
                        this.templateBusy = false;
                    }
                },
                async copyTemplateManifest() {
                    this.errorMessage = "";
                    try {
                        if (!this.templateManifestText) {
                            const tpl = await request("/api/characters/template");
                            this.templateManifestText = JSON.stringify(tpl, null, 2);
                        }
                        await navigator.clipboard.writeText(this.templateManifestText);
                        this.flashStatus("已复制 manifest.json 模板到剪贴板");
                    } catch (error) {
                        this.showTemplateGuide = true;
                        this.errorMessage = `复制失败，请在下方面板手动复制 · ${error.message}`;
                    }
                },
                async deleteCharacterPack(packId) {
                    this.errorMessage = "";
                    try {
                        const res = await request(`/api/characters/${encodeURIComponent(packId)}`, "DELETE");
                        this.applyCustomPacks(res.custom_packs || []);
                        this.flashStatus("已删除自定义角色");
                    } catch (error) {
                        this.errorMessage = `删除失败 · ${error.message}`;
                    }
                },

                async refreshNativeTransparency() {
                    try {
                        const reduced = await nativeCall("get_reduce_transparency");
                        if (!stopped && typeof reduced === "boolean") {
                            document.documentElement.toggleAttribute("data-reduce-transparency", reduced);
                        }
                    } catch {}
                },
                refreshDesktop() {
                    this.desktopMode = Boolean(window.pywebview?.api);
                    if (this.desktopMode) this.refreshNativeTransparency();
                },
                async hideToCompanion() {
                    this.errorMessage = "";
                    try {
                        if (window.pywebview?.api?.show_companion) await nativeCall("show_companion");
                        else await request("/api/desktop/companion", "POST");
                        if (this.isWindows && this.config.companion_mode === "pet" && this.reducedMotion) {
                            this.flashStatus("检测到 Windows 系统「动画效果」已关闭，桌宠暂为静态模式；可在 设置 → 辅助功能 → 视觉效果 开启", 6000);
                        }
                    } catch (error) {
                        this.errorMessage = `切换桌宠失败 · ${error.message}`;
                    }
                },
                async hideCompanionToTray() {
                    this.errorMessage = "";
                    try {
                        if (window.pywebview?.api?.hide_companion) await nativeCall("hide_companion");
                        else await request("/api/desktop/companion/hide", "POST");
                        this.flashStatus("已隐藏到系统托盘");
                    } catch (error) {
                        this.errorMessage = `隐藏桌宠失败 · ${error.message}`;
                    }
                },
                async quitApp() {
                    if (!this.confirmQuit) {
                        this.confirmQuit = true;
                        quitTimer = setTimeout(() => { this.confirmQuit = false; }, 4000);
                        return;
                    }
                    clearTimeout(quitTimer);
                    try {
                        await request("/api/desktop/quit", "POST");
                    } catch (error) {
                        this.confirmQuit = false;
                        this.errorMessage = `退出失败 · ${error.message}`;
                    }
                },

                connectEvents() {
                    if (stopped) return;
                    const url = new URL("/ws/events", location.href);
                    url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
                    if (lastSequence) url.searchParams.set("last_seq", lastSequence);
                    socket = new WebSocket(url);
                    socket.addEventListener("message", (message) => {
                        let frame;
                        try { frame = JSON.parse(message.data); } catch { return; }
                        if (frame.event === "heartbeat" || frame.seq <= lastSequence) return;
                        lastSequence = frame.seq;
                        if (frame.event === "config.updated" && frame.payload) {
                            this.config = { ...this.config, ...frame.payload };
                            this.applyTheme();
                            this.syncPreview();
                        } else if (frame.event === "update.status") {
                            this.applyUpdateState(frame.payload);
                        } else if (frame.event === "characters.updated") {
                            this.applyCustomPacks(frame.payload?.custom_packs || []);
                        } else if ((frame.event === "pomodoro.updated" || frame.event === "pomodoro.completed") && frame.payload) {
                            this.pomodoro = frame.payload;
                        } else if (frame.event === "reminder.updated" && frame.payload) {
                            this.reminders = frame.payload;
                        }
                    });
                    socket.addEventListener("close", () => {
                        if (!stopped) reconnectTimer = setTimeout(() => this.connectEvents(), 1500);
                    });
                    socket.addEventListener("error", () => socket.close());
                },
            };
        });
    });
})();
