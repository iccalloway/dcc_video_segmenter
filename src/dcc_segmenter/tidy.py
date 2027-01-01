"""Free disk space: remove the full videos and clips that the video store makes
unnecessary.

With `keep_days` in a config's [settings] (next to `video_store`), a game's video
goes once it has been in the store that long and its throws haven't changed
since, and a clip once it hasn't been used for that long. Both come back when
they're needed (videostore.at_hand, clips.at_hand). Everything else, such as
throws.csv, corrections and what the throws did, stays.

Right before anything is removed, the stored copy is checked again: its size,
and that it opens and is as long as the game.
"""
from __future__ import annotations

import logging
import subprocess
import time
from contextlib import nullcontext
from pathlib import Path
from typing import Callable, ContextManager

from . import clips, config, pipeline, upload, videostore

log = logging.getLogger(__name__)


def removable(d: Path, settings: config.Settings, now: float | None = None) -> list[Path]:
    """The files of a processed sheet that can go, if the stored copy is fine."""
    info = videostore.stored(d)
    if not (settings.video_store and settings.keep_days > 0) or not info or not videostore.up_to_date(d):
        return []
    if settings.upload and upload.status(d) is None:     # its clips still have to go to Drive
        return []
    before = (now or time.time()) - settings.keep_days * 86400
    old = lambda f: f.exists() and f.stat().st_mtime < before
    if not old(d / "throws.csv") or info.get("time", time.time()) > before:
        return []
    video = d / videostore.VIDEO
    return [*([video] if video.exists() else []),
            *(f for name in sorted(clips.windows(d)) if old(f := d / "clips" / name))]


def tidy(d: Path, settings: config.Settings, dry_run=False) -> int:
    """Remove what can go of one sheet. Returns the bytes freed (or that would be)."""
    files = removable(d, settings)
    size = sum(f.stat().st_size for f in files)
    name = f"{d.parent.name}/{d.name}"
    if not files or dry_run:
        if files:
            video = videostore.VIDEO in {f.name for f in files}
            log.info("  %s: would remove %s%d clips, %s", name, "the full video and " if video else "",
                     len(files) - video, _gb(size))
        return size
    try:
        videostore.verify(d)
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as e:
        why = "it took too long" if isinstance(e, subprocess.TimeoutExpired) else e    # its text has the address
        log.error("  %s: nothing removed, as the stored video couldn't be checked: %s", name, why)
        return 0
    if (d / videostore.VIDEO).exists():
        pipeline.board_cards(d)                          # kept from now on; slow without the video
    with videostore.unused(d) as free:
        if not free:
            log.info("  %s: in use, so left for next time", name)
            return 0
        with clips.changing(d):
            files = removable(d, settings)               # that took a while
            size = sum(f.stat().st_size for f in files)
            for f in files:
                f.unlink()
    log.info("  %s: freed %s", name, _gb(size))
    return size


def tidy_all(settings: config.Settings, only: str | None = None, dry_run=False,
             hold: Callable[[Path], ContextManager] = lambda d: nullcontext(True)) -> int:
    """Tidy every sheet. hold(d) gives whether the sheet is free, and keeps it so."""
    if not (settings.video_store and settings.keep_days > 0):
        return 0
    freed = 0
    for d in upload.processed_sheets(settings.output_dir):
        if only and only.lower() not in d.parent.name.lower():
            continue
        try:
            with hold(d) as free:
                freed += tidy(d, settings, dry_run) if free else 0
        except Exception:  # noqa: BLE001  (one game shouldn't keep the others)
            log.exception("  cleaning up %s failed", d)
    log.info("clean-up: %s %s", "would free" if dry_run else "freed", _gb(freed))
    return freed


def _gb(n: int) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e8 else f"{n / 1e6:.0f} MB"
