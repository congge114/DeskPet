from __future__ import annotations

import argparse
import importlib.util
import shutil
import subprocess
import sys
from base64 import b64encode
from hashlib import sha384
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent.parent
WINDOWS_CONFIG = Path("assets", "DeskPet.exe.config")
VENDOR = {
    "alpine.min.js": (
        "https://cdn.jsdelivr.net/npm/alpinejs@3.14.9/dist/cdn.min.js",
        "sha384-9Ax3MmS9AClxJyd5/zafcXXjxmwFhZCdsT6HJoJjarvCaAkJlk5QDzjLJm+Wdx5F",
    ),
}
_SETTINGS_SCRIPT_ORDER = [
    "/static/pet-art.js", "/static/pet-animator.js", "/static/settings.js", "/static/vendor/alpine.min.js",
]
_COMPANION_SCRIPT_ORDER = [
    "/static/pet-art.js", "/static/pet-animator.js", "/static/companion.js", "/static/vendor/alpine.min.js",
]


def _matches_integrity(content: bytes, expected: str) -> bool:
    return bool(content) and "sha384-" + b64encode(sha384(content).digest()).decode("ascii") == expected


class _ScriptSources(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.sources: list[str] = []
        self.integrity: dict[str, str | None] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script":
            attributes: dict[str, str | None] = {}
            for name, value in attrs:
                attributes.setdefault(name, value)
            if source := attributes.get("src"):
                source = source.strip()
                self.sources.append(source)
                self.integrity[source] = attributes.get("integrity")


def _offline_page_scripts(html: str, expected_order: list[str]) -> bool:
    parser = _ScriptSources()
    parser.feed(html)
    parser.close()
    if "cdn.jsdelivr.net" in html.casefold():
        return False
    for source in parser.sources:
        normalized = source.replace("\\", "/").replace("\t", "").replace("\r", "").replace("\n", "")
        parsed = urlsplit(normalized)
        if parsed.scheme or parsed.netloc or normalized.startswith("//"):
            return False
    local_scripts = [source for source in parser.sources if source in expected_order]
    return (
        local_scripts == expected_order
        and parser.integrity.get("/static/vendor/alpine.min.js") == VENDOR["alpine.min.js"][1]
    )


def _no_color_key_conflict(root: Path) -> bool:
    for name in ("companion.css", "companion.js", "pet-art.css", "pet-art.js", "pet-animator.js", "settings.css"):
        path = root / "static" / name
        if path.is_file() and "#ff0000" in path.read_text(encoding="utf-8").casefold():
            return False
    return True


def check(root: Path = ROOT) -> bool:
    passed = True

    def report(ok: bool, item: str, failure: str) -> None:
        nonlocal passed
        if ok:
            print(f"PASS {item}")
        else:
            print(f"FAIL {item} - {failure}")
            passed = False

    for filename, (_, integrity) in VENDOR.items():
        relative = Path("static", "vendor", filename)
        try:
            valid = _matches_integrity((root / relative).read_bytes(), integrity)
        except OSError:
            valid = False
        report(valid, relative.as_posix(), "missing, empty, or SHA-384 mismatch (run --fetch-vendor)")

    for source in dict.fromkeys(_SETTINGS_SCRIPT_ORDER + _COMPANION_SCRIPT_ORDER):
        if not source.startswith("/static/vendor/"):
            relative = source.lstrip("/")
            report((root / relative).is_file(), relative, "missing local script")

    try:
        settings_ok = _offline_page_scripts((root / "static" / "index.html").read_text(encoding="utf-8"), _SETTINGS_SCRIPT_ORDER)
    except (OSError, ValueError):
        settings_ok = False
    report(settings_ok, "static/index.html", "expected local pet-art.js, pet-animator.js, settings.js, and pinned Alpine.js in order")

    try:
        companion_ok = _offline_page_scripts((root / "static" / "companion.html").read_text(encoding="utf-8"), _COMPANION_SCRIPT_ORDER)
    except (OSError, ValueError):
        companion_ok = False
    report(companion_ok, "static/companion.html", "expected local pet-art.js, pet-animator.js, companion.js, and pinned Alpine.js in order")

    report(_no_color_key_conflict(root), "static/#FF0000 guard", "found forbidden #FF0000 in static assets")

    spec_path = root / "deskpet.spec"
    try:
        spec = spec_path.read_text(encoding="utf-8")
        compile(spec, str(spec_path), "exec")
        valid_spec = "console=False" in spec and "BUNDLE(" in spec
    except (OSError, ValueError, SyntaxError):
        valid_spec = False
    report(valid_spec, "deskpet.spec", "expected a valid windowed EXE and macOS BUNDLE")

    try:
        config = ElementTree.parse(root / WINDOWS_CONFIG).getroot()
        remote_sources = config.find("runtime/loadFromRemoteSources")
        valid_config = (
            config.tag == "configuration"
            and remote_sources is not None
            and remote_sources.get("enabled") == "true"
        )
    except (OSError, ElementTree.ParseError):
        valid_config = False
    report(valid_config, WINDOWS_CONFIG.as_posix(), 'expected loadFromRemoteSources with enabled="true"')

    for package, module in (("pywebview", "webview"), ("PyInstaller", "PyInstaller")):
        report(importlib.util.find_spec(module) is not None, package, "install requirements-dev.txt with this interpreter")

    return passed


def fetch_vendor(root: Path = ROOT) -> None:
    import httpx

    assets: dict[str, bytes] = {}
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        for filename, (url, integrity) in VENDOR.items():
            response = client.get(url)
            response.raise_for_status()
            if not _matches_integrity(response.content, integrity):
                raise ValueError(f"SHA-384 mismatch for {filename}")
            assets[filename] = response.content

    directory = root / "static" / "vendor"
    directory.mkdir(parents=True, exist_ok=True)
    for filename, content in assets.items():
        path = directory / filename
        path.write_bytes(content)
        print(f"PASS {path.relative_to(root).as_posix()} (SHA-384 verified)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check or build the DeskPet desktop app")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="run preflight checks only")
    modes.add_argument("--fetch-vendor", action="store_true", help="refresh the pinned offline JavaScript files")
    args = parser.parse_args(argv)

    if args.fetch_vendor:
        import httpx

        try:
            fetch_vendor(ROOT)
        except (httpx.HTTPError, OSError, ValueError) as exc:
            print(f"FAIL vendor download - {exc}", file=sys.stderr)
            return 1
        return 0

    if not check(ROOT):
        return 1
    if args.check:
        return 0

    result = subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm", "deskpet.spec"], cwd=ROOT, check=False,
    )
    if result.returncode:
        return result.returncode
    artifact = {
        "darwin": Path("dist", "DeskPet.app"),
        "win32": Path("dist", "DeskPet", "DeskPet.exe"),
    }.get(sys.platform, Path("dist", "DeskPet", "DeskPet"))
    if sys.platform == "win32":
        shutil.copyfile(ROOT / WINDOWS_CONFIG, (ROOT / artifact).with_name(WINDOWS_CONFIG.name))
    print(ROOT / artifact)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
