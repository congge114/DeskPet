from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import io
import json
import logging
import math
from pathlib import Path
import re
import shutil
import struct
import tempfile
from threading import RLock
from typing import Any
from uuid import uuid4
import zipfile
import zlib

from core.config import lock_path_for, process_file_lock
from core.fs_atomic import atomic_replace, atomic_write_text

logger = logging.getLogger(__name__)

BUILTIN_CHARACTER_IDS = frozenset({"codex", "gemini", "claude"})
PACK_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,31}$")
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
OPTIONAL_SPRITE_POSES = ("sleep", "happy", "sad", "surprised", "angry", "shy")
ALLOWED_SPRITE_POSES = frozenset({
    "idle", "blink", "chat", "running", "thinking", "dragging",
    "full", "pass", "degraded", "error", "stretch", "yawn", "hum", "pat",
    "edge_left", "edge_left_peek", "edge_right", "edge_right_peek",
    *OPTIONAL_SPRITE_POSES,
})
ALLOWED_IMAGE_EXTS = frozenset({".webp", ".png"})
MAX_ZIP_BYTES = 20 * 1024 * 1024
MAX_UNPACKED_BYTES = 50 * 1024 * 1024
MAX_SINGLE_IMAGE_BYTES = 8 * 1024 * 1024


def _detect_image_ext(data: bytes) -> str | None:
    if len(data) >= 12 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def _validate_pack_id(pack_id: Any) -> str:
    if not isinstance(pack_id, str):
        raise ValueError("角色 ID 必须以小写字母开头，长度 2-32，仅含小写字母、数字、_ 或 -")
    cleaned = pack_id.strip().lower()
    if not PACK_ID_RE.match(cleaned):
        raise ValueError("角色 ID 必须以小写字母开头，长度 2-32，仅含小写字母、数字、_ 或 -")
    if cleaned in BUILTIN_CHARACTER_IDS:
        raise ValueError(f"角色 ID '{cleaned}' 为内置保留名称，请换一个 ID")
    return cleaned


def _validate_accent(accent: Any) -> str:
    if accent is None:
        value = "#5B8DEF"
    elif isinstance(accent, str):
        value = accent.strip() or "#5B8DEF"
    else:
        raise ValueError("主题色必须为 #RRGGBB 格式")
    if not HEX_COLOR_RE.match(value):
        raise ValueError("主题色必须为 #RRGGBB 格式")
    if value.casefold() == "#ff0000":
        raise ValueError("主题色不能使用保留透明键 #FF0000")
    return value.upper()


def _normalize_lines(raw_lines: Any, name: str) -> dict[str, list[str]]:
    defaults = {
        "greeting": [f"你好呀！我是 {name}，随时陪在你身边 ✨"],
        "chatter": [f"{name} 正在桌面上安安静静陪你工作～", "记得抬头看看远处，喝口温水哦 💧"],
        "pat": [f"嘻嘻，被摸头的 {name} 超开心！", "再来摸一下也可以呀 ♥"],
        "pat_combo": [f"连续摸头攻击！{name} 要脸红啦 ✨"],
        "interact": [f"{name} 元气回应你啦！今天也一起加油 ✨"],
        "full": [f"{name} 满血充能完成！能量 100% ✨"],
        "pass": [f"好耶，{name} 开心得蹦了两下 ♪"],
        "degraded": [f"{name} 电量不足，进入迷糊发呆模式……"],
        "stretch": ["一起伸个大懒腰，放松一下肩膀吧～"],
        "hum": ["哼着轻快的小曲陪你营业 ♪"],
        "yawn": ["哈啊……稍微有点犯困了呢～"],
        "drag_drop": ["稳稳着陆！刚刚飞得真开心～"],
        "edge": ["先去屏幕边缘靠一会儿，需要我随时叫我哦～"],
    }
    if isinstance(raw_lines, dict):
        for key, value in raw_lines.items():
            if not isinstance(key, str) or key not in defaults:
                continue
            if isinstance(value, str) and value.strip():
                defaults[key] = [value.strip()[:180]]
            elif isinstance(value, list):
                cleaned = [str(item).strip()[:180] for item in value if isinstance(item, str) and item.strip()]
                if cleaned:
                    defaults[key] = cleaned[:10]
    return defaults


class CharacterPackManager:
    def __init__(self, data_dir: Path, *, lock_timeout_sec: float = 15.0) -> None:
        self.root = data_dir / "characters"
        self.lock_timeout_sec = lock_timeout_sec
        self._lock_guard = RLock()
        self._pack_locks: dict[str, RLock] = {}
        try:
            self.root.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

    def _pack_dir(self, pack_id: str) -> Path:
        validated = _validate_pack_id(pack_id)
        target = (self.root / validated).resolve()
        if target.parent != self.root.resolve():
            raise ValueError("Invalid character pack path")
        return target

    @contextmanager
    def _pack_lock(self, pack_id: str) -> Iterator[Path]:
        validated = _validate_pack_id(pack_id)
        pack_dir = self._pack_dir(validated)
        with self._lock_guard:
            in_proc = self._pack_locks.setdefault(validated, RLock())
        with in_proc:
            with process_file_lock(lock_path_for(pack_dir), timeout_sec=self.lock_timeout_sec):
                yield pack_dir

    def _write_manifest(self, pack_dir: Path, manifest: dict[str, Any]) -> None:
        atomic_write_text(
            pack_dir / "manifest.json",
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        )

    def _commit_pack_dir(
        self,
        validated_id: str,
        validated_sprites: dict[str, tuple[str, bytes]],
        manifest: dict[str, Any],
    ) -> dict[str, Any]:
        with self._pack_lock(validated_id) as pack_dir:
            self.root.mkdir(parents=True, exist_ok=True)
            staging_dir: Path | None = Path(
                tempfile.mkdtemp(prefix=f".{validated_id}.staging-", dir=self.root)
            )
            backup_dir: Path | None = None
            swapped_out = False
            try:
                sprite_map: dict[str, str] = {}
                for pose, (filename, data) in validated_sprites.items():
                    (staging_dir / filename).write_bytes(data)
                    sprite_map[pose] = filename
                committed_manifest = {**manifest, "sprites": sprite_map}
                result = self._serialize_pack(committed_manifest)
                self._write_manifest(staging_dir, committed_manifest)

                if pack_dir.exists():
                    backup_dir = self.root / f".{validated_id}.backup-{uuid4().hex[:8]}"
                    if backup_dir.exists() or backup_dir.is_symlink():
                        raise FileExistsError(str(backup_dir))
                    atomic_replace(pack_dir, backup_dir)
                    swapped_out = True
                atomic_replace(staging_dir, pack_dir)
                staging_dir = None
                return result
            except Exception:
                if swapped_out and backup_dir is not None and backup_dir.exists() and not pack_dir.exists():
                    try:
                        atomic_replace(backup_dir, pack_dir)
                        backup_dir = None
                    except OSError:
                        logger.error(
                            "Failed to rollback character pack %s from %s",
                            pack_dir,
                            backup_dir,
                            exc_info=True,
                        )
                raise
            finally:
                if staging_dir is not None and staging_dir.exists():
                    shutil.rmtree(staging_dir, ignore_errors=True)
                if swapped_out and staging_dir is None and backup_dir is not None:
                    shutil.rmtree(backup_dir, ignore_errors=True)

    def _serialize_pack(self, manifest: dict[str, Any]) -> dict[str, Any]:
        pack_id = manifest["id"]
        sprites = manifest.get("sprites") or {}
        sprite_urls = {pose: f"/custom-pets/{pack_id}/{filename}" for pose, filename in sprites.items()}
        return {
            **manifest,
            "is_custom": True,
            "has_blink": "blink" in sprites,
            "sprite_urls": sprite_urls,
        }

    def list_packs(self) -> list[dict[str, Any]]:
        packs: list[dict[str, Any]] = []
        if not self.root.is_dir():
            return packs
        for child in sorted(self.root.iterdir()):
            if not child.is_dir() or not PACK_ID_RE.match(child.name) or child.name in BUILTIN_CHARACTER_IDS:
                continue
            manifest_path = child / "manifest.json"
            if not manifest_path.is_file():
                continue
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                if isinstance(manifest, dict) and manifest.get("id") == child.name and (manifest.get("sprites") or {}).get("idle"):
                    packs.append(self._serialize_pack(manifest))
            except (OSError, ValueError):
                continue
        return packs

    def get_pack(self, pack_id: str) -> dict[str, Any] | None:
        if not PACK_ID_RE.match(pack_id) or pack_id in BUILTIN_CHARACTER_IDS:
            return None
        manifest_path = self.root / pack_id / "manifest.json"
        if not manifest_path.is_file():
            return None
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(manifest, dict) and manifest.get("id") == pack_id:
                return self._serialize_pack(manifest)
        except (OSError, ValueError):
            pass
        return None

    def resolve_sprite_file(self, pack_id: str, filename: str) -> Path | None:
        if not PACK_ID_RE.match(pack_id) or pack_id in BUILTIN_CHARACTER_IDS:
            return None
        if "/" in filename or "\\" in filename or filename in {"", ".", ".."}:
            return None
        pack_dir = (self.root / pack_id).resolve()
        candidate = (pack_dir / filename).resolve()
        if candidate.parent != pack_dir or candidate.suffix.lower() not in ALLOWED_IMAGE_EXTS:
            return None
        if candidate.is_symlink() or not candidate.is_file():
            return None
        return candidate

    def create_from_uploads(
        self,
        *,
        pack_id: str,
        name: str,
        title: str = "",
        personality: str = "",
        accent: str = "#5B8DEF",
        system_prompt: str = "",
        greeting: str = "",
        sprites: dict[str, bytes],
    ) -> dict[str, Any]:
        validated_id = _validate_pack_id(pack_id)
        cleaned_name = name.strip()[:32]
        if not cleaned_name:
            raise ValueError("角色名称不能为空")
        validated_accent = _validate_accent(accent)
        if "idle" not in sprites or not sprites["idle"]:
            raise ValueError("必须上传一张主立绘（idle PNG 或 WebP）")

        validated_sprites: dict[str, tuple[str, bytes]] = {}
        for pose, data in sprites.items():
            if pose not in ALLOWED_SPRITE_POSES:
                continue
            if len(data) > MAX_SINGLE_IMAGE_BYTES:
                raise ValueError(f"图片 {pose} 超过 8 MB 大小限制")
            ext = _detect_image_ext(data)
            if ext is None:
                raise ValueError(f"图片 {pose} 不是有效的 PNG 或 WebP 格式")
            validated_sprites[pose] = (f"{pose}{ext}", data)

        if "idle" not in validated_sprites:
            raise ValueError("主立绘（idle）格式无效，仅支持 PNG 或 WebP")

        lines = _normalize_lines({"greeting": [greeting]} if greeting.strip() else None, cleaned_name)
        manifest = {
            "id": validated_id,
            "name": cleaned_name,
            "title": (title.strip() or f"{cleaned_name} · 自定义角色")[:48],
            "personality": (personality.strip() or "自定义桌宠 · 专属陪伴")[:36],
            "accent": validated_accent,
            "system_prompt": system_prompt.strip()[:600],
            "mouth": {"x": 50.0, "y": 46.0},
            "sprites": {pose: filename for pose, (filename, _) in validated_sprites.items()},
            "lines": lines,
        }
        return self._commit_pack_dir(validated_id, validated_sprites, manifest)

    def import_zip(self, filename: str, content: bytes) -> dict[str, Any]:
        if len(content) > MAX_ZIP_BYTES:
            raise ValueError("角色包 ZIP 超过 20 MB 大小限制")
        try:
            zf = zipfile.ZipFile(io.BytesIO(content))
        except zipfile.BadZipFile as exc:
            raise ValueError("无效的 ZIP 压缩包") from exc

        with zf:
            total_size = 0
            entries: list[tuple[str, bytes]] = []
            for info in zf.infolist():
                if info.is_dir():
                    continue
                # Reject symlinks (Unix mode 0o120000).
                if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                    raise ValueError("角色包不允许包含符号链接")
                rel = info.filename.replace("\\", "/").lstrip("/")
                parts = [part for part in rel.split("/") if part]
                if not parts or any(part in {".", ".."} for part in parts):
                    raise ValueError(f"检测到非法路径: {info.filename}")
                if parts[0] == "__MACOSX" or parts[-1].startswith("._"):
                    continue
                total_size += info.file_size
                if total_size > MAX_UNPACKED_BYTES:
                    raise ValueError("角色包解压体积超过 50 MB 上限")
                data = zf.read(info)
                if len(data) > MAX_SINGLE_IMAGE_BYTES:
                    raise ValueError(f"文件 {parts[-1]} 超过 8 MB 大小限制")
                entries.append(("/".join(parts), data))

        if not entries:
            raise ValueError("ZIP 包内没有可用文件")

        # Strip optional single top-level directory wrapper.
        first_segments = {path.split("/")[0] for path, _ in entries}
        if len(first_segments) == 1 and all("/" in path for path, _ in entries):
            entries = [(path.split("/", 1)[1], data) for path, data in entries]

        manifest_raw: dict[str, Any] = {}
        image_files: dict[str, bytes] = {}
        for rel_path, data in entries:
            basename = rel_path.rsplit("/", 1)[-1]
            if basename.lower() == "manifest.json" and "/" not in rel_path:
                try:
                    parsed = json.loads(data.decode("utf-8"))
                    if not isinstance(parsed, dict):
                        raise ValueError("manifest.json 必须是 JSON 对象")
                    manifest_raw = parsed
                except (UnicodeDecodeError, ValueError) as exc:
                    raise ValueError(f"manifest.json 解析失败: {exc}") from exc
                continue
            stem = Path(basename).stem.lower()
            ext = Path(basename).suffix.lower()
            if ext in ALLOWED_IMAGE_EXTS and stem in ALLOWED_SPRITE_POSES:
                image_files[stem] = data

        stem_fallback = re.sub(r"[^a-z0-9_-]+", "_", Path(filename or "custom_pet").stem.lower()).strip("_") or "custom_pet"
        if not stem_fallback[0].isalpha():
            stem_fallback = f"pet_{stem_fallback}"
        pack_id = _validate_pack_id(str(manifest_raw.get("id") or stem_fallback[:32]))
        name = str(manifest_raw.get("name") or pack_id).strip()[:32]
        if not name:
            raise ValueError("角色名称不能为空")
        accent = _validate_accent(manifest_raw.get("accent"))

        # Support manifest.sprites mapping explicit filenames.
        raw_sprite_map = manifest_raw.get("sprites")
        if isinstance(raw_sprite_map, dict):
            by_name = {path.rsplit("/", 1)[-1]: data for path, data in entries}
            for pose, fname in raw_sprite_map.items():
                if pose in ALLOWED_SPRITE_POSES and isinstance(fname, str) and fname in by_name:
                    image_files[pose] = by_name[fname]

        if "idle" not in image_files:
            raise ValueError("角色包中必须包含 idle.webp 或 idle.png")

        validated_sprites: dict[str, tuple[str, bytes]] = {}
        for pose, data in image_files.items():
            detected_ext = _detect_image_ext(data)
            if detected_ext is None:
                raise ValueError(f"立绘 {pose} 不是合法的 PNG/WebP 图片")
            validated_sprites[pose] = (f"{pose}{detected_ext}", data)

        mouth_raw = manifest_raw.get("mouth") if isinstance(manifest_raw.get("mouth"), dict) else {}
        mx = float(mouth_raw.get("x", 50.0)) if isinstance(mouth_raw.get("x"), (int, float)) else 50.0
        my = float(mouth_raw.get("y", 46.0)) if isinstance(mouth_raw.get("y"), (int, float)) else 46.0
        manifest = {
            "id": pack_id,
            "name": name,
            "title": str(manifest_raw.get("title") or f"{name} · 自定义角色").strip()[:48],
            "personality": str(manifest_raw.get("personality") or "自定义桌宠 · 专属陪伴").strip()[:36],
            "accent": accent,
            "system_prompt": str(manifest_raw.get("system_prompt") or "").strip()[:600],
            "mouth": {"x": max(0.0, min(100.0, mx)), "y": max(0.0, min(100.0, my))},
            "sprites": {pose: fname for pose, (fname, _) in validated_sprites.items()},
            "lines": _normalize_lines(manifest_raw.get("lines"), name),
        }
        return self._commit_pack_dir(pack_id, validated_sprites, manifest)

    def update_pack(
        self,
        pack_id: str,
        *,
        name: str | None = None,
        personality: str | None = None,
        accent: str | None = None,
        system_prompt: str | None = None,
        mouth: dict[str, Any] | None = None,
        lines: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        with self._pack_lock(pack_id) as pack_dir:
            manifest_path = pack_dir / "manifest.json"
            if not manifest_path.is_file():
                return None
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if name is not None:
                name = name.strip()
                if not 1 <= len(name) <= 32:
                    raise ValueError("角色名称长度须为 1–32 个字符")
                manifest["name"] = name
            if personality is not None:
                manifest["personality"] = personality.strip()[:36]
            if accent is not None:
                manifest["accent"] = _validate_accent(accent)
            if system_prompt is not None:
                manifest["system_prompt"] = system_prompt.strip()[:600]
            if mouth is not None:
                point = {"x": 50.0, "y": 46.0, **(manifest.get("mouth") or {})}
                for axis in ("x", "y"):
                    if axis not in mouth:
                        continue
                    value = mouth[axis]
                    if not isinstance(value, (int, float)) or (isinstance(value, float) and math.isnan(value)):
                        raise ValueError(f"嘴部坐标 {axis} 必须为数字")
                    point[axis] = float(max(0.0, min(100.0, value)))
                manifest["mouth"] = point
            if lines is not None:
                existing_lines = manifest.get("lines") or {}
                manifest["lines"] = _normalize_lines({**existing_lines, **lines}, manifest["name"])
            self._write_manifest(pack_dir, manifest)
            return self._serialize_pack(manifest)

    def export_pack_zip(self, pack_id: str) -> bytes | None:
        validated_id = _validate_pack_id(pack_id)
        with self._pack_lock(validated_id) as pack_dir:
            manifest_path = pack_dir / "manifest.json"
            if not manifest_path.is_file():
                return None
            if manifest_path.resolve().parent != pack_dir:
                raise ValueError("Invalid character pack manifest path")
            manifest_data = manifest_path.read_bytes()
            manifest = json.loads(manifest_data)
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(f"{validated_id}/manifest.json", manifest_data)
                filenames = (manifest.get("sprites") or {}).values()
                for filename in dict.fromkeys(name for name in filenames if isinstance(name, str)):
                    sprite = self.resolve_sprite_file(validated_id, filename)
                    if sprite is not None and sprite.parent == pack_dir:
                        archive.write(sprite, f"{validated_id}/{filename}")
            return output.getvalue()

    def delete_pack(self, pack_id: str) -> bool:
        with self._pack_lock(pack_id) as pack_dir:
            if not pack_dir.is_dir():
                return False
            shutil.rmtree(pack_dir)
            return True

    @staticmethod
    def template_manifest() -> dict[str, Any]:
        return {
            "id": "my_cat",
            "name": "橘猫酱",
            "title": "桌面小橘猫 · 摸鱼搭档",
            "personality": "慵懒可爱 · 爱晒太阳",
            "accent": "#F59E0B",
            "system_prompt": "你是住在桌面上的可爱小橘猫，语气温柔带一点懒洋洋的喵。",
            "mouth": {"x": 50, "y": 46},
            "sprites": {
                "idle": "idle.png",
                "blink": "blink.png",
                "full": "full.png",
                "pat": "pat.png",
                "sleep": "sleep.png",
            },
            "optional_sprites": {
                "chat": "chat.webp",
                "pass": "pass.webp",
                "degraded": "degraded.webp",
                "error": "error.webp",
                "thinking": "thinking.webp",
                "running": "running.webp",
                "dragging": "dragging.webp",
                "stretch": "stretch.webp",
                "yawn": "yawn.webp",
                "hum": "hum.webp",
                "edge_left_peek": "edge_left_peek.webp",
                "edge_right_peek": "edge_right_peek.webp",
                **{pose: f"{pose}.webp" for pose in OPTIONAL_SPRITE_POSES},
            },
            "lines": {
                "greeting": ["喵～今天也要开心工作哦！", "小橘猫已就位，累了随时摸摸我 ✨"],
                "chatter": ["伸个懒腰继续晒太阳～", "记得喝口温水喵 💧"],
                "pat": ["呼噜呼噜～再摸一下！"],
                "pat_combo": ["连续摸头太舒服啦，要融化成猫饼了～"],
                "interact": ["送你一根小鱼干 ✨"],
                "full": ["元气满格喵！冲鸭 ✨"],
                "degraded": ["喵呜……脑袋转不动了……"],
                "edge": ["我先去屏幕边趴着晒太阳啦～"],
            },
        }

    @staticmethod
    def _sample_cat_png(variant: str = "idle") -> bytes:
        w = h = 96
        rows = bytearray()
        for y in range(h):
            rows.append(0)
            for x in range(w):
                dx, dy = (x - 48) / 28.0, (y - 54) / 25.0
                in_head = (dx * dx + dy * dy) <= 1.0
                in_left_ear = 20 <= x <= 38 and 18 <= y <= 40 and (x - 20) >= (38 - y) * 0.45 and (38 - x) >= (y - 18) * 0.2
                in_right_ear = 58 <= x <= 76 and 18 <= y <= 40 and (76 - x) >= (38 - y) * 0.45 and (x - 58) >= (y - 18) * 0.2
                if not (in_head or in_left_ear or in_right_ear):
                    rows.extend((0, 0, 0, 0))
                    continue
                r, g, b, a = (252, 186, 104, 255)
                if (dx * dx + dy * dy) > 0.86 and in_head:
                    r, g, b = (212, 134, 56)
                if ((x - 29) ** 2 + (y - 58) ** 2 <= 25) or ((x - 67) ** 2 + (y - 58) ** 2 <= 25):
                    r, g, b = (247, 146, 168) if variant in ("pat", "full") else (248, 162, 152)
                for ex in (36, 60):
                    if variant in ("blink", "sleep", "pat"):
                        if abs(x - ex) <= 5 and abs(y - (50 + ((x - ex) ** 2) // 12)) <= 1:
                            r, g, b = (78, 52, 42)
                    elif variant == "full":
                        if abs(x - ex) <= 5 and abs(y - (50 - ((x - ex) ** 2) // 12)) <= 1:
                            r, g, b = (78, 52, 42)
                    else:
                        if (x - ex) ** 2 + (y - 50) ** 2 <= 14:
                            r, g, b = (255, 255, 255) if (x - ex + 1) ** 2 + (y - 49) ** 2 <= 3 else (72, 48, 38)
                if 44 <= x <= 52 and abs(y - (58 + abs(abs(x - 48) - 2))) <= 1:
                    r, g, b = (110, 66, 52)
                rows.extend((r, g, b, a))

        def chunk(tag: bytes, payload: bytes) -> bytes:
            return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

        ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
        return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b"")

    @classmethod
    def template_readme(cls) -> str:
        return (
            "# DeskPet 自定义角色包导入模板\n\n"
            "本压缩包是一个**可直接导入测试**的完整角色包模板。\n"
            "你可以直接用自己的透明底 PNG / WebP 立绘替换里面的图片，修改 `manifest.json` 后重新压缩为 `.zip`，"
            "在 DeskPet「设置 → AI 与角色包 → 导入 .zip 角色包」一键导入。\n\n"
            "## 1. 立绘规格要求\n"
            "- 格式：透明底 `.png` 或 `.webp`（单张 ≤ 4MB，推荐正方形 `384×384` 或 `512×512`，角色脚底对齐画布底部附近）\n"
            "- 注意：请避开纯红透明色键 `RGB(255, 0, 0)`（Windows 桌面透明层保留色，可用 `#E2556A` 等柔和红替代）\n"
            "- 最少只需保留 **1 张 `idle.png`（或 `idle.webp`）** 即可正常运行全部 60fps 物理动画与通用动作！\n\n"
            "## 2. 支持的立绘文件名对照（未提供的会自动回退到 `idle`）\n"
            "- **必选基础**：`idle`（日常待机）\n"
            "- **推荐补充**：`blink`（闭眼眨眼）、`full`（元气满格）、`pat`（摸头害羞）、`degraded`（迷糊发呆）、`chat`（聊天倾听）\n"
            "- **进阶动作**：`pass`、`error`、`thinking`、`running`、`dragging`、`stretch`、`yawn`、`hum`、`edge_left` / `edge_left_peek` / `edge_right` / `edge_right_peek`\n"
            "- **情绪扩展**：`sleep`（熟睡）、`happy`（开心）、`sad`（低落）、`surprised`（惊喜/吓一跳）、`angry`（生气）、`shy`（害羞）\n\n"
            "## 3. 打包方式\n"
            "- 支持将 `manifest.json` 与图片直接放在 `.zip` 根目录，或放在单层文件夹内压缩。\n"
        )

    @classmethod
    def build_template_zip(cls) -> bytes:
        buf = io.BytesIO()
        manifest_bytes = (json.dumps(cls.template_manifest(), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("my_cat_template/manifest.json", manifest_bytes)
            zf.writestr("my_cat_template/README-角色包制作说明.md", cls.template_readme().encode("utf-8"))
            for pose in ("idle", "blink", "full", "pat", "sleep"):
                zf.writestr(f"my_cat_template/{pose}.png", cls._sample_cat_png(pose))
        return buf.getvalue()
