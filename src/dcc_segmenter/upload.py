"""Copy processed games to cloud storage (Google Drive or anything else) with rclone.

Set `upload = "REMOTE:FOLDER"` in a config's [settings], where REMOTE is a
remote you set up once with `rclone config` (e.g. a Google Drive remote named
"gdrive"). Each sheet's results go to REMOTE:FOLDER/<game folder>/sheet<N>/:
the clips, throws.csv and review.jpg (and game.mp4 if upload_video is on;
it's normally skipped because the full game is already on YouTube).

The upload mirrors those files (`rclone sync` with filters), so a re-analysed
game replaces its old clips on the remote. A successful upload writes
upload.json in the sheet folder; sheets without one, or analysed again since,
are retried on the next run.

For Google Drive remotes the marker also keeps a browser link to the sheet's
Drive folder, which the web app shows on each game.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import shutil
import subprocess
from pathlib import Path

from . import config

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


def _remote_types() -> dict[str, str]:
    """{"gdrive": "drive", ...} from `rclone listremotes --long`."""
    try:
        r = subprocess.run([RCLONE, "listremotes", "--long"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    types = {}
    for line in r.stdout.splitlines():
        name, _, kind = line.partition(":")
        if kind.strip():
            types[name.strip()] = kind.split()[0]
    return types


def web_link(remote_path: str) -> str:
    """Browser link to a Google Drive folder ("gdrive:DCC Clips/x"), or "" if
    the remote isn't Google Drive, the folder doesn't exist or rclone fails."""
    remote, _, path = remote_path.partition(":")
    if not shutil.which(RCLONE) or _remote_types().get(remote) != "drive":
        return ""
    # Drive gives no ID for the folder rclone is pointed at, so list its
    # parent and take the ID from the folder's entry there.
    parent, _, name = path.strip("/").rpartition("/")
    if not name:
        return ""
    try:
        r = subprocess.run([RCLONE, "lsjson", "--dirs-only", f"{remote}:{parent}"],
                           capture_output=True, text=True, timeout=60)
        if r.returncode:
            err = (r.stderr.strip().splitlines() or ["unknown error"])[-1]
            log.warning("no Drive link for %s: %s", remote_path, err)
            return ""
        folder_id = next((e.get("ID", "") for e in json.loads(r.stdout) if e.get("Name") == name), "")
    except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired) as e:
        log.warning("no Drive link for %s: %s", remote_path, e)
        return ""
    if not folder_id:
        log.warning("no Drive link for %s: folder not found", remote_path)
    return f"https://drive.google.com/drive/folders/{folder_id}" if folder_id else ""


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
    log.info("  uploading %s -> %s", sheet_dir, dest)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=4 * 3600)
    except subprocess.TimeoutExpired:
        log.error("  upload to %s timed out", dest)
        return False
    if r.returncode:
        err = (r.stderr.strip().splitlines() or ["unknown error"])[-1]
        log.error("  upload to %s failed: %s", dest, err)
        return False
    n = len(list((sheet_dir / "clips").glob("*.mp4"))) if (sheet_dir / "clips").exists() else 0
    (sheet_dir / MARKER).write_text(json.dumps({
        "remote": dest, "clips": n, "link": web_link(dest),
        "time": dt.datetime.now().timestamp(),
        "at": dt.datetime.now().isoformat(timespec="seconds")}, indent=1))
    log.info("  uploaded %d clips to %s", n, dest)
    return True


def add_missing_links(output_dir: Path) -> int:
    """Add Drive links to markers written before links were kept (or when the
    lookup failed). Returns how many were added."""
    added = 0
    for d in processed_sheets(output_dir):
        marker = d / MARKER
        info = status(d)
        if not info or info.get("link"):
            continue
        link = web_link(info["remote"])
        if link:
            marker.write_text(json.dumps({**info, "link": link}, indent=1))
            added += 1
    return added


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
