"""Fetch finished games from the club's YouTube replays and analyse them.

The club streams each sheet for a whole session (several draws) as one
YouTube live video titled "Sheet N" and keeps it public afterwards. For each
game in the config whose window has ended and that has no throws.csv yet:
  1. find the "Sheet N" stream covering the draw time;
  2. once it is a replay, download only the game's section (720p HLS);
  3. analyse it (pipeline.analyse) into <output_dir>/<date>_<time>_<name>/sheet<N>/.
Games not ready yet are retried on the next run; after max_age_days they are
marked GAVE_UP.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import subprocess
import sys
from pathlib import Path

from . import backup, config, pipeline, progress, stopping, tidy, videostore
from .eval.labels import file_for as labels_file

log = logging.getLogger(__name__)

FORMAT = "232/230/136/bv*[height<=720]"   # 720p HLS is fast to cut; fallbacks
YTDLP = [sys.executable, "-m", "yt_dlp", "--no-warnings"]
BYTES_PER_S = 118_000                    # of a replay, more or less (109 to 149 thousand so far)
MAX_REFUSED = 4                          # failed stream lookups in a row before giving up


# ---------------------------------------------------------------- streams
def stream_list(channel: str) -> list[tuple[str, int, str]]:
    """[(video id, sheet, live status)] of the channel's streams, newest first."""
    out = stopping.run([*YTDLP, "--flat-playlist", "--playlist-end", "150", "--print",
                          "%(id)s\t%(live_status)s\t%(title)s", channel],
                         capture_output=True, text=True, timeout=300).stdout
    res = []
    for line in out.splitlines():
        vid, status, title = (line.split("\t") + ["", ""])[:3]
        m = re.match(r"\s*sheet\s*(\d+)\b", title, re.I)
        if m:
            res.append((vid, int(m.group(1)), status))
    return res


def stream_info(vid: str, cache: dict) -> dict | None:
    """{'start': epoch, 'duration': s, 'status': ...}; cached once it's a replay."""
    if vid in cache and cache[vid].get("status") == "was_live":
        return cache[vid]
    out = stopping.run([*YTDLP, "--print", "%(release_timestamp)s\t%(duration)s\t%(live_status)s",
                          f"https://www.youtube.com/watch?v={vid}"],
                         capture_output=True, text=True, timeout=120).stdout.strip()
    try:
        start, dur, status = out.splitlines()[-1].split("\t")
        info = {"start": int(start), "status": status,
                "duration": float(dur) if dur not in ("NA", "None") else None}
    except (ValueError, IndexError):
        return None
    cache[vid] = info
    return info


def stream_layout(vid: str, info: dict, at: float) -> str:
    """'single' or 'all'. The club sometimes titles an all-sheets mosaic
    stream "Sheet N"; its frames have dark bars at 1/4, 1/2 and 3/4 width,
    while a single-sheet frame has bright ice (the overhead cams) mid-frame."""
    if info.get("layout"):
        return info["layout"]
    import numpy as np
    try:
        hls = stopping.run([*YTDLP, "-g", "-f", FORMAT, f"https://www.youtube.com/watch?v={vid}"],
                             capture_output=True, text=True, timeout=120).stdout.split()[0]
        raw = stopping.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", f"{max(0, at):.0f}",
                              "-i", hls, "-frames:v", "1", "-vf", "scale=320:180", "-f", "rawvideo",
                              "-pix_fmt", "gray", "-"], capture_output=True, timeout=120).stdout
        g = np.frombuffer(raw, np.uint8).reshape(180, 320).astype(float)
    except stopping.Stopped:
        raise
    except Exception:  # noqa: BLE001  (network hiccup: decide on a later run)
        return "unknown"
    bars = [g[:, int(320 * f) - 2:int(320 * f) + 2].mean() for f in (0.25, 0.5, 0.75)]
    info["layout"] = "all" if max(bars) < 70 else "single"
    return info["layout"]


def find_replay(streams, cache, sheet: int, t0: float, t1: float):
    """Best single-sheet replay for `sheet` covering [t0, t1] (epoch s).
    Returns (vid, info) or (None, reason)."""
    best, reason = None, "no stream found for this sheet and time"
    for vid, s, _ in streams:
        if s != sheet:
            continue
        info = stream_info(vid, cache)
        if not info:
            continue
        if info["start"] > t0 + 600:          # started after the draw: too new
            continue
        if info["start"] < t0 - 18 * 3600:    # far older than the draw: stop looking
            break
        if info["status"] == "is_live":
            reason = "stream still live; replay not ready yet"
            continue
        if info["status"] != "was_live" or not info["duration"]:
            reason = f"stream status {info['status']}; replay not ready yet"
            continue
        cover = min(t1, info["start"] + info["duration"]) - max(t0, info["start"])
        if cover > 1800 and stream_layout(vid, info, t0 - info["start"] + 600) == "all":
            reason = "only an all-sheets mosaic stream covers this time"
            continue
        if cover > 1800 and (best is None or cover > best[0]):
            best = (cover, vid, info)
    return (best[1], best[2]) if best else (None, reason)


def _hms(s: float) -> str:
    s = max(0, int(s))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def download(vid: str, info: dict, t0: float, t1: float, dest: Path):
    a = max(0, t0 - info["start"])            # pre-roll may reach before the stream began
    b = min(t1, info["start"] + info["duration"]) - info["start"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part.mp4")
    log.info("  downloading %s %s-%s", vid, _hms(a), _hms(b))
    progress.stage(progress.DOWNLOAD)

    def follow():
        got = 0
        for f in dest.parent.glob(f"{dest.stem}.part*"):
            try:
                got += f.stat().st_size
            except OSError:                   # renamed just now
                pass
        progress.at(min(0.97, got / (BYTES_PER_S * max(1, b - a))))
    try:
        stopping.run([*YTDLP, "-q", "-f", FORMAT, "--download-sections", f"*{_hms(a)}-{_hms(b)}",
                      "--force-overwrites", "-o", str(tmp), f"https://www.youtube.com/watch?v={vid}"],
                     check=True, timeout=3 * 3600, meanwhile=follow)
    except stopping.Stopped:
        for f in dest.parent.glob(f"{dest.stem}.part*"):
            f.unlink()
        raise
    tmp.rename(dest)


def load_cache(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


def save_cache(path: Path, cache: dict):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, indent=1))
    tmp.replace(path)


def list_streams(channel: str, cache: dict, limit: int = 60, workers: int = 2, found=lambda: None) -> list[dict]:
    """The channel's recent "Sheet N" streams with start time and length:
    [{'id', 'sheet', 'start', 'duration', 'status', 'layout'}], newest first.

    Every lookup is a program of some 70 MB, so only `workers` run at once, or a
    small server that has many to do can't answer anything else. After
    MAX_REFUSED failures in a row YouTube is refusing us, and the rest are left
    for next time. `found` is called after each new stream, to save the cache."""
    from concurrent.futures import ThreadPoolExecutor
    refused = 0

    def look_up(vid):
        nonlocal refused
        if cache.get(vid, {}).get("status") == "was_live":
            return cache[vid]
        if refused >= MAX_REFUSED:
            return None
        try:
            info = stream_info(vid, cache)
        except subprocess.TimeoutExpired:
            info = None
        refused = 0 if info else refused + 1
        if info:
            found()
        return info

    streams = stream_list(channel)[:limit]
    with ThreadPoolExecutor(workers) as ex:
        infos = list(ex.map(look_up, [vid for vid, _, _ in streams]))
    if refused >= MAX_REFUSED:
        log.warning("YouTube isn't answering stream lookups; trying the rest again later")
    return [{"id": vid, "sheet": sheet, **info} for (vid, sheet, _), info in zip(streams, infos) if info]


def process_game(g: config.Game, settings: config.Settings, streams, cache: dict,
                 dry_run=False, redo=False) -> bool:
    """Find, download and analyse one game's sheets. True if every sheet is done."""
    gdir = settings.output_dir / g.folder
    t0 = (g.start - dt.timedelta(minutes=g.preroll_min)).timestamp()
    t1 = g.end.timestamp()
    todo = g.sheets or sorted({s for _, s, _ in streams})
    log.info("%s: sheets %s", g.folder, todo)
    all_ok = True
    for sheet in todo:
        out = gdir / f"sheet{sheet}"
        if (out / "throws.csv").exists() and not redo:
            continue
        # match on the draw time itself (the pre-roll may precede the stream)
        vid, info = find_replay(streams, cache, sheet, g.start.timestamp(), t1)
        if vid is None:
            log.info("  sheet %s: %s", sheet, info)
            all_ok = False
            continue
        log.info("  sheet %s: replay https://youtu.be/%s (started %s)", sheet, vid,
                 f"{dt.datetime.fromtimestamp(info['start']):%m-%d %H:%M}")
        if dry_run:
            continue
        try:
            with videostore.at_hand(out):
                if not (out / "game.mp4").exists():
                    download(vid, info, t0, t1, out / "game.mp4")
                (out / "source.json").write_text(json.dumps(
                    {"video": vid, "name": g.name, "draw": g.start.isoformat(timespec="minutes"),
                     "sheet": sheet, "stones_per_end": g.stones_per_end,
                     "cut_start": max(t0, info["start"]), **info}, indent=1))
                pipeline.analyse(out / "game.mp4", out, g.stones_per_end, clips=settings.clips,
                                 labels=labels_file(settings.labels_dir, out))
            log.info("  sheet %s: done -> %s", sheet, out / "throws.csv")
            if settings.video_store:
                videostore.store(out, settings)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as e:
            log.error("  sheet %s: failed (%s)", sheet, e)
            all_ok = False
    if g.sheets is None and all_ok and not dry_run:
        (gdir / "DONE").touch()
    return all_ok


# ---------------------------------------------------------------- main
def process(config_path, dry_run=False, only: str | None = None, redo=False, now=None) -> int:
    """Process every finished, not-yet-done game in the config.
    only: process only games whose name contains this text.
    redo: re-analyse games that already have results (keeps downloaded video).
    Returns the number of games that failed or are not ready yet."""
    now = now or dt.datetime.now()
    settings, games = config.load(config_path, now)
    if settings.video_store and not dry_run:
        videostore.store_pending(settings)    # with earlier ones that failed
        tidy.tidy_all(settings)
    try:
        return _process(settings, games, now, dry_run, only, redo)
    finally:
        if settings.video_store and not dry_run:
            backup.back_up(settings)


def _process(settings: config.Settings, games: list[config.Game], now: dt.datetime, dry_run: bool,
             only: str | None, redo: bool) -> int:
    cache_path = settings.output_dir / "logs" / "stream_cache.json"
    due = []
    for g in games:
        if only and only.lower() not in g.name.lower():
            continue
        gdir = settings.output_dir / g.folder
        if now < g.end + dt.timedelta(minutes=settings.settle_min):
            log.info("%s: not finished yet (fetched after %s)", g.folder,
                     f"{g.end + dt.timedelta(minutes=settings.settle_min):%Y-%m-%d %H:%M}")
            continue
        if (gdir / "GAVE_UP").exists() and not redo:
            continue
        if g.sheets and not redo and all((gdir / f"sheet{s}" / "throws.csv").exists() for s in g.sheets):
            continue
        if g.sheets is None and (gdir / "DONE").exists() and not redo:
            continue
        if now - g.start > dt.timedelta(days=settings.max_age_days) and not redo:
            if not dry_run:
                gdir.mkdir(parents=True, exist_ok=True)
                (gdir / "GAVE_UP").write_text(f"no replay found within {settings.max_age_days} days\n")
            log.info("%s: giving up (older than %s days)", g.folder, settings.max_age_days)
            continue
        due.append(g)
    if not due:
        log.info("nothing to do")
        return 0
    streams = stream_list(settings.channel)
    cache = load_cache(cache_path)
    pending = 0
    try:
        for g in due:
            if not process_game(g, settings, streams, cache, dry_run=dry_run, redo=redo):
                pending += 1
    finally:
        if not dry_run:
            save_cache(cache_path, cache)
    return pending
