from __future__ import annotations

import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
import time

WINDOWS_TRANSIENT_REPLACE_WINERRORS = frozenset({5, 32, 33})
WINDOWS_REPLACE_RETRY_DELAYS: tuple[float, ...] = (0.03, 0.08, 0.16)


def _is_windows_transient_replace_error(exc: OSError) -> bool:
    return (
        sys.platform == "win32"
        and getattr(exc, "winerror", None) in WINDOWS_TRANSIENT_REPLACE_WINERRORS
    )


def atomic_replace(
    src: Path | str,
    dst: Path | str,
    *,
    retry_delays: tuple[float, ...] = WINDOWS_REPLACE_RETRY_DELAYS,
) -> None:
    """Atomically replace dst with src, retrying only on Windows transient sharing/access errors."""
    attempts = len(retry_delays) + 1
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except OSError as exc:
            if attempt >= len(retry_delays) or not _is_windows_transient_replace_error(exc):
                raise
            time.sleep(retry_delays[attempt])


def atomic_write_text(
    path: Path,
    content: str,
    *,
    encoding: str = "utf-8",
    retry_delays: tuple[float, ...] = WINDOWS_REPLACE_RETRY_DELAYS,
) -> None:
    """Write text to a sibling temp file, fsync, and atomically replace target path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with NamedTemporaryFile(mode="w", encoding=encoding, dir=path.parent, delete=False) as tmp:
            tmp_path = Path(tmp.name)
            tmp.write(content)
            tmp.flush()
            os.fsync(tmp.fileno())
        atomic_replace(tmp_path, path, retry_delays=retry_delays)
        tmp_path = None
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
