"""Keep the full game videos in cloud file storage, such as Cloudflare R2.

Set `video_store = "REMOTE:BUCKET"` in a config's [settings], where REMOTE is an
S3-type remote set up with `rclone config`. Each game.mp4 is copied to
REMOTE:BUCKET/<game folder>/sheet<N>/game.mp4 once its game is processed, and
video.json in the sheet folder records the copy. From then on the web app plays
it from there, through `link()`, a private address that stops working after
LINK_HOURS.

The file on disk stays until tidy.py removes it, if `keep_days` is set. Work that
has to read it runs inside `with at_hand(sheet_dir):`.

backup.py keeps the results and corrections in the same bucket.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import logging
import re
import shutil
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from functools import partial
from pathlib import Path

from . import config, progress, stopping

log = logging.getLogger(__name__)
VIDEO = "game.mp4"
MARKER = "video.json"
RCLONE = "rclone"
LINK_HOURS = 12                     # a link is handed out for the first half of this
QUICK = ["--contimeout", "10s", "--timeout", "15s", "--retries", "1", "--low-level-retries", "2"]
_links: dict[str, tuple[float, str]] = {}
_unreachable = 0.0                  # when the store last didn't answer
_lock = threading.Lock()
_storing = threading.Lock()


class StoreError(OSError):
    """The video store couldn't be used. The message has no addresses in it."""


def rclone(*args: str, timeout: float, run=stopping.run, missing_ok=False) -> str:
    """Its output. missing_ok: "" for a folder that isn't there."""
    if not shutil.which(RCLONE):
        raise StoreError("rclone not found (macOS: brew install rclone)")
    try:
        r = run([RCLONE, *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise StoreError("the video store took too long to answer") from None
    if r.returncode == 3 and missing_ok:                 # directory not found
        return ""
    if r.returncode:
        err = (r.stderr.strip().splitlines() or ["unknown error"])[-1]
        raise StoreError(_without_addresses(err))
    return r.stdout


def _copy(source: str, dest: str, said: Path):
    """Copy a video to or from the store, following how far it is through what
    rclone writes to the file `said`."""
    if not progress.wanted():
        rclone("copyto", source, dest, timeout=6 * 3600)
        return

    def lines():
        try:
            with open(said, "rb") as f:
                f.seek(max(0, said.stat().st_size - 20_000))
                raw = f.read().splitlines()
        except OSError:
            return
        for line in reversed(raw):
            try:
                yield json.loads(line)
            except ValueError:                           # the first may be cut off, the last still being written
                continue

    def follow():
        for x in lines():
            if stats := x.get("stats"):
                progress.at(stats.get("bytes", 0) / max(1, stats.get("totalBytes", 0)))
                return
    try:
        rclone("copyto", source, dest, "--log-file", str(said), "--use-json-log", "--stats", "2s",
               "--stats-log-level", "NOTICE", timeout=6 * 3600, run=partial(stopping.run, meanwhile=follow))
    except StoreError as e:
        why = next((x["msg"] for x in lines() if x.get("level") in ("error", "critical") and x.get("msg")), str(e))
        raise StoreError(_without_addresses(why)) from None


def _without_addresses(text: str) -> str:
    return re.sub(r"https?://[^\s\"]+", "<address>", text)           # they can hold keys


def _local(sheet_dir: Path) -> list[int] | None:
    try:
        s = (sheet_dir / VIDEO).stat()
    except OSError:
        return None
    return [s.st_size, s.st_mtime_ns]


def stored(sheet_dir: str | Path) -> dict | None:
    """video.json, if the store has this sheet's video."""
    try:
        d = json.loads((Path(sheet_dir) / MARKER).read_text())
        return d if d["remote"] and d["bytes"] else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def processed_sheets(output_dir: str | Path) -> list[Path]:
    return sorted(f.parent for f in Path(output_dir).glob("*/sheet*/throws.csv"))


def available(sheet_dir: str | Path) -> bool:
    """The full video is on disk or in the store."""
    return (Path(sheet_dir) / VIDEO).exists() or stored(sheet_dir) is not None


def up_to_date(sheet_dir: str | Path) -> bool:
    """The store has the video that's on disk, or the only copy."""
    info, here = stored(sheet_dir), _local(Path(sheet_dir))
    return info is not None and here in (None, info.get("local"), info.get("fetched"))


# ------------------------------------------------------------------ to the store
def _index_first(video: Path, dest: Path):
    """Copy a video with its index at the front, so that a browser can start
    and jump without reading the end of the file first. Picture and sound are
    copied as they are."""
    try:
        stopping.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-map", "0:v", "-map", "0:a?",
                      "-c", "copy", "-movflags", "+faststart", str(dest)],
                     check=True, capture_output=True, text=True, timeout=1800)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
        raise StoreError(f"couldn't prepare the video ({type(e).__name__})") from None


def store(sheet_dir: str | Path, settings: config.Settings) -> bool:
    """Copy one sheet's video to the store and check it arrived. True if it's there."""
    sheet_dir = Path(sheet_dir)
    if not settings.video_store:
        return False
    with _one_at_a_time():
        return _store(sheet_dir, settings)


@contextmanager
def _one_at_a_time():
    while not _storing.acquire(timeout=0.5):
        stopping.check()
    try:
        yield
    finally:
        _storing.release()


def _store(sheet_dir: Path, settings: config.Settings) -> bool:
    if up_to_date(sheet_dir):
        return True
    here = _local(sheet_dir)
    if here is None:
        return False
    progress.stage(progress.STORE)
    for f in sheet_dir.glob(".store-*"):                 # left by a run that was cut off
        if time.time() - f.stat().st_mtime > 6 * 3600:
            shutil.rmtree(f, ignore_errors=True)
    rel = sheet_dir.resolve().relative_to(Path(settings.output_dir).resolve())
    remote = f"{settings.video_store.rstrip('/')}/{rel.as_posix()}/{VIDEO}"
    try:
        with tempfile.TemporaryDirectory(prefix=".store-", dir=sheet_dir) as tmp:
            ready = Path(tmp) / VIDEO
            _index_first(sheet_dir / VIDEO, ready)
            size, long = ready.stat().st_size, seconds(ready)
            if abs(long - seconds(sheet_dir / VIDEO)) > 1:
                raise StoreError("couldn't prepare the video (part of it was lost)")
            log.info("  copying the full video to %s", remote)
            _copy(str(ready), remote, Path(tmp) / "log")
        there = json.loads(rclone("lsjson", "--stat", remote, *QUICK, timeout=60))["Size"]
        if there != size:
            raise StoreError(f"{there} of {size} bytes arrived")
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as e:
        log.error("  copying the video to %s failed: %s", remote, e)
        return False
    _write_marker(sheet_dir, {"remote": remote, "bytes": size, "seconds": long, "local": here,
                              "time": time.time(), "at": dt.datetime.now().isoformat(timespec="seconds")})
    log.info("  the full video is in %s", remote)
    return True


def _write_marker(sheet_dir: Path, info: dict):
    tmp = sheet_dir / (MARKER + ".tmp")
    tmp.write_text(json.dumps(info, indent=1))
    tmp.replace(sheet_dir / MARKER)


def store_pending(settings: config.Settings, only: str | None = None, dry_run=False) -> int:
    """Store the video of every processed sheet that isn't stored yet. Returns
    the number that failed."""
    if not settings.video_store:
        return 0
    todo = [d for d in processed_sheets(settings.output_dir)
            if (d / VIDEO).exists() and not up_to_date(d) and (not only or only.lower() in d.parent.name.lower())]
    if not todo:
        log.info("videos: nothing new for %s", settings.video_store)
    failed = 0
    for d in todo:
        if dry_run:
            log.info("  would copy %s to %s", d / VIDEO, settings.video_store)
        elif not store(d, settings):
            failed += 1
    return failed


# ------------------------------------------------------------------ from the store
def link(sheet_dir: str | Path) -> str:
    """A private address that plays a stored video for at least LINK_HOURS / 2.
    Anyone who has it can watch, so it's only for people who are signed in, and
    never for a log."""
    info = stored(sheet_dir)
    if info is None:
        raise StoreError("the video isn't in the store")
    remote = info["remote"]
    with _lock:
        until, url = _links.get(remote, (0.0, ""))
    if time.time() < until:
        return url
    made = time.time()
    # not through stopping.run: this answers a page, and isn't part of any job
    url = rclone("link", remote, "--expire", f"{LINK_HOURS}h", *QUICK, timeout=40, run=subprocess.run).strip()
    if not url.startswith("https://"):
        raise StoreError("the video store gave no link")
    with _lock:
        _links[remote] = (made + LINK_HOURS * 1800, url)
    return url


def play_link(sheet_dir: str | Path) -> str | None:
    """`link`, if the video should be played from the store: always when it's
    there, so that it doesn't go through this server, unless it can't be reached
    and there's a copy here. None to play that one."""
    global _unreachable
    here = (Path(sheet_dir) / VIDEO).exists()
    if stored(sheet_dir) is None or (here and not up_to_date(sheet_dir)):
        return None
    if here and time.time() - _unreachable < 60:         # don't keep every request waiting for it
        return None
    try:
        return link(sheet_dir)
    except StoreError as e:
        _unreachable = time.time()
        if not here:
            raise
        log.warning("playing %s from the disk, as the video store can't be used: %s", sheet_dir, e)
        return None


# Who is using a game's video is kept with a file lock, which also holds between
# the web app and the hourly runs, and ends with the program that had it.
@contextmanager
def _flock(sheet_dir: Path):
    with open(sheet_dir / ".video.lock", "a") as f:
        yield f


def _try_alone(f) -> bool:
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


@contextmanager
def unused(sheet_dir: str | Path):
    """Keeps the video from being used meanwhile; gives False if it's in use."""
    with _flock(Path(sheet_dir)) as f:
        yield _try_alone(f)


@contextmanager
def at_hand(sheet_dir: str | Path):
    """Have the video on disk meanwhile. One that only the store has is fetched,
    and removed again at the end. Does nothing if there's no copy anywhere."""
    sheet_dir = Path(sheet_dir)
    if not sheet_dir.is_dir():                           # a new game
        yield
        return
    video = sheet_dir / VIDEO
    with _flock(sheet_dir) as f:
        while True:
            fcntl.flock(f, fcntl.LOCK_SH)
            if video.exists() or stored(sheet_dir) is None:
                break
            fcntl.flock(f, fcntl.LOCK_UN)
            fcntl.flock(f, fcntl.LOCK_EX)
            if not video.exists():
                _fetch(sheet_dir)
        try:
            yield
        finally:
            info = stored(sheet_dir)
            if info and info.get("fetched") and _local(sheet_dir) == info["fetched"] and _try_alone(f):
                video.unlink(missing_ok=True)


def _fetch(sheet_dir: Path):
    info, part = stored(sheet_dir), sheet_dir / "game.part.mp4"
    try:
        log.info("  fetching the full video from %s", info["remote"])
        progress.stage(progress.DOWNLOAD)
        _copy(info["remote"], str(part), sheet_dir / "game.part.mp4.log")
        if (got := part.stat().st_size) != info["bytes"]:
            raise StoreError(f"only {got} of {info['bytes']} bytes of the video arrived")
        part.rename(sheet_dir / VIDEO)
        _write_marker(sheet_dir, {**info, "fetched": _local(sheet_dir)})
    finally:
        for f in sheet_dir.glob("game.part.mp4*"):
            f.unlink()


def verify(sheet_dir: str | Path):
    """Raises StoreError unless the stored video is there, whole, and opens."""
    info = stored(sheet_dir)
    if info is None:
        raise StoreError("the video isn't in the store")
    size = json.loads(rclone("lsjson", "--stat", info["remote"], *QUICK, timeout=60))["Size"]
    if size != info["bytes"]:
        raise StoreError(f"it has {size} bytes instead of {info['bytes']}")
    long = seconds(link(sheet_dir))
    if not info.get("seconds") or abs(long - info["seconds"]) > 1:
        raise StoreError("it isn't as long as the game")


def seconds(video: str | Path) -> float:
    """Length of a video file, or of one at a private address."""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       capture_output=True, text=True, timeout=60)
    try:
        return float(r.stdout)
    except ValueError:
        raise StoreError("the video can't be opened") from None
