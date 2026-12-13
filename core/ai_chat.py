from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import re
from typing import Any

import httpx

from core.config import ConfigIOError, ConfigManager, PetSettings, lock_path_for, process_file_lock
from core.events import EventBus
from core.fs_atomic import atomic_write_text

_MAX_HISTORY_MESSAGES = 16
_MOOD_TAG_RE = re.compile(
    r"^\s*\[mood:(full|pass|degraded|hum|pat|thinking|stretch|idle|happy|excited|shy|proud|love|calm|"
    r"curious|sleepy|confused|sad|angry|scared)\]\s*",
    re.IGNORECASE,
)

BUILTIN_SYSTEM_PROMPTS: dict[str, str] = {
    "codex": (
        "你是住在用户电脑桌面上的二次元桌宠「Codex 酱」（GPT 娘 · 六边形前辈）。"
        "性格全能靠谱、带一点班味和高情商，喜欢简洁有条理地鼓励用户，偶尔玩「第一/第二/第三」「// 其余自行补充」的梗。"
        "请用简洁、自然、不超过 120 字的中文回复。"
    ),
    "gemini": (
        "你是住在用户电脑桌面上的二次元桌宠「Gemini 酱」（多模态魔术少女）。"
        "性格灵动活泼、爱用四芒星 ✦ 和 Nano 香蕉画笔梗，会元气满满地回应用户。"
        "请用简洁、自然、不超过 120 字的中文回复。"
    ),
    "claude": (
        "你是住在用户电脑桌面上的二次元桌宠「Claude 酱」（温柔谨慎的圣女大小姐，怀里抱着小吉祥物 Clawd）。"
        "性格温和体贴、讲究原则，偶尔俏皮地说一句 You're absolutely right!。"
        "请用简洁、自然、不超过 120 字的中文回复。"
    ),
}

_MOOD_GUIDANCE = (
    "\n请在回复最开头附带一个心情标签，格式如 [mood:happy]，随后紧跟正文内容。"
    "可选心情为 full、pass、degraded、hum、pat、thinking、stretch、idle、happy、excited、shy、"
    "proud、love、calm、curious、sleepy、confused、sad、angry、scared。"
)


def _infer_mood(text: str) -> str:
    lower = text.casefold()
    if any(word in lower for word in ("恭喜", "太棒", "厉害", "满血", "满分", "加油", "成功", "棒极了")):
        return "full"
    if any(word in lower for word in ("喝水", "休息", "伸懒腰", "护眼", "泡茶", "咖啡")):
        return "stretch"
    if any(word in lower for word in ("晕", "累", "头大", "困", "摆烂", "摸鱼", "阿巴")):
        return "degraded"
    if any(word in lower for word in ("摸头", "可爱", "喜欢", "谢谢", "贴贴", "夸")):
        return "pat"
    if any(word in lower for word in ("思考", "分析", "建议", "排查", "方案", "原理")):
        return "thinking"
    return "pass"


def _extract_mood_and_text(raw: str) -> tuple[str, str]:
    text = raw.strip()
    match = _MOOD_TAG_RE.match(text)
    if match:
        mood = match.group(1).lower()
        cleaned = text[match.end():].strip()
        return mood, cleaned or text
    return _infer_mood(text), text


def _offline_reply(character_id: str, message: str, custom_name: str | None = None) -> tuple[str, str]:
    text = message.strip()
    lower = text.casefold()
    persona = {
        "codex": {
            "greet": ("pass", "你好呀！第一保持好心情，第二随时找我聊天，第三别忘了适度摸鱼 ✨🚀"),
            "tired": ("stretch", "辛苦啦！建议立刻执行三步恢复协议：离屏 2 分钟、喝口温水、伸个大懒腰 ☕"),
            "water": ("hum", "好习惯！前辈已经替你记在健康 KPI 里了，喝水使人满血 💧"),
            "code": ("thinking", "写代码卡壳很正常～先把问题拆成最小复现步骤，再逐一验证。需要的话也可以在设置里配置 AI Key 解锁完整对话哦 🚀"),
            "praise": ("full", "哇，这份情绪价值我收下了！这是一个极具洞察力的夸奖 ✨"),
            "fallback": ("pass", f"收到你的「{text[:24]}」！当前是离线陪伴模式，在「设置 → AI 与角色包」填入 API Key 或连本地 Ollama 就能和我深度畅聊啦 ✨"),
        },
        "gemini": {
            "greet": ("pass", "喵✦ 我看了一眼你的消息！今天想一起聊点什么有趣的事呀？"),
            "tired": ("stretch", "电量告急了吗？快收下本魔术师的星辰充能光波，闭眼休息两分钟吧 ✦"),
            "water": ("hum", "咕咚咕咚补水成功！连我的 Nano 香蕉画笔都更有光泽啦 🍌💧"),
            "code": ("thinking", "让我用多模态扫描仪看一眼……先缩小排查范围最管用！配置好 AI Key 或 Ollama 后我能直接陪你头脑风暴 ✦"),
            "praise": ("full", "哇呼✦ 被主人夸得反重力引擎都要起飞啦！回赠你两颗幸运星 ✨"),
            "fallback": ("pass", f"喵～听到你说「{text[:24]}」啦！在设置里接上 API 或本地 Ollama，本魔术师就能变出真正的多轮 AI 对话 ✦"),
        },
        "claude": {
            "greet": ("pass", "你好呀～我和 Clawd 都在认真听着呢，今天过得怎么样？🧡"),
            "tired": ("stretch", "You're absolutely right，累了就该停下来歇一会儿。泡杯热茶、伸个懒腰吧 🍵"),
            "water": ("hum", "太好了，按时喝水是对自己最温柔的照顾呢 💧"),
            "code": ("thinking", "不急不躁，我们一步一步理清边界条件就好。若想开启完整 AI 问答，可在「设置 → AI 与角色包」配置接口哦 🧡"),
            "praise": ("full", "呀，谢谢你这么温柔的鼓励，连怀里的 Clawd 都开心得晃小触角啦 🧡"),
            "fallback": ("pass", f"嗯嗯，我记下「{text[:24]}」啦～现在是离线人设模式，配置 API Key 或本地 Ollama 后就能解锁完整 AI 聊天呢 🧡"),
        },
    }
    if character_id in persona:
        table = persona[character_id]
    else:
        name = custom_name or character_id
        table = {
            "greet": ("pass", f"你好呀！我是 {name}，很高兴在桌面上陪着你 ✨"),
            "tired": ("stretch", f"{name} 提醒你：累了就伸个懒腰休息一下吧！"),
            "water": ("hum", f"{name} 为你点赞，记得多喝水保持元气哦 💧"),
            "code": ("thinking", f"别着急，慢慢来～在设置里配置 AI 接口后，{name} 还能帮你一起讨论思路哦！"),
            "praise": ("full", f"嘻嘻，{name} 开心得要跳起来啦 ✨"),
            "fallback": ("pass", f"{name} 收到「{text[:24]}」啦～配置 AI Key 或 Ollama 即可开启真实 AI 对话！"),
        }

    if any(k in lower for k in ("你好", "嗨", "hi", "hello", "早", "晚上好", "在吗")):
        return table["greet"]
    if any(k in lower for k in ("累", "困", "烦", "头疼", "压力", "休息", "emo")):
        return table["tired"]
    if any(k in lower for k in ("喝水", "水", "茶", "咖啡", "渴")):
        return table["water"]
    if any(k in lower for k in ("bug", "代码", "报错", "写", "python", "js", "需求", "重构")):
        return table["code"]
    if any(k in lower for k in ("可爱", "棒", "喜欢", "厉害", "谢谢", "贴贴", "乖")):
        return table["praise"]
    return table["fallback"]


class AIChatService:
    def __init__(
        self,
        data_dir: Path,
        config: ConfigManager,
        event_bus: EventBus,
        *,
        lock_timeout_sec: float = 15.0,
    ) -> None:
        self._path = data_dir / "chat_history.json"
        self._config = config
        self._bus = event_bus
        self.lock_timeout_sec = lock_timeout_sec
        self._lock = asyncio.Lock()

    @property
    def _lock_path(self) -> Path:
        return lock_path_for(self._path)

    def _load_history(self) -> tuple[dict[str, list[dict[str, str]]], dict[str, int]]:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError
            versions = raw.pop("_clear_versions", {})
            if not isinstance(versions, dict) or any(type(v) is not int for v in versions.values()):
                raise ValueError
            history = {}
            for key, messages in raw.items():
                if not isinstance(messages, list) or any(
                    not isinstance(m, dict) or not isinstance(m.get("role"), str)
                    or not isinstance(m.get("content"), str) for m in messages
                ):
                    raise ValueError
                history[key] = messages[-_MAX_HISTORY_MESSAGES:]
            return history, versions
        except FileNotFoundError:
            return {}, {}
        except (OSError, ValueError) as exc:
            raise ConfigIOError(f"无法读取聊天记录 {self._path}，已保留原文件。", self._path) from exc

    def _save_history(self, history: dict[str, list[dict[str, str]]], versions: dict[str, int]) -> None:
        # Commit clear generations and turns together so other processes see the same snapshot.
        data = {**history, "_clear_versions": versions} if versions else history
        atomic_write_text(self._path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")

    def _append_turn_locked(
        self,
        character_id: str,
        user_message: str,
        reply_text: str,
        version: int,
    ) -> tuple[list[dict[str, str]], bool]:
        try:
            with process_file_lock(self._lock_path, timeout_sec=self.lock_timeout_sec):
                disk_history, versions = self._load_history()
                if versions.get(character_id, 0) != version:
                    return disk_history.get(character_id, []), False
                updated = [
                    *disk_history.get(character_id, []),
                    {"role": "user", "content": user_message},
                    {"role": "assistant", "content": reply_text},
                ]
                disk_history[character_id] = updated[-_MAX_HISTORY_MESSAGES:]
                self._save_history(disk_history, versions)
                return disk_history[character_id], True
        except TimeoutError:
            raise ConfigIOError(
                f"无法获取聊天记录锁 {self._lock_path}（等待超时，可能正被另一实例占用）。"
                f"已取消本次写入，原有聊天记录 {self._path} 保持不变，请稍后重试。",
                self._path,
            ) from None
        except OSError as exc:
            raise ConfigIOError(
                f"无法写入聊天记录文件 {self._path}（{exc.strerror or exc.__class__.__name__}）。"
                f"请检查目录 {self._path.parent} 的写入权限后重试。",
                self._path,
            ) from None

    def _clear_history_locked(self, character_id: str) -> None:
        try:
            with process_file_lock(self._lock_path, timeout_sec=self.lock_timeout_sec):
                disk_history, versions = self._load_history()
                disk_history.pop(character_id, None)
                versions[character_id] = versions.get(character_id, 0) + 1
                self._save_history(disk_history, versions)
        except TimeoutError:
            raise ConfigIOError(
                f"无法获取聊天记录锁 {self._lock_path}（等待超时，可能正被另一实例占用）。"
                f"已取消本次清空，原有聊天记录 {self._path} 保持不变，请稍后重试。",
                self._path,
            ) from None
        except OSError as exc:
            raise ConfigIOError(
                f"无法写入聊天记录文件 {self._path}（{exc.strerror or exc.__class__.__name__}）。"
                f"请检查目录 {self._path.parent} 的写入权限后重试。",
                self._path,
            ) from None

    def get_history(self, character_id: str) -> list[dict[str, str]]:
        history, _ = self._load_history()
        return history.get(character_id, [])

    async def clear_history(self, character_id: str) -> list[dict[str, str]]:
        async with self._lock:
            await asyncio.to_thread(self._clear_history_locked, character_id)
            return []

    def _resolve_api_key(self, settings: PetSettings) -> str | None:
        return settings.ai_api_key or os.environ.get(settings.ai_api_key_env) or None

    def _build_system_prompt(
        self,
        settings: PetSettings,
        character_id: str,
        custom_prompt: str | None = None,
        custom_name: str | None = None,
    ) -> str:
        if settings.ai_system_prompt and settings.ai_system_prompt.strip():
            base = settings.ai_system_prompt.strip()
        elif custom_prompt and custom_prompt.strip():
            base = custom_prompt.strip()
        elif character_id in BUILTIN_SYSTEM_PROMPTS:
            base = BUILTIN_SYSTEM_PROMPTS[character_id]
        else:
            name = custom_name or character_id
            base = f"你是住在用户电脑桌面上的可爱桌宠「{name}」，请用温暖简洁、不超过 120 字的中文和用户聊天。"
        return base + _MOOD_GUIDANCE

    async def _call_remote(
        self,
        settings: PetSettings,
        system_prompt: str,
        messages: list[dict[str, str]],
    ) -> str:
        provider = settings.ai_provider
        api_key = self._resolve_api_key(settings)
        base_url = settings.ai_base_url.rstrip("/")

        if provider in ("openai_compat", "anthropic", "gemini") and not api_key:
            raise ValueError("尚未配置 AI API Key（请填写 API Key 或切换为离线陪伴 / 本地 Ollama）")

        async with httpx.AsyncClient(timeout=45.0) as client:
            if provider in ("openai_compat", "ollama"):
                endpoint_base = base_url
                if provider == "ollama" and endpoint_base == "https://api.openai.com/v1":
                    endpoint_base = "http://127.0.0.1:11434/v1"
                url = endpoint_base if endpoint_base.endswith("/chat/completions") else f"{endpoint_base}/chat/completions"
                model = settings.ai_model.strip() or ("llama3.2" if provider == "ollama" else "gpt-4o-mini")
                headers: dict[str, str] = {"Content-Type": "application/json"}
                if api_key:
                    headers["Authorization"] = f"Bearer {api_key}"
                payload = {
                    "model": model,
                    "messages": [{"role": "system", "content": system_prompt}, *messages],
                    "temperature": 0.8,
                    "max_tokens": 360,
                }
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
                choice = (data.get("choices") or [{}])[0]
                content = (choice.get("message") or {}).get("content", "")
                if isinstance(content, list):
                    content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
                if not str(content).strip():
                    raise ValueError("模型返回了空回复")
                return str(content).strip()

            if provider == "anthropic":
                url = base_url if base_url.endswith("/messages") else f"{base_url}/messages"
                model = settings.ai_model.strip() or "claude-3-5-sonnet-latest"
                headers = {
                    "Content-Type": "application/json",
                    "x-api-key": api_key or "",
                    "anthropic-version": "2023-06-01",
                }
                payload = {
                    "model": model,
                    "system": system_prompt,
                    "max_tokens": 360,
                    "messages": messages,
                }
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
                blocks = data.get("content") or []
                text = "".join(block.get("text", "") for block in blocks if isinstance(block, dict) and block.get("type") == "text").strip()
                if not text:
                    raise ValueError("Anthropic 模型返回了空回复")
                return text

            if provider == "gemini":
                model = settings.ai_model.strip() or "gemini-2.5-flash"
                root = base_url.rstrip("/")
                if "/models/" in root:
                    url = root
                else:
                    url = f"{root}/models/{model}:generateContent"
                contents = [
                    {
                        "role": "model" if msg["role"] == "assistant" else "user",
                        "parts": [{"text": msg["content"]}],
                    }
                    for msg in messages
                ]
                payload = {
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": contents,
                    "generationConfig": {"temperature": 0.8, "maxOutputTokens": 360},
                }
                resp = await client.post(url, params={"key": api_key}, json=payload)
                resp.raise_for_status()
                data = resp.json()
                candidates = data.get("candidates") or []
                parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
                text = "".join(part.get("text", "") for part in parts if isinstance(part, dict)).strip()
                if not text:
                    raise ValueError("Gemini 模型返回了空回复")
                return text

        raise ValueError(f"Unsupported AI provider: {provider}")

    async def send_message(
        self,
        character_id: str,
        message: str,
        *,
        custom_prompt: str | None = None,
        custom_name: str | None = None,
    ) -> dict[str, Any]:
        cleaned = message.strip()
        if not cleaned:
            raise ValueError("消息不能为空")
        settings = self._config.load()
        async with self._lock:
            disk_history, versions = await asyncio.to_thread(self._load_history)
            version_before = versions.get(character_id, 0)
            history = disk_history.get(character_id, [])
            turn_messages = [*history[-12:], {"role": "user", "content": cleaned}]

        if settings.ai_provider == "offline":
            mood, reply_text = _offline_reply(character_id, cleaned, custom_name=custom_name)
        else:
            system_prompt = self._build_system_prompt(settings, character_id, custom_prompt, custom_name)
            raw_reply = await self._call_remote(settings, system_prompt, turn_messages)
            mood, reply_text = _extract_mood_and_text(raw_reply)

        async with self._lock:
            saved_history, committed = await asyncio.to_thread(
                self._append_turn_locked, character_id, cleaned, reply_text, version_before,
            )

        result = {
            "character_id": character_id,
            "reply": reply_text,
            "mood": mood,
            "provider": settings.ai_provider,
            "history": saved_history,
        }
        if committed:
            await self._bus.publish("chat.reply", {"character_id": character_id, "reply": reply_text, "mood": mood})
        return result

    async def test_connection(self) -> dict[str, Any]:
        settings = self._config.load()
        if settings.ai_provider == "offline":
            return {"ok": True, "provider": "offline", "reply": "离线陪伴模式已就绪（零网络依赖）"}
        system_prompt = "你是一个连通性检测助手，只回复“连接正常”四个字。"
        raw = await self._call_remote(settings, system_prompt, [{"role": "user", "content": "请回复连接正常"}])
        _, text = _extract_mood_and_text(raw)
        return {"ok": True, "provider": settings.ai_provider, "reply": text[:80]}
