from __future__ import annotations

import asyncio
import hashlib
import hmac
import inspect
import logging
import os
import platform
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import quote, unquote, urljoin, urlsplit
from zipfile import ZipFile

import httpx
from pydantic import BaseModel

from core.version import APP_VERSION, GITHUB_RELEASES_WEB, GITHUB_REPO, is_newer_version, normalize_version

logger = logging.getLogger(__name__)

MAX_ASSET_BYTES = 300 * 1024**2
MAX_EXTRACTED_BYTES = 1024**3
BUSY_STATES = {"checking", "downloading", "verifying", "extracting", "installing"}
SHA256 = re.compile(r"[0-9a-fA-F]{64}")
DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])", re.I)


class UpdateStatus(BaseModel):
    current_version: str = APP_VERSION
    state: Literal["idle", "checking", "available", "up_to_date", "downloading", "verifying", "extracting", "installing", "error"] = "idle"
    update_available: bool = False
    can_self_update: bool = False
    self_update_reason: str | None = None
    latest_version: str | None = None
    release_name: str | None = None
    release_url: str | None = None
    release_notes: str | None = None
    published_at: str | None = None
    asset_name: str | None = None
    asset_url: str | None = None
    asset_size: int | None = None
    asset_sha256: str | None = None
    downloaded_bytes: int = 0
    total_bytes: int | None = None
    progress_percent: float | None = None
    checked_at: str | None = None
    error: str | None = None
    ignored: bool = False


@dataclass(frozen=True)
class InstallTarget:
    supported: bool
    kind: str
    target_path: Path | None
    executable_path: Path | None
    writable: bool
    reason: str | None


def _is_allowed_update_url(url):
    if not isinstance(url, str) or any(
        char == "\\" or char.isspace() or unicodedata.category(char).startswith("C")
        for char in url
    ):
        return False
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        return (
            parsed.scheme == "https" and parsed.port in (None, 443)
            and "@" not in parsed.netloc
            and (host in {
                "github.com", "api.github.com", "objects.githubusercontent.com",
                "release-assets.githubusercontent.com", "github-releases.githubusercontent.com",
            } or (host.endswith(".githubusercontent.com") and not host.startswith(".")))
        )
    except ValueError:
        return False


def expected_asset_name(system=None, machine=None):
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    if system == "darwin" and machine in {"arm64", "aarch64"}:
        return "DeskPet-macOS-arm64.zip"
    if system in {"win32", "windows"} and machine in {"amd64", "x86_64", "x64"}:
        return "DeskPet-Windows-x64.zip"
    return None


def _is_writable(directory: Path) -> bool:
    try:
        with tempfile.NamedTemporaryFile(dir=directory, prefix=".deskpet-write-"):
            pass
    except OSError:
        return False
    return True


def detect_install_target(executable=None, frozen=None, system=None):
    executable = Path(executable or sys.executable).absolute()
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    system = (system or platform.system()).lower()
    if not frozen:
        return InstallTarget(False, "source", None, executable, False, "源码运行暂不支持应用内更新")
    if system == "darwin":
        for app in executable.parents:
            macos_dir = app / "Contents" / "MacOS"
            if app.suffix.lower() == ".app" and executable.is_relative_to(macos_dir) and macos_dir.is_dir():
                if "AppTranslocation" in executable.parts:
                    return InstallTarget(False, "macos", app, executable, False, "请先将 DeskPet 移到应用程序文件夹")
                writable = _is_writable(app.parent)
                return InstallTarget(writable, "macos", app, executable, writable, None if writable else "应用所在目录不可写")
    if system in {"windows", "win32"}:
        executable = executable.resolve()
        folder = executable.parent
        if folder != folder.parent and (folder / "DeskPet.exe").is_file():
            writable = _is_writable(folder)
            return InstallTarget(writable, "windows", folder, executable, writable, None if writable else "应用所在目录不可写")
    return InstallTarget(False, system, None, executable, False, "无法识别当前应用安装位置")


def _path_key(part):
    return unicodedata.normalize("NFD", part).casefold()


def validate_zip_archive(archive_path, *, allow_symlinks):
    entries = {}
    links = {}
    size = 0
    with ZipFile(archive_path) as archive:
        for entry in archive.infolist():
            name = entry.orig_filename
            parts = name.removesuffix("/").split("/")
            if any(char in name for char in ("\\", "\0", ":")) or any(part in ("", ".", "..") for part in parts):
                raise ValueError("压缩包路径无效")
            if not allow_symlinks and any(
                part.endswith((" ", ".")) or DEVICE.fullmatch(part.split(".")[0].rstrip())
                or any(char in '<>"|?*' or ord(char) < 32 for char in part)
                for part in parts
            ):
                raise ValueError("压缩包含无效的 Windows 文件名")
            key = tuple(map(_path_key, parts))
            if key in entries:
                raise ValueError("压缩包含重复路径")
            entries[key] = entry.is_dir()
            mode = stat.S_IFMT(entry.external_attr >> 16)
            if mode not in (0, stat.S_IFREG, stat.S_IFDIR, stat.S_IFLNK):
                raise ValueError("压缩包含特殊文件")
            size += entry.file_size
            if size > MAX_EXTRACTED_BYTES:
                raise ValueError("压缩包解压大小超过限制")
            if mode == stat.S_IFLNK:
                if not allow_symlinks or entry.is_dir() or entry.file_size > 4096:
                    raise ValueError("压缩包含无效符号链接")
                dest = archive.read(entry).decode("utf-8")
                if not dest or dest.startswith("/") or any(char in dest for char in ("\\", "\0", ":")):
                    raise ValueError("压缩包符号链接目标无效")
                links[key] = dest.split("/")

    for key in entries:
        if any(entries.get(key[:i]) is False for i in range(1, len(key))):
            raise ValueError("压缩包文件与目录冲突")
    for key, dest in links.items():
        resolved = list(key[:-1])
        remaining = deque(dest)
        traversals = 0
        while remaining:
            part = remaining.popleft()
            if part in ("", "."):
                continue
            if part == "..":
                if not resolved:
                    raise ValueError("压缩包符号链接指向解压目录外")
                resolved.pop()
                continue
            resolved.append(_path_key(part))
            if target := links.get(tuple(resolved)):
                traversals += 1
                if traversals > 40:
                    raise ValueError("压缩包含循环符号链接")
                resolved.pop()
                remaining.extendleft(reversed(target))


def extract_verified_archive(archive_path, extract_dir, *, target_kind):
    archive_path, extract_dir = Path(archive_path), Path(extract_dir)
    if target_kind not in {"macos", "windows"}:
        raise ValueError("不支持的安装类型")
    validate_zip_archive(archive_path, allow_symlinks=target_kind == "macos")
    extract_dir.mkdir(parents=True, exist_ok=True)
    if any(extract_dir.iterdir()):
        raise ValueError("解压目录必须为空")
    if target_kind == "macos":
        subprocess.run(["/usr/bin/ditto", "-x", "-k", str(archive_path), str(extract_dir)], check=True)
        app = extract_dir / "DeskPet.app"
        binary = app / "Contents/MacOS/DeskPet"
        if binary.resolve().is_relative_to(app) and binary.is_file():
            return app
    else:
        root = extract_dir.resolve()
        with ZipFile(archive_path) as archive:
            for entry in archive.infolist():
                destination = (root / entry.filename).resolve()
                if not destination.is_relative_to(root):
                    raise ValueError("压缩包路径指向解压目录外")
                if entry.is_dir():
                    destination.mkdir(parents=True, exist_ok=True)
                else:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(entry) as source, destination.open("xb") as output:
                        shutil.copyfileobj(source, output)
        for folder in (extract_dir, extract_dir / "DeskPet"):
            if (folder / "DeskPet.exe").is_file() and (
                (folder / "_internal").is_dir()
                or any(p.is_file() and p.suffix.lower() in {".dll", ".pyd"} for p in folder.iterdir())
            ):
                return folder
    raise ValueError("压缩包缺少完整的 DeskPet 应用")


def build_macos_updater_script(target_path, extracted_path, staging_dir, pid):
    return f"""#!/bin/sh
set -eu
TARGET_APP={shlex.quote(str(target_path))}
SOURCE_APP={shlex.quote(str(extracted_path))}
STAGING={shlex.quote(str(staging_dir))}
trap 'rm -rf -- "$STAGING"; rm -f -- "$0"' EXIT
count=0
while kill -0 {int(pid)} 2>/dev/null; do
    [ "$count" -lt 150 ] || exit 1
    sleep 0.2
    count=$((count + 1))
done
PARENT=$(dirname "$TARGET_APP")
BACKUP="$PARENT/.deskpet-backup.$$"
WORK=$(mktemp -d "$PARENT/.deskpet-update.XXXXXXXX")
trap 'rm -rf -- "$WORK" "$STAGING"; rm -f -- "$0"' EXIT
/usr/bin/ditto "$SOURCE_APP" "$WORK/DeskPet.app"
/usr/bin/xattr -dr com.apple.quarantine "$WORK/DeskPet.app" 2>/dev/null || true
if [ -e "$BACKUP" ] || [ -L "$BACKUP" ]; then exit 1; fi
mv -- "$TARGET_APP" "$BACKUP"
if ! mv -- "$WORK/DeskPet.app" "$TARGET_APP"; then
    mv -- "$BACKUP" "$TARGET_APP"
    /usr/bin/open "$TARGET_APP"
    exit 1
fi
if ! /usr/bin/open "$TARGET_APP"; then
    mv -- "$TARGET_APP" "$WORK/failed.app"
    mv -- "$BACKUP" "$TARGET_APP"
    /usr/bin/open "$TARGET_APP" || true
    exit 1
fi
rm -rf -- "$BACKUP"
"""


def build_windows_updater_script(target_path, extracted_path, staging_dir, pid):
    def literal(path):
        return "'" + str(path).replace("'", "''") + "'"

    return f"""$ErrorActionPreference = 'Stop'
$target = {literal(target_path)}
$source = {literal(extracted_path)}
$staging = {literal(staging_dir)}
$oldPid = {int(pid)}
$parent = Split-Path -Parent $target
$backupName = ".deskpet-backup-$([guid]::NewGuid())"
$backup = Join-Path $parent $backupName
function Copy-App($from, $to) {{
    & robocopy.exe $from $to /E /XJ /R:3 /W:1 | Out-Host
    if ($LASTEXITCODE -ge 8) {{ throw "Robocopy failed ($LASTEXITCODE)" }}
}}
function Start-App {{
    Start-Process -FilePath (Join-Path $target 'DeskPet.exe') -WorkingDirectory $target
}}
try {{
    if (Get-Process -Id $oldPid -ErrorAction SilentlyContinue) {{
        Wait-Process -Id $oldPid -Timeout 30 -ErrorAction SilentlyContinue
        if (Get-Process -Id $oldPid -ErrorAction SilentlyContinue) {{ throw 'Application did not exit' }}
    }}
    Set-Location -LiteralPath $staging
    $renamed = $false
    for ($attempt = 1; $attempt -le 5; $attempt++) {{
        try {{
            Move-Item -LiteralPath $target -Destination $backup -Force
            $renamed = $true
            break
        }} catch {{
            if ($attempt -lt 5) {{ Start-Sleep -Milliseconds 600 }}
        }}
    }}
    $copyStarted = $false
    if (-not $renamed) {{
        $backup = Join-Path $target $backupName
        [System.IO.Directory]::CreateDirectory($backup) | Out-Null
    }}
    try {{
        if (-not $renamed) {{
            (Get-ChildItem -LiteralPath $target -Force) | Where-Object {{ $_.FullName -ne $backup }} | ForEach-Object {{
                Move-Item -LiteralPath $_.FullName -Destination $backup -Force
            }}
        }}
        $copyStarted = $true
        Copy-App $source $target
        Start-App
    }} catch {{
        if ($renamed) {{
            if (Test-Path -LiteralPath $target) {{ Remove-Item -LiteralPath $target -Recurse -Force }}
            Move-Item -LiteralPath $backup -Destination $target -Force
        }} else {{
            if ($copyStarted) {{
                (Get-ChildItem -LiteralPath $target -Force) | Where-Object {{ $_.FullName -ne $backup }} | ForEach-Object {{
                    Remove-Item -LiteralPath $_.FullName -Recurse -Force
                }}
            }}
            (Get-ChildItem -LiteralPath $backup -Force) | ForEach-Object {{
                Move-Item -LiteralPath $_.FullName -Destination $target -Force
            }}
            Remove-Item -LiteralPath $backup -Force
        }}
        Start-App
        throw
    }}
    Remove-Item -LiteralPath $backup -Recurse -Force -ErrorAction SilentlyContinue
}} finally {{
    Set-Location -LiteralPath (Split-Path -Parent $staging)
    Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
}}
"""


def launch_update_helper(target, extracted_path, staging_dir):
    staging_dir = Path(staging_dir)
    if target.kind == "windows":
        staging_dir = staging_dir.resolve()
        target_path = Path(target.target_path).resolve()
        extracted_path = Path(extracted_path).resolve()
        if staging_dir.is_relative_to(target_path):
            raise ValueError("更新暂存目录必须位于应用目录外")
        script = staging_dir.parent / f"apply-{staging_dir.name}.ps1"
        script.write_text(build_windows_updater_script(target_path, extracted_path, staging_dir, os.getpid()), encoding="utf-8-sig")
        command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", str(script)]
        options = {"creationflags": (
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )}
    else:
        script = staging_dir.parent / f"apply-{staging_dir.name}.sh"
        with os.fdopen(os.open(script, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o700), "w", encoding="utf-8") as handle:
            handle.write(build_macos_updater_script(target.target_path, extracted_path, staging_dir, os.getpid()))
        command = ["/bin/sh", str(script)]
        options = {"start_new_session": True}
    with (staging_dir.parent / "updater.log").open("ab") as log:
        return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, cwd=staging_dir.parent, close_fds=True, **options)


class AppUpdater:
    def __init__(self, data_dir, config, event_bus=None, *, current_version=APP_VERSION, repo=GITHUB_REPO, client_factory=None):
        self._data_dir = Path(data_dir)
        self._config = config
        self._events = event_bus
        self._current_version = current_version
        self._repo = repo
        self._web = GITHUB_RELEASES_WEB if repo == GITHUB_REPO else f"https://github.com/{repo}/releases/latest"
        self._client_factory = client_factory
        self._status = UpdateStatus(current_version=current_version, release_url=self._web)
        self._checked = None
        self._install_task = None
        self._check_lock = asyncio.Lock()

    def _client(self):
        if self._client_factory is not None:
            return self._client_factory()
        return httpx.AsyncClient(
            trust_env=True, follow_redirects=False, timeout=30,
            headers={"Accept": "application/vnd.github+json", "Accept-Encoding": "identity",
                     "User-Agent": f"DeskPet/{self._current_version}", "X-GitHub-Api-Version": "2022-11-28"},
        )

    def _error_text(self, error):
        settings = self._config.load()
        value = re.sub(r"(://)[^/\s@]+@", r"\1***@", str(error))
        for secret in sorted(filter(None, (settings.ai_api_key, os.getenv(settings.ai_api_key_env or ""))), key=len, reverse=True):
            value = value.replace(secret, "***")
        return value or type(error).__name__

    def get_status(self):
        ignored = self._config.load().ignored_update_version
        latest = self._status.latest_version
        is_ignored = bool(
            latest and ignored and (ignored == latest or normalize_version(ignored) == latest)
        )
        return self._status.model_copy(update={"ignored": is_ignored})

    async def _publish(self, **changes):
        self._status = self._status.model_copy(update=changes)
        status = self.get_status()
        if self._events is not None:
            await self._events.publish("update.status", status.model_dump())
        return status

    async def set_ignored_version(self, version):
        await asyncio.to_thread(self._config.update, {"ignored_update_version": version})
        return await self._publish()

    async def _open(self, client, url):
        for _ in range(10):
            if not _is_allowed_update_url(url):
                raise ValueError("更新地址不受信任")
            response = await client.send(client.build_request("GET", url), stream=True, follow_redirects=False)
            if response.status_code not in (301, 302, 303, 307, 308):
                return response
            location = response.headers.get("location")
            await response.aclose()
            if not location or any(c.isspace() or c == "\\" or unicodedata.category(c).startswith("C") for c in location):
                raise ValueError("更新重定向地址无效")
            url = urljoin(url, location)
        raise ValueError("更新重定向次数过多")

    async def _read(self, client, url, limit):
        response = await self._open(client, url)
        try:
            response.raise_for_status()
            data = bytearray()
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                if len(data) > limit:
                    raise ValueError("更新元数据超过大小限制")
            return bytes(data)
        finally:
            await response.aclose()

    async def _web_release(self, client, name):
        response = await client.get(self._web, follow_redirects=False)
        if response.status_code not in (301, 302, 303, 307, 308):
            response.raise_for_status()
            raise ValueError("发布页未返回版本地址")
        location = response.headers.get("location", "")
        if any(c.isspace() or c == "\\" or unicodedata.category(c).startswith("C") for c in location):
            raise ValueError("发布页重定向无效")
        url = urljoin(self._web, location)
        parsed = urlsplit(url)
        prefix = f"/{self._repo}/releases/tag/"
        if not _is_allowed_update_url(url) or parsed.hostname != "github.com" or not parsed.path.startswith(prefix):
            raise ValueError("发布页重定向无效")
        tag = unquote(parsed.path[len(prefix):])
        version = normalize_version(tag)
        if version is None or tag.strip() != tag:
            raise ValueError("发布页版本号无效")
        base = f"https://github.com/{self._repo}/releases/download/{quote(tag, safe='')}"
        return {"tag_name": tag, "html_url": url, "prerelease": "-" in version, "assets": [
            {"name": filename, "browser_download_url": f"{base}/{filename}"}
            for filename in ("SHA256SUMS.txt", name) if filename
        ]}

    async def _release_status(self, client):
        import json

        name = expected_asset_name()
        try:
            release = json.loads(await self._read(client, f"https://api.github.com/repos/{self._repo}/releases/latest", 4 * 1024**2))
        except httpx.HTTPStatusError as error:
            if error.response.status_code == 404:
                return {"state": "up_to_date"}
            if error.response.status_code not in (403, 429):
                raise
            release = await self._web_release(client, name)
        version = normalize_version(release.get("tag_name"))
        if not version or release.get("draft") or release.get("prerelease") or "-" in version:
            return {"state": "up_to_date"}
        available = is_newer_version(version, self._current_version)
        page = release.get("html_url")
        status = dict(
            state="available" if available else "up_to_date", update_available=available,
            latest_version=version, release_name=release.get("name"),
            release_url=page if _is_allowed_update_url(page) else self._web,
            release_notes=release.get("body"), published_at=release.get("published_at"),
        )
        if not available:
            return status
        target = detect_install_target()
        assets = {asset["name"]: asset for asset in release.get("assets", [])}
        asset = assets.get(name, {})
        asset_url = asset.get("browser_download_url")
        size = asset.get("size")
        digest = asset.get("digest") or ""
        digest = digest[7:] if digest.startswith("sha256:") else ""
        reason = target.reason
        if not _is_allowed_update_url(asset_url):
            reason = reason or "此平台暂无可用的更新包"
        elif size is not None and not 0 < size <= MAX_ASSET_BYTES:
            reason = "更新包大小超过限制"
        else:
            if not SHA256.fullmatch(digest):
                sums_url = assets.get("SHA256SUMS.txt", {}).get("browser_download_url")
                if sums_url:
                    try:
                        sums = await self._read(client, sums_url, 256 * 1024)
                        for line in sums.decode("utf-8").splitlines():
                            fields = line.split(maxsplit=1)
                            if len(fields) == 2 and fields[1].removeprefix("*") == name and SHA256.fullmatch(fields[0]):
                                digest = fields[0]
                                break
                    except (httpx.HTTPError, ValueError) as error:
                        reason = reason or self._error_text(error)
            status.update(asset_name=name, asset_url=asset_url, asset_size=size)
            if SHA256.fullmatch(digest):
                status["asset_sha256"] = digest.lower()
            else:
                reason = reason or "更新包缺少有效的 SHA-256 校验值"
        status["can_self_update"] = bool(target.supported and target.writable and reason is None and status.get("asset_sha256"))
        status["self_update_reason"] = reason
        return status

    async def check_for_updates(self, force=False):
        async with self._check_lock:
            if self._status.state in BUSY_STATES or (
                not force and self._checked is not None and time.monotonic() - self._checked < 300
            ):
                return self.get_status()
            self._status = UpdateStatus(current_version=self._current_version, release_url=self._web)
            await self._publish(state="checking")
            try:
                async with self._client() as client:
                    result = await self._release_status(client)
                self._checked = time.monotonic()
            except Exception as error:
                self._checked = None
                result = {"state": "error", "error": self._error_text(error)}
            return await self._publish(**result, checked_at=datetime.now(timezone.utc).isoformat())

    async def start_install(self, on_ready_to_restart=None):
        status = self.get_status()
        if status.state in BUSY_STATES or not status.can_self_update or not status.asset_url or not status.asset_sha256:
            raise ValueError("当前没有可安装的更新")
        target = detect_install_target()
        if not target.supported or not target.writable:
            raise ValueError(target.reason or "安装位置不可写")
        status = await self._publish(state="downloading", downloaded_bytes=0, total_bytes=status.asset_size,
                                     progress_percent=None, error=None)
        self._install_task = asyncio.create_task(self._install(status, target, on_ready_to_restart))
        return status

    async def _download(self, status, archive):
        digest = hashlib.sha256()
        received = 0
        last_publish = 0.0
        async with self._client() as client:
            response = await self._open(client, status.asset_url)
            try:
                response.raise_for_status()
                length = response.headers.get("content-length")
                parsed_length = int(length) if length and length.isdecimal() else None
                total = status.asset_size or parsed_length
                if (parsed_length is not None and not 0 < parsed_length <= MAX_ASSET_BYTES) or (total and total > MAX_ASSET_BYTES):
                    raise ValueError("更新包大小超过限制")
                with archive.open("wb") as file:
                    async for chunk in response.aiter_bytes(chunk_size=64 * 1024):
                        received += len(chunk)
                        if received > MAX_ASSET_BYTES or (total is not None and received > total):
                            raise ValueError("更新包大小超过限制")
                        digest.update(chunk)
                        file.write(chunk)
                        now = time.monotonic()
                        if now - last_publish >= 0.2:
                            await self._publish(downloaded_bytes=received, total_bytes=total,
                                                progress_percent=100 * received / total if total else None)
                            last_publish = now
                if total is not None and received != total:
                    raise ValueError("更新包大小与发布信息不符")
            finally:
                await response.aclose()
        await self._publish(state="verifying", downloaded_bytes=received, total_bytes=received, progress_percent=100)
        if not hmac.compare_digest(digest.hexdigest(), status.asset_sha256):
            raise ValueError("更新包 SHA-256 校验失败")

    async def _stop_helper(self, helper, *, timeout: float = 5.0) -> bool:
        try:
            helper.terminate()
        except OSError:
            pass
        try:
            await asyncio.to_thread(helper.wait, timeout)
        except (subprocess.TimeoutExpired, OSError):
            pass
        if helper.poll() is not None:
            return True
        try:
            helper.kill()
        except OSError:
            pass
        try:
            await asyncio.to_thread(helper.wait, timeout)
        except (subprocess.TimeoutExpired, OSError):
            pass
        if helper.poll() is not None:
            return True
        logger.warning("Update helper process did not exit after terminate/kill; skipping staging cleanup")
        return False

    async def _install(self, status, target, callback):
        staging = None
        helper = None
        can_cleanup_staging = True
        try:
            self._data_dir.mkdir(parents=True, exist_ok=True)
            staging = Path(tempfile.mkdtemp(prefix="update-", dir=self._data_dir)).resolve()
            archive = staging / "update.zip"
            await self._download(status, archive)
            await self._publish(state="extracting")
            extraction = asyncio.create_task(asyncio.to_thread(
                extract_verified_archive, archive, staging / "extracted", target_kind=target.kind,
            ))
            try:
                extracted = await asyncio.shield(extraction)
            except asyncio.CancelledError:
                await asyncio.gather(extraction, return_exceptions=True)
                raise
            helper = launch_update_helper(target, extracted, staging)
            can_cleanup_staging = False
            await self._publish(state="installing")
            await asyncio.sleep(0.25)
            if helper.poll() is not None:
                helper = None
                can_cleanup_staging = True
                raise ValueError("更新助手启动失败")
            if callback:
                if inspect.iscoroutinefunction(callback):
                    result = callback()
                else:
                    result = await asyncio.to_thread(callback)
                if inspect.isawaitable(result):
                    await result
        except Exception as error:
            if helper is not None:
                can_cleanup_staging = await self._stop_helper(helper)
                helper = None
            await self._publish(state="error", error=self._error_text(error))
        finally:
            if staging is not None and can_cleanup_staging:
                await asyncio.to_thread(shutil.rmtree, staging, True)

    async def close(self):
        if self._install_task and not self._install_task.done() and self._status.state != "installing":
            self._install_task.cancel()
            await asyncio.gather(self._install_task, return_exceptions=True)
