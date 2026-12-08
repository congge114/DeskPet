from __future__ import annotations

import re

APP_NAME = "DeskPet"
APP_VERSION = "1.2.0"
GITHUB_REPO = "congge114/DeskPet"
GITHUB_RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_WEB = f"https://github.com/{GITHUB_REPO}/releases/latest"

_SEMVER = re.compile(
    r"[vV]?(?P<version>(?P<major>0|[1-9][0-9]*)\.(?P<minor>0|[1-9][0-9]*)"
    r"\.(?P<patch>0|[1-9][0-9]*)(?:-(?P<pre>[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?)"
)


def normalize_version(raw) -> str | None:
    match = _SEMVER.fullmatch(raw.strip()) if isinstance(raw, str) else None
    if match is None:
        return None
    for identifier in (match["pre"] or "").split("."):
        if identifier.isdigit() and len(identifier) > 1 and identifier.startswith("0"):
            return None
    return match["version"]


def parse_version(raw):
    version = normalize_version(raw)
    if version is None:
        return None
    match = _SEMVER.fullmatch(version)
    # Comparing by length first also supports integers beyond Python's conversion limit.
    core = tuple((len(match[key]), match[key]) for key in ("major", "minor", "patch"))
    pre = match["pre"]
    identifiers = tuple(
        (0, len(part), part) if part.isdigit() else (1, 0, part)
        for part in pre.split(".")
    ) if pre else ()
    return core, pre is None, identifiers


def is_newer_version(candidate, current=APP_VERSION) -> bool:
    candidate_key, current_key = parse_version(candidate), parse_version(current)
    return candidate_key is not None and current_key is not None and candidate_key > current_key
