"""Record a draw from the Detroit Curling Club live streams, then segment it.

    python capture_game.py --name "Tuesday Evening" --sheet 2 \
        [--start 2026-12-09T19:00] [--duration 135] [--stones-per-end 16]

--sheet: a sheet number, a comma list (1,3), or "all" (every live sheet).
--start: draw start (local time). Waits if it's in the future. If it's in the
         past (Mac was asleep, job launched late) it backfills from the
         stream's ~1 h rewind buffer. Defaults to now.
--only-date: exit unless today is this date (used by one-off launchd jobs,
         whose calendar trigger would otherwise repeat every year).

Output: games/<YYYY-MM-DD_HHMM>_<name>/sheet<N>/{game.mp4, motion.npy,
        throws.csv, review.jpg}, plus capture.log.
"""
import argparse, datetime as dt, json, os, re, signal, subprocess, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CHANNEL_STREAMS = "https://www.youtube.com/@detroitcurlingclub/streams"
FORMAT = "231/230/232"      # 480p (enough: analysis runs at 640x360), fallbacks
SEG_SECONDS = 300           # recording chunk length; a crash loses at most one chunk
HLS_SEG = 5                 # YouTube live HLS segment duration (s)
MAX_BACKFILL = 3500         # rewind buffer is ~1 h
PY = str(ROOT / ".venv" / "bin" / "python")


def log(msg):
    print(f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def live_sheets():
    """{sheet_number: video_id} for streams currently live on the channel."""
    out = subprocess.run(
        ["yt-dlp", "--flat-playlist", "--playlist-end", "40",
         "--print", "%(id)s\t%(live_status)s\t%(title)s", CHANNEL_STREAMS],
        capture_output=True, text=True, timeout=120).stdout
    found = {}
    for line in out.splitlines():
        vid, status, title = (line.split("\t") + ["", ""])[:3]
        m = re.match(r"\s*sheet\s*(\d+)\b", title, re.I)
        if status == "is_live" and m:
            found.setdefault(int(m.group(1)), []).append(vid)
    # duplicates (two live "Sheet 4"s) -> take the most recently started
    result = {}
    for sheet, vids in found.items():
        if len(vids) == 1:
            result[sheet] = vids[0]
            continue
        def started(v):
            ts = subprocess.run(["yt-dlp", "--print", "%(release_timestamp)s",
                                 f"https://www.youtube.com/watch?v={v}"],
                                capture_output=True, text=True).stdout.strip()
            return int(ts) if ts.isdigit() else 0
        result[sheet] = max(vids, key=started)
    return result


def record(video_id, out_dir: Path, deadline: float, backfill: float):
    """Record until `deadline` (epoch s) in SEG_SECONDS chunks, restarting
    ffmpeg (with a fresh HLS URL) if the stream drops."""
    chunks = out_dir / "chunks"
    chunks.mkdir(parents=True, exist_ok=True)
    url = f"https://www.youtube.com/watch?v={video_id}"
    attempt, last_stop = 0, None
    # Stop by wall clock, not ffmpeg -t: live HLS timestamps jump, which makes
    # -t end early. On reconnect, resume from the segment where we stopped
    # (no gap, at most one 5 s segment of overlap).
    while time.time() < deadline - 5:
        attempt += 1
        try:
            hls = subprocess.run(["yt-dlp", "-g", "-f", FORMAT, url], capture_output=True,
                                 text=True, timeout=120).stdout.strip().splitlines()[0]
        except Exception as e:  # noqa: BLE001
            log(f"  {video_id}: could not resolve stream ({e}); retry in 30 s")
            time.sleep(30)
            continue
        if last_stop is None:
            back = backfill if backfill > 30 else 0
        else:
            back = time.time() - last_stop
        n = max(1, int(-(-min(back, MAX_BACKFILL) // HLS_SEG)))  # ceil, >= 1
        if last_stop is None and back:
            log(f"  {video_id}: backfilling {back / 60:.0f} min from rewind buffer")
        cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
               "-live_start_index", str(-n), "-i", hls,
               "-c", "copy", "-map", "0:v:0",
               "-f", "segment", "-segment_time", str(SEG_SECONDS), "-reset_timestamps", "1",
               str(chunks / f"a{attempt:02d}_%03d.ts")]
        log(f"  {video_id}: recording (attempt {attempt}, until "
            f"{dt.datetime.fromtimestamp(deadline):%H:%M:%S})")
        proc = subprocess.Popen(cmd)
        while proc.poll() is None and time.time() < deadline:
            time.sleep(1)
        if proc.poll() is None:  # deadline reached: stop cleanly
            proc.send_signal(signal.SIGINT)
            try:
                proc.wait(15)
            except subprocess.TimeoutExpired:
                proc.kill()
            break
        last_stop = time.time()
        log(f"  {video_id}: ffmpeg exited {proc.returncode}; reconnecting")
        time.sleep(3)
    files = sorted(chunks.glob("*.ts"))
    if not files:
        return None
    lst = chunks / "list.txt"
    lst.write_text("".join(f"file '{f.name}'\n" for f in files))
    game = out_dir / "game.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "concat",
                    "-safe", "0", "-i", str(lst), "-c", "copy", str(game)], check=True)
    for f in files:
        f.unlink()
    lst.unlink()
    chunks.rmdir()
    return game


def analyse(game: Path, out_dir: Path, stones_per_end: int):
    motion = out_dir / "motion.npy"
    subprocess.run([PY, str(ROOT / "extract_motion.py"), str(game), str(motion)],
                   check=True, cwd=ROOT)
    subprocess.run([PY, str(ROOT / "segment.py"), str(motion), str(out_dir),
                    "--video", str(game), "--stones-per-end", str(stones_per_end)],
                   check=True, cwd=ROOT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--sheet", default="all")
    ap.add_argument("--start", help="draw start, local time, e.g. 2026-12-09T19:00")
    ap.add_argument("--duration", type=float, default=135, help="minutes from draw start")
    ap.add_argument("--stones-per-end", type=int, default=16)
    ap.add_argument("--only-date", help="YYYY-MM-DD; exit unless today matches")
    ap.add_argument("--games-dir", default=str(ROOT / "games"))
    a = ap.parse_args()

    if a.only_date and dt.date.today().isoformat() != a.only_date:
        return
    now = dt.datetime.now()
    if not a.start:
        start = now
    elif len(a.start) <= 5:  # "19:00" -> nearest occurrence within +-12 h
        start = dt.datetime.combine(now.date(), dt.time.fromisoformat(a.start))
        if start < now - dt.timedelta(hours=12):
            start += dt.timedelta(days=1)
        elif start > now + dt.timedelta(hours=12):
            start -= dt.timedelta(days=1)
    else:
        start = dt.datetime.fromisoformat(a.start)
    deadline = start.timestamp() + a.duration * 60

    slug = re.sub(r"[^A-Za-z0-9]+", "-", a.name).strip("-")
    game_dir = Path(a.games_dir) / f"{start:%Y-%m-%d_%H%M}_{slug}"
    game_dir.mkdir(parents=True, exist_ok=True)
    logf = open(game_dir / "capture.log", "a")
    sys.stdout = sys.stderr = logf

    wait = start.timestamp() - time.time()
    if wait > 0:
        log(f"waiting {wait / 60:.1f} min for draw start {start}")
        time.sleep(wait)
    if time.time() >= deadline:
        log("draw window already over; nothing to record")
        return
    backfill = max(0.0, time.time() - start.timestamp())

    # streams sometimes go live a little after the draw time: retry for 10 min
    want = None if a.sheet == "all" else {int(s) for s in a.sheet.split(",")}
    for _ in range(20):
        live = live_sheets()
        targets = {s: v for s, v in live.items() if want is None or s in want}
        if targets and (want is None or set(targets) == want):
            break
        log(f"live sheets: {sorted(live)}; waiting for {sorted(want) if want else 'any'}")
        time.sleep(30)
    if not targets:
        log("no matching live stream found; giving up")
        return
    log(f"recording sheets {sorted(targets)} until {dt.datetime.fromtimestamp(deadline):%H:%M}: {targets}")
    (game_dir / "streams.json").write_text(json.dumps(targets, indent=1))

    results = {}
    def job(sheet, vid):
        results[sheet] = record(vid, game_dir / f"sheet{sheet}", deadline, backfill)
    threads = [threading.Thread(target=job, args=kv) for kv in targets.items()]
    for t in threads: t.start()
    for t in threads: t.join()

    for sheet, game in sorted(results.items()):
        if game is None:
            log(f"sheet {sheet}: nothing recorded")
            continue
        log(f"sheet {sheet}: analysing {game}")
        try:
            analyse(game, game.parent, a.stones_per_end)
            log(f"sheet {sheet}: done -> {game.parent / 'throws.csv'}")
        except subprocess.CalledProcessError as e:
            log(f"sheet {sheet}: analysis failed ({e})")


if __name__ == "__main__":
    main()
