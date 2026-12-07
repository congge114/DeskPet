# DeskPet

跨平台（macOS Apple Silicon + Windows 11）二次元桌面宠物与液态玻璃悬浮窗应用，由 SanityCheck 桌面伴侣模块独立抽离构建，100% 离线运行。

## 核心特性

- **三位性格鲜明的角色 & 15 套招牌待机动作**
  - **Codex 酱（GPT 娘 · 六边形前辈）**：总分总列提纲、摸鱼甩注释、高情商捧哏、端咖啡续命、讲 PPT
  - **Gemini 酱（多模态少女 · 魔术师）**：反重力漂浮、Nano 香蕉画笔、一眼看图扫描、星辰烟花、反重力转圈
  - **Claude 酱（圣女大小姐 · 原则派）**：抱 Clawd 发呆、礼貌反思、翻书静心、优雅品茶、举起 Clawd 助威
- **60fps 弹性物理动画引擎**：连续仿射绘制无横纹、阻尼弹簧骨架、自然眨眼、摸头连击、拖拽惯性倾斜与落地尘土。
- **四边走墙趴边**：闲置自动走去屏幕左/右扒墙、顶部倒吊或底部探头，悬停探头、点击跳回桌面，也可关闭走墙留在桌面高频互动。
- **跨平台真透明穿透壳**：
  - macOS：无边框透明窗口 + 30Hz 原生 `NSTimer` 命中区穿透 + 非焦点原生悬停 + 全局外部点击收回气泡；
  - Windows 11：DWM `DwmExtendFrameIntoClientArea(-1)` 真透明 + Win32 `SetWindowRgn` 精准命中区 + 100Hz 原生拖拽 + `MonitorFromPoint` 多屏纵向夹紧。
- **独立设置与 60fps 实时动作预览台**：单击桌宠弹出嘴边互动气泡，双击或点「设置」打开独立设置窗，改动经 WebSocket 实时同步给桌面上的桌宠。
- **🍅 番茄钟专注陪伴**：自定义专注/短休/长休时长与轮次，气泡内与设置页双向实时倒计时同步，专注时桌宠切换陪伴态、结束时自动欢呼庆功。
- **💬 AI 聊天伴侣**：支持离线人设陪聊、OpenAI 兼容接口（OpenAI / DeepSeek / OpenRouter / 硅基流动 / Kimi 等）、Anthropic、Gemini 与本地 Ollama，保留多轮对话记忆并根据回复语气自动联动桌宠表情。
- **💧 喝水 / 护眼 / 久坐定时提醒**：支持自定义提醒间隔、专注期间免打扰、到点自动下墙弹窗提醒与今日喝水/健康打卡统计。
- **🎨 自定义角色包工坊**：最少只需上传 1 张透明底 PNG/WebP 即可快速创建专属桌宠，也支持导入 `.zip` 角色包与下载 `manifest.json` 模板，自动享有 60fps 弹簧物理动画。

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
