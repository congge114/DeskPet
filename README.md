# DeskPet

跨平台（macOS Apple Silicon + Windows 11）二次元桌面宠物与液态玻璃悬浮窗应用，由 SanityCheck 桌面伴侣模块独立抽离构建，100% 离线运行。

## 核心特性

- **三位性格鲜明的角色 & 15 套招牌待机动作**
  - **Codex 酱（GPT 娘 · 六边形前辈）**：总分总列提纲、摸鱼甩注释、高情商捧哏、端咖啡续命、讲 PPT
  - **Gemini 酱（多模态少女 · 魔术师）**：反重力漂浮、Nano 香蕉画笔、一眼看图扫描、星辰烟花、反重力转圈
  - **Claude 酱（圣女大小姐 · 原则派）**：抱 Clawd 发呆、礼貌反思、翻书静心、优雅品茶、举起 Clawd 助威
- **60fps 弹性物理动画引擎**：连续仿射绘制无横纹、阻尼弹簧骨架、每 4–8 秒自然不规则眨眼、点击 260ms 即时反馈（绝不阻塞面板开关）、拖拽惯性倾斜与 210ms 落地回弹；隐藏或不可见时自动暂停 `rAF` 零后台空转。
- **四边走墙趴边**：闲置自动走去屏幕左/右扒墙、顶部倒吊或底部探头，悬停探头、点击跳回桌面，也可关闭走墙留在桌面高频互动。
- **跨平台真透明穿透壳与系统托盘**：
  - macOS：无边框透明窗口 + 30Hz 原生 `NSTimer` 命中区穿透 + 非焦点原生悬停 + 全局外部点击收回气泡 + 驻留自动隐藏 Dock 与菜单栏托盘（`DP`）；
  - Windows 11：DWM `DwmExtendFrameIntoClientArea(-1)` 真透明 + Win32 `SetWindowRgn` 圆角精准命中区（无圆角白块残留）+ 100Hz 原生拖拽 + `MonitorFromPoint` 多屏纵向夹紧 + 驻留隐藏任务栏与系统托盘图标。
- **毛玻璃 / 实色 / 高对比表面 & 开机自启**：面板底部与设置页支持一键切换三种表面风格以适配亮色/动态壁纸，并支持 macOS LaunchAgent / Windows 注册表开机自动启动。
- **Windows 桌宠动画提示**：桌宠动效遵循系统无障碍设置；若在 Windows 11 启用桌宠后发现动作静止、无 60fps 弹性过渡或眨眼回弹，通常是系统关闭了「动画效果」导致 Edge WebView2 触发了 `prefers-reduced-motion: reduce`。前往 **Windows 设置 → 辅助功能 → 视觉效果 → 开启「动画效果」** 即可立即恢复完整动效。
- **独立设置与 60fps 实时动作预览台**：单击桌宠弹出嘴边互动气泡，双击或点「设置」打开独立设置窗，改动经 WebSocket 实时同步给桌面上的桌宠。
- **🍅 番茄钟专注陪伴**：自定义专注/短休/长休时长与轮次，气泡内与设置页双向实时倒计时同步，专注时桌宠切换陪伴态、结束时自动欢呼庆功。
- **💬 AI 聊天伴侣**：支持离线人设陪聊、OpenAI 兼容接口（OpenAI / DeepSeek / OpenRouter / 硅基流动 / Kimi 等）、Anthropic、Gemini 与本地 Ollama，保留多轮对话记忆并根据回复语气自动联动桌宠表情。
- **💧 喝水 / 护眼 / 久坐定时提醒**：支持自定义提醒间隔、专注期间免打扰、到点自动下墙弹窗提醒与今日喝水/健康打卡统计。
- **🎨 自定义角色包工坊**：最少只需上传 1 张透明底 PNG/WebP 即可快速创建专属桌宠；软件内置一键导出完整 `.zip` 导入模板包（含注释 `manifest.json`、制作说明与透明底示例立绘）及立绘命名速查表，自动享有 60fps 弹簧物理动画。

## 动作与状态

设置预览的图鉴收录 65 个动作、24 种心情、48 种情境、100 条 11 通道运动曲线、37 种前后双层舞台特效、16 种零遮挡头侧表情点缀、39 个手绘道具和 12 套连招（100% 唯一视觉指纹与防形变门禁校验）。

可在设置中调整活跃度（安静、标准、活泼），以及开关自动打瞌睡和跟随时段作息。

自定义角色包可附带 `sleep`、`happy`、`sad`、`surprised`、`angry`、`shy` 贴图，支持 PNG 和 WebP。缺少可选贴图时，优先使用动作的常规贴图，再回退到 `idle`。

## 快速启动

```bash
# 安装依赖
python -m pip install -r requirements-dev.txt

# 桌面模式启动（默认直接显示桌宠）
python main.py

# 启动时同时打开设置窗口
python main.py --settings

# 浏览器模式调试（/companion 为桌宠预览，/ 为设置中心）
python main.py --browser
```

> **Windows 端使用提示**：若启用桌宠后发现立绘静止无过渡动画（0ms 硬切图、无 60fps 弹性过渡与眨眼回弹），请在 **Windows 设置 → 辅助功能 → 视觉效果** 中开启 **「动画效果」**（关闭该项会使 Edge WebView2 触发 `prefers-reduced-motion: reduce` 并将桌宠降级为静态模式）。
>
> 若 Windows Defender、SmartScreen 或下载来源标记（Mark of the Web）阻止加载 DLL，启动时可能出现 `Python.Runtime.Loader.Initialize` 错误。右键点击 `DeskPet-Windows-x64.zip` → **属性** → 勾选 **「解除锁定」** 后重新解压，或在 PowerShell 中运行 `Get-ChildItem <解压目录> -Recurse | Unblock-File`。

## 验证与打包

```bash
# 离线资产与 spec 校验
python scripts/build_app.py --check

# 全量单元测试
python -m pytest -q

# 构建本机安装包（macOS 生成 dist/DeskPet.app，Windows 生成 dist/DeskPet/DeskPet.exe）
python scripts/build_app.py
```

## 素材致谢

角色基础立绘素材基于 `lokicorvus/crosspet`（CC BY-NC-SA 4.0），详见 `static/pets/LICENSE.md`。
