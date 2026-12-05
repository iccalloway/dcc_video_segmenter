"""Download finished games from the club's YouTube replays and segment them.

    python process_pending.py            # process everything due in schedule.toml
    python process_pending.py --dry-run  # show what is pending / where it would come from

Meant to run every hour (install_schedule.py sets that up). For each game in
schedule.toml whose draw window has ended and that has no throws.csv yet:
  1. find the "Sheet N" stream on the club channel covering the draw time
     (each sheet streams a whole session, several draws, as one video);
  2. once that stream has ended and become a replay, download only the
     draw's section (HLS, ~4 min per game);
  3. run extract_motion + segment -> games/<date>_<time>_<name>/sheet<N>/.
Games are retried each run until done, or given up after MAX_AGE_DAYS.
"""
import argparse, datetime as dt, json, re, subprocess, sys, tomllib
from pathlib import Path

from capture_game import analyse

ROOT = Path(__file__).resolve().parent
GAMES = ROOT / "games"
CACHE = GAMES / "logs" / "stream_cache.json"
CHANNEL_STREAMS = "https://www.youtube.com/@detroitcurlingclub/streams"
FORMAT = "232/230/136/bv*[height<=720]"   # 720p HLS is fast to cut; fallbacks
SETTLE_MIN = 15          # wait this long after the draw window before looking
PREROLL_MIN = 15         # start the cut this early: games often start before the draw time
MAX_AGE_DAYS = 21        # stop retrying a game after this
LEAGUE_LOOKBACK_DAYS = 14
DAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def log(msg):
    print(f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def slug(s):
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")


def games_from(cfg, now):
    """Yield dicts: name, start (datetime), duration_min, sheet, stones_per_end."""
    def common(e):
        return dict(duration_min=e.get("duration_min", 135),
                    preroll_min=e.get("preroll_min", PREROLL_MIN),
                    sheet=str(e.get("sheet", "all")),
                    stones_per_end=e.get("stones_per_end", 16))
    for d in cfg.get("draw", []):
        yield dict(name=d["name"], start=dt.datetime.fromisoformat(d["start"]), **common(d))
    for lg in cfg.get("league", []):  # weekly: recent occurrences
        h, m = map(int, lg["time"].split(":"))
        wd = DAYS[lg["weekday"][:3].lower()]
        for back in range(LEAGUE_LOOKBACK_DAYS + 1):
            day = (now - dt.timedelta(days=back)).date()
            if day.weekday() == wd:
                yield dict(name=lg["name"], start=dt.datetime.combine(day, dt.time(h, m)), **common(lg))


# ---------------------------------------------------------------- streams
def load_cache():
    try:
        return json.loads(CACHE.read_text())
    except (OSError, ValueError):
        return {}


def stream_list():
    """[(id, sheet, live_status)] newest first."""
    out = subprocess.run(["yt-dlp", "--flat-playlist", "--playlist-end", "150", "--print",
                          "%(id)s\t%(live_status)s\t%(title)s", CHANNEL_STREAMS],
                         capture_output=True, text=True, timeout=300).stdout
    res = []
    for line in out.splitlines():
        vid, status, title = (line.split("\t") + ["", ""])[:3]
        m = re.match(r"\s*sheet\s*(\d+)\b", title, re.I)
        if m:
            res.append((vid, int(m.group(1)), status))
    return res


def stream_info(vid, cache):
    """{'start': epoch, 'duration': s, 'status': ...}; cached once it's a replay."""
    if vid in cache and cache[vid].get("status") == "was_live":
        return cache[vid]
    out = subprocess.run(["yt-dlp", "--no-warnings", "--print",
                          "%(release_timestamp)s\t%(duration)s\t%(live_status)s",
                          f"https://www.youtube.com/watch?v={vid}"],
                         capture_output=True, text=True, timeout=120).stdout.strip()
    try:
        start, dur, status = out.splitlines()[-1].split("\t")
        info = {"start": int(start), "duration": float(dur) if dur not in ("NA", "None") else None,
                "status": status}
    except (ValueError, IndexError):
        return None
    cache[vid] = info
    return info


def stream_layout(vid, info, at):
    """'single' or 'all'. The club sometimes titles an all-sheets mosaic
    stream "Sheet N"; its frames have dark bars at 1/4, 1/2 and 3/4 width,
    while a single-sheet frame has bright ice (the overhead cams) mid-frame."""
    if info.get("layout"):
        return info["layout"]
    import numpy as np
    try:
        hls = subprocess.run(["yt-dlp", "-g", "-f", FORMAT, f"https://www.youtube.com/watch?v={vid}"],
                             capture_output=True, text=True, timeout=120).stdout.split()[0]
        raw = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", f"{max(0, at):.0f}",
                              "-i", hls, "-frames:v", "1", "-vf", "scale=320:180", "-f", "rawvideo",
                              "-pix_fmt", "gray", "-"], capture_output=True, timeout=120).stdout
        g = np.frombuffer(raw, np.uint8).reshape(180, 320).astype(float)
    except Exception:  # noqa: BLE001
        return "unknown"
    bars = [g[:, int(320 * f) - 2:int(320 * f) + 2].mean() for f in (0.25, 0.5, 0.75)]
    info["layout"] = "all" if max(bars) < 70 else "single"
    return info["layout"]


def find_replay(streams, cache, sheet, t0, t1):
    """Best stream for sheet covering [t0, t1] (epoch s).
    Returns (vid, info) or (None, reason)."""
    best, reason = None, "no stream found for this sheet/time"
    for vid, s, status in streams:
        if s != sheet:
            continue
        info = stream_info(vid, cache)
        if not info:
            continue
        if info["start"] > t0 + 600:     # started after the draw: too new
            continue
        if info["start"] < t0 - 18 * 3600:  # far older than the draw: stop looking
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


def hms(s):
    s = max(0, int(s))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def download(vid, info, t0, t1, dest: Path):
    # pre-roll can reach before the stream began: start at the stream start
    a = max(0, t0 - info["start"])
    b = min(t1, info["start"] + info["duration"]) - info["start"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part.mp4")
    cmd = ["yt-dlp", "-q", "--no-warnings", "-f", FORMAT, "--download-sections",
           f"*{hms(a)}-{hms(b)}", "--force-overwrites", "-o", str(tmp),
           f"https://www.youtube.com/watch?v={vid}"]
    log(f"    downloading {vid} {hms(a)}-{hms(b)}")
    subprocess.run(cmd, check=True, timeout=3 * 3600)
    tmp.rename(dest)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(ROOT / "schedule.toml"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    now = dt.datetime.now()
    cfg = tomllib.loads(Path(a.config).read_text())
    due = []
    for g in games_from(cfg, now):
        end = g["start"] + dt.timedelta(minutes=g["duration_min"])
        gdir = GAMES / f"{g['start']:%Y-%m-%d_%H%M}_{slug(g['name'])}"
        if now < end + dt.timedelta(minutes=SETTLE_MIN):
            continue                                   # not finished yet
        if (gdir / "GAVE_UP").exists():
            continue
        sheets = None if g["sheet"] == "all" else [int(s) for s in g["sheet"].split(",")]
        if sheets and all((gdir / f"sheet{s}" / "throws.csv").exists() for s in sheets):
            continue                                   # done
        if sheets is None and (gdir / "DONE").exists():
            continue
        if now - g["start"] > dt.timedelta(days=MAX_AGE_DAYS):
            gdir.mkdir(parents=True, exist_ok=True)
            (gdir / "GAVE_UP").write_text(f"no replay found within {MAX_AGE_DAYS} days\n")
            log(f"{gdir.name}: giving up (older than {MAX_AGE_DAYS} days)")
            continue
        due.append((g, gdir, sheets, end))
    if not due:
        log("nothing pending")
        return

    streams = stream_list()
    cache = load_cache()
    try:
        for g, gdir, sheets, end in due:
            t0 = (g["start"] - dt.timedelta(minutes=g["preroll_min"])).timestamp()
            t1 = end.timestamp()
            todo = sheets or sorted({s for _, s, _ in streams})
            log(f"{gdir.name}: sheets {todo}")
            all_ok = True
            for sheet in todo:
                out = gdir / f"sheet{sheet}"
                if (out / "throws.csv").exists():
                    continue
                # match on the draw time itself (pre-roll may precede the stream)
                vid, info = find_replay(streams, cache, sheet, g["start"].timestamp(), t1)
                if vid is None:
                    log(f"  sheet {sheet}: {info}")
                    all_ok = False
                    continue
                log(f"  sheet {sheet}: replay {vid} (started {dt.datetime.fromtimestamp(info['start']):%m-%d %H:%M})")
                if a.dry_run:
                    continue
                try:
                    if not (out / "game.mp4").exists():
                        download(vid, info, t0, t1, out / "game.mp4")
                    analyse(out / "game.mp4", out, g["stones_per_end"])
                    (out / "source.json").write_text(json.dumps({"video": vid, **info}, indent=1))
                    log(f"  sheet {sheet}: done -> {out / 'throws.csv'}")
                except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as e:
                    log(f"  sheet {sheet}: failed ({e}); will retry next run")
                    all_ok = False
            if sheets is None and all_ok and not a.dry_run:
                (gdir / "DONE").touch()
    finally:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(cache, indent=1))


if __name__ == "__main__":
    main()
