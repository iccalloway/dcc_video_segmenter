"""Copy processed games to cloud storage (Google Drive or anything else) with rclone.

Set `upload = "REMOTE:FOLDER"` in a config's [settings], where REMOTE is a
remote you set up once with `rclone config` (e.g. a Google Drive remote named
"gdrive"). Each sheet's results go to REMOTE:FOLDER/<game folder>/sheet<N>/:
the clips, throws.csv and review.jpg (and game.mp4 if upload_video is on;
it's large, and has a place of its own with video_store: see videostore.py).

The upload mirrors those files (`rclone sync` with filters), so a re-analysed
game replaces its old clips on the remote. A successful upload writes
upload.json in the sheet folder; sheets without one, or analysed again since,
are retried on the next run.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import shutil
import subprocess
from contextlib import nullcontext
from pathlib import Path

from . import clips, config, stopping, videostore

log = logging.getLogger(__name__)
MARKER = "upload.json"
RCLONE = "rclone"


def files_filter(with_video: bool) -> list[str]:
    rules = ["+ /clips/*.mp4", "+ /throws.csv", "+ /review.jpg"]
    if with_video:
        rules.append("+ /game.mp4")
    rules.append("- **")
    return [arg for r in rules for arg in ("--filter", r)]


def destination(sheet_dir: Path, settings: config.Settings) -> str:
    rel = Path(sheet_dir).resolve().relative_to(Path(settings.output_dir).resolve())
    return f"{settings.upload.rstrip('/')}/{rel.as_posix()}"


def status(sheet_dir: Path) -> dict | None:
    """upload.json contents if this sheet was uploaded after its last analysis."""
    marker = Path(sheet_dir) / MARKER
    throws = Path(sheet_dir) / "throws.csv"
    if not marker.exists():
        return None
    try:
        info = json.loads(marker.read_text())
    except ValueError:
        return None
    if throws.exists() and throws.stat().st_mtime > info.get("time", 0):
        return None                                  # analysed again since
    return info


def upload_sheet(sheet_dir: Path, settings: config.Settings) -> bool:
    """Mirror one sheet's results to the remote. True on success."""
    sheet_dir = Path(sheet_dir)
    if not settings.upload:
        return False
    if not shutil.which(RCLONE):
        log.error("  upload skipped: rclone not found (macOS: brew install rclone)")
        return False
    dest = destination(sheet_dir, settings)
    cmd = [RCLONE, "sync", str(sheet_dir), dest, *files_filter(settings.upload_video)]
    try:
        # sync also deletes there what isn't here, and the clean-up may have removed some
        with videostore.at_hand(sheet_dir) if settings.upload_video else nullcontext():
            if settings.video_store:
                clips.all_at_hand(sheet_dir)
            log.info("  uploading %s -> %s", sheet_dir, dest)
            r = stopping.run(cmd, capture_output=True, text=True, timeout=4 * 3600)
    except OSError as e:
        log.error("  upload to %s failed: %s", dest, e)
        return False
    except subprocess.TimeoutExpired:
        log.error("  upload to %s timed out", dest)
        return False
    if r.returncode:
        err = (r.stderr.strip().splitlines() or ["unknown error"])[-1]
        log.error("  upload to %s failed: %s", dest, err)
        return False
    n = len(list((sheet_dir / "clips").glob("*.mp4"))) if (sheet_dir / "clips").exists() else 0
    (sheet_dir / MARKER).write_text(json.dumps({
        "remote": dest, "clips": n,
        "time": dt.datetime.now().timestamp(),
        "at": dt.datetime.now().isoformat(timespec="seconds")}, indent=1))
    log.info("  uploaded %d clips to %s", n, dest)
    return True


def processed_sheets(output_dir: Path) -> list[Path]:
    return sorted(p.parent for p in Path(output_dir).glob("*/sheet*/throws.csv"))


def upload_pending(settings: config.Settings, only: str | None = None,
                   force=False, dry_run=False) -> int:
    """Upload every processed sheet not yet uploaded (all of them with force).
    only: just game folders containing this text. Returns the number that failed."""
    if not settings.upload:
        return 0
    todo = [d for d in processed_sheets(settings.output_dir)
            if (not only or only.lower() in d.parent.name.lower())
            and (force or status(d) is None)]
    if not todo:
        log.info("uploads: nothing new for %s", settings.upload)
        return 0
    failed = 0
    for d in todo:
        if dry_run:
            log.info("  would upload %s -> %s", d, destination(d, settings))
        elif not upload_sheet(d, settings):
            failed += 1
    return failed
