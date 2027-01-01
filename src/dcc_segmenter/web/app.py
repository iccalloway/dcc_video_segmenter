"""Local web app (FastAPI): browse streams, run the pipeline, watch and export throws.

    dcc-segment web [--config CONFIG] [--output-dir games] [--port 8765]

Runs on this computer only (127.0.0.1). Games are processed one at a time by a
background worker; results are the same folders `dcc-segment run` writes.
The React frontend (frontend/) is built into ./static and served at /.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import itertools
import json
import logging
import queue
import shutil
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import clips as clip_files
from .. import backup, config, corrections, pipeline, progress, replays, stopping, tidy, videostore
from ..eval import labels as L
from . import leagues
from .activity import Downloads
from .label_api import add_label_routes
from .shots_api import WANTED, add_shot_routes, game_rule, keep_rule, marked

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"
STREAM_LIST_MAX_AGE = 15 * 60      # s before the channel's stream list is read again


APPLY_AFTER = 4                    # s without another edit before corrections are applied
HOUSE_FIRST, HOUSE_EVERY = 300, 6 * 3600     # s: storing videos and cleaning up, after the start and then
BACKUP_EVERY = 300                 # s: how often changed results and corrections are backed up


# ------------------------------------------------------------------ jobs
@dataclass
class Job:
    id: int
    name: str
    start: str                      # draw start, ISO local time
    sheet: int
    stones_per_end: int
    duration_min: float
    preroll_min: float
    redo: bool = False
    rule: str = ""                  # free guard zone rule; "" = the league's
    analyse: bool = False           # also analyse its throws afterwards
    rerun: bool = False             # analyse the video already on disk again
    status: str = "queued"          # queued | running | done | failed | cancelled
    stages: list[str] = field(default_factory=list)       # those it goes through (progress.py)
    stage: str = ""                 # the one it's at
    part: float = 0.0               # how far that is, 0 to 1
    created: float = field(default_factory=time.time)
    started: float = 0.0
    finished: float = 0.0
    game_id: str = ""               # "<folder>/sheet<N>", the results' location
    message: str = ""
    log: list[str] = field(default_factory=list)

    def game(self) -> config.Game:
        return config.Game(name=self.name, start=dt.datetime.fromisoformat(self.start),
                           sheets=[self.sheet], stones_per_end=self.stones_per_end,
                           duration_min=self.duration_min, preroll_min=self.preroll_min)


class JobRequest(BaseModel):
    start: dt.datetime = Field(description="draw start, local time")
    sheet: int = Field(ge=1, le=12)
    stones_per_end: Literal[16, 10] = 16
    name: str = ""
    duration_min: float | None = Field(default=None, ge=30, le=300)
    preroll_min: float | None = Field(default=None, ge=0, le=90)
    rule: leagues.Rule | None = Field(default=None, description="free guard zone rule, if not the league's")
    redo: bool = False
    analyse: bool = Field(default=False, description="also analyse its throws afterwards")


class _JobLog(logging.Handler):
    """Copies log lines emitted on the worker thread into the running job."""

    def __init__(self, state: "State"):
        super().__init__(logging.INFO)
        self.state = state

    def emit(self, record):
        job = self.state.current
        if job and record.threadName == "dcc-worker":
            job.log.append(f"{time.strftime('%H:%M:%S')} {record.getMessage()}")
            del job.log[:-200]


class State:
    def __init__(self, settings: config.Settings):
        self.settings = settings
        self.out = settings.output_dir
        self.cache_path = self.out / "logs" / "stream_cache.json"
        self.list_path = self.out / "logs" / "streams.json"
        self.leagues_path = self.out / "leagues.json"
        self.cancelled_path = self.out / "cancelled_leagues.json"
        self.lock = threading.Lock()
        self.jobs: dict[int, Job] = {}
        self.ids = itertools.count(1)
        self.queue: queue.Queue[Job] = queue.Queue()
        self.current: Job | None = None
        self.stop = stopping.Stop()       # the current job's
        self.game_locks: dict[str, threading.Lock] = {}   # held while a game's files are rewritten
        self.applying: dict[str, threading.Timer] = {}    # games whose corrections are being applied
        self.apply_errors: dict[str, str] = {}
        self.analyse_game = lambda d: None                 # in the background; set by create_app
        self.refreshing = False
        self.refresh_error = ""
        self.refresh_tried = 0.0        # last attempt, so a failing one isn't repeated at once
        logging.getLogger("dcc_segmenter").addHandler(_JobLog(self))
        threading.Thread(target=self._worker, name="dcc-worker", daemon=True).start()
        if settings.video_store:
            threading.Thread(target=self._keep_house, name="dcc-house", daemon=True).start()
            threading.Thread(target=self._keep_backup, name="dcc-backup", daemon=True).start()

    # -- the video store
    def _keep_house(self):
        """Store videos that aren't yet, and free the disk, from time to time."""
        time.sleep(HOUSE_FIRST)
        while True:
            try:
                videostore.store_pending(self.settings)
                tidy.tidy_all(self.settings, hold=self.hold)
            except Exception:  # noqa: BLE001  (tried again next time)
                log.exception("storing videos or cleaning up failed")
            time.sleep(HOUSE_EVERY)

    def _keep_backup(self):
        """Back up results and corrections soon after they change."""
        done = None
        while True:
            time.sleep(BACKUP_EVERY)
            try:
                now = backup.state(self.settings)
                if now != done and backup.back_up(self.settings):
                    done = now
            except Exception:  # noqa: BLE001  (tried again next time)
                log.exception("backing up failed")

    @contextmanager
    def hold(self, d: Path):
        """Keeps a game from being analysed or corrected meanwhile. Gives False if it is being."""
        game_id = f"{d.parent.name}/{d.name}"
        lock = self.game_lock(game_id)
        if not lock.acquire(blocking=False):
            yield False
            return
        try:
            with self.lock:
                waiting = game_id in self.applying
            yield not waiting
        finally:
            lock.release()

    # -- streams
    def streams(self) -> dict:
        try:
            data = json.loads(self.list_path.read_text())
        except (OSError, ValueError):
            data = {"updated": 0, "streams": []}
        return {**data, "refreshing": self.refreshing, "error": self.refresh_error}

    def refresh_streams(self):
        with self.lock:
            if self.refreshing:
                return
            self.refreshing = True
            self.refresh_tried = time.time()
        threading.Thread(target=self._refresh, name="dcc-refresh", daemon=True).start()

    def _refresh(self):
        try:
            with self.lock:
                cache = replays.load_cache(self.cache_path)

            def keep():                        # as they come, so a restart doesn't start over
                with self.lock:
                    replays.save_cache(self.cache_path, {**replays.load_cache(self.cache_path), **cache})

            streams = replays.list_streams(self.settings.channel, cache, found=keep)
            if not streams:                    # offline, or YouTube refused: keep the old list
                raise RuntimeError("Couldn't read the club's channel. Showing the last list.")
            with self.lock:
                replays.save_cache(self.cache_path, {**replays.load_cache(self.cache_path), **cache})
                self.list_path.parent.mkdir(parents=True, exist_ok=True)
                self.list_path.write_text(json.dumps({"updated": time.time(), "streams": streams}))
            self.refresh_error = ""
        except Exception as e:  # noqa: BLE001  (shown in the UI)
            log.exception("stream refresh failed")
            self.refresh_error = str(e)
        finally:
            self.refreshing = False

    # -- jobs
    def submit(self, req: JobRequest) -> Job:
        spe = req.stones_per_end
        job = Job(id=next(self.ids), start=req.start.isoformat(timespec="minutes"), sheet=req.sheet,
                  stones_per_end=spe,
                  name=req.name.strip() or f"Sheet {req.sheet} {req.start:%Y-%m-%d %H%M}",
                  duration_min=req.duration_min or (120 if spe == 10 else 135),
                  preroll_min=req.preroll_min if req.preroll_min is not None else self.settings.preroll_min,
                  rule=req.rule or "", redo=req.redo, analyse=req.analyse)
        job.game_id = f"{job.game().folder}/sheet{job.sheet}"
        job.stages = self._stages(progress.STAGES)
        self.jobs[job.id] = job
        self.queue.put(job)
        return job

    def _stages(self, names) -> list[str]:
        return [n for n in names if n != progress.STORE or self.settings.video_store]

    def _report(self, job: Job):
        def report(stage: str, part: float):
            if stage in job.stages:
                job.part = max(job.part, part) if stage == job.stage else part      # never back
                job.stage = stage
        return report

    def view(self, job: Job) -> dict:
        running = job.status == "running"
        return {**asdict(job), "cancelling": running and self.stop.requested,
                "can_cancel": job.status == "queued" or (running and self.stop.possible)}

    def views(self) -> list[dict]:
        with self.lock:
            return [self.view(j) for j in sorted(self.jobs.values(), key=lambda j: -j.id)]

    def busy(self) -> bool:
        """Streams are being processed or waiting, or corrections applied: other work can wait."""
        with self.lock:
            return bool(self.applying) or any(j.status in ("queued", "running") for j in self.jobs.values())

    def cancel(self, id_: int):
        with self.lock:
            job = self.jobs.get(id_)
            if job is None:
                raise HTTPException(404, "that isn't listed any more")
            if job.status == "queued":
                job.status, job.finished = "cancelled", time.time()
            elif job.status == "running" and not self.stop.request():
                raise HTTPException(409, "The results are being written, so it's about to finish.")

    def game_lock(self, game_id: str) -> threading.Lock:
        with self.lock:
            return self.game_locks.setdefault(game_id, threading.Lock())

    def league_rule(self, d: Path) -> str | None:
        """The free guard zone rule of the league a game was played in."""
        g = _game_summary(d)
        try:
            start = dt.datetime.fromisoformat(g["draw"])
        except ValueError:
            return None
        league = leagues.find(leagues.load(self.leagues_path), start, g["stones_per_end"], g["name"],
                              leagues.load_cancelled(self.cancelled_path))
        return league.rule if league else None

    # -- manual corrections
    def labels_file(self, d: Path) -> Path:
        return L.file_for(self.settings.labels_dir, d)

    def apply_soon(self, d: Path, delay: float = APPLY_AFTER):
        """Apply a game's corrections once it hasn't been edited for `delay` s."""
        game_id = f"{d.parent.name}/{d.name}"
        timer = threading.Timer(delay, self._apply, (d, game_id))
        timer.daemon = True
        with self.lock:
            if old := self.applying.get(game_id):
                old.cancel()
            self.applying[game_id] = timer
        timer.start()

    def _apply(self, d: Path, game_id: str):
        me = threading.current_thread()
        error = ""
        try:
            with self.game_lock(game_id), videostore.at_hand(d):
                pipeline.apply_corrections(d, self.labels_file(d), _stones_per_end(d), clips=self.settings.clips)
        except Exception as e:  # noqa: BLE001  (shown in the UI; the old results are still there)
            log.exception("applying corrections to %s failed", game_id)
            error = str(e)
        with self.lock:
            self.apply_errors[game_id] = error
            if self.applying.get(game_id) is me:     # else a newer edit is waiting its turn
                del self.applying[game_id]

    def corrections(self, d: Path) -> dict | None:
        """How far a game's manual corrections are, and whether its results
        include them: None when it has none."""
        game_id, f = f"{d.parent.name}/{d.name}", self.labels_file(d)
        wanted, applied = corrections.version(f), pipeline.info(d).get("corrections", "")
        if not wanted and not applied:
            return None
        rows = L.load(f) if wanted else []
        with self.lock:
            busy, error = game_id in self.applying, self.apply_errors.get(game_id, "")
        state = "updating" if busy else "applied" if wanted == applied else "failed" if error else "waiting"
        return {"rows": len(rows), "checked": sum(x.checked for x in rows), "state": state,
                "error": error if state == "failed" else ""}

    def rerun(self, d: Path) -> Job:
        """Queue a new analysis of a processed game's video (no download)."""
        g = _game_summary(d)
        with self.lock:
            if any(j.game_id == g["id"] and j.status in ("queued", "running") for j in self.jobs.values()):
                raise HTTPException(409, "This game is already waiting or being processed.")
            job = Job(id=next(self.ids), name=g["name"], start=g["draw"], sheet=g["sheet"],
                      stones_per_end=g["stones_per_end"], duration_min=0, preroll_min=0,
                      rerun=True, game_id=g["id"],
                      stages=[progress.THROWS, progress.CLIPS])
            if not (d / "game.mp4").exists():
                job.stages.insert(0, progress.DOWNLOAD)
            elif not videostore.up_to_date(d):
                job.stages = self._stages([*job.stages, progress.STORE])
            self.jobs[job.id] = job
        self.queue.put(job)
        return job

    def _worker(self):
        while True:
            job = self.queue.get()
            with self.lock:
                if job.status != "queued":           # cancelled while it waited
                    continue
                self.stop = stopping.Stop()
                self.current, job.status, job.started = job, "running", time.time()
            try:
                with self.game_lock(job.game_id), stopping.stoppable(self.stop), progress.reporting(self._report(job)):
                    self._run_or_undo(job)
            except Exception as e:  # noqa: BLE001
                log.exception("job %s failed", job.id)
                job.status, job.message = "failed", str(e)
            finally:
                self.current, job.finished = None, time.time()

    def _run_or_undo(self, job: Job):
        """Run a job. If it's cancelled, nothing it added stays; what was there before does."""
        d = self.out / job.game_id
        new, source, video = not d.exists(), d / "source.json", d / "game.mp4"
        before, had_video = source.read_bytes() if source.exists() else None, video.exists()
        try:
            self._run(job)
        except stopping.Stopped:
            if self.stop.kept:                       # only storing the video was left
                self._done(job, d)
                return
            if new:
                shutil.rmtree(d, ignore_errors=True)
                if d.parent.is_dir() and not any(d.parent.iterdir()):
                    d.parent.rmdir()
            else:
                if not had_video:
                    video.unlink(missing_ok=True)
                if before is not None:
                    source.write_bytes(before)
                else:
                    source.unlink(missing_ok=True)
            job.status = "cancelled"

    def _done(self, job: Job, d: Path):
        unstored = self.settings.video_store and (d / "game.mp4").exists() and not videostore.up_to_date(d)
        job.message = "finished, but its video isn't stored yet" if unstored else "finished"
        job.status = "done"

    def _run(self, job: Job):
        if job.rerun:
            d = self.out / job.game_id
            with videostore.at_hand(d):
                pipeline.analyse(d / "game.mp4", d, job.stones_per_end, clips=self.settings.clips,
                                 labels=self.labels_file(d))
            if self.settings.video_store:
                videostore.store(d, self.settings)
            self._done(job, d)
            return
        progress.stage(progress.REPLAY)
        with self.lock:
            cache = replays.load_cache(self.cache_path)
        listed = self.streams()
        streams = [(s["id"], s["sheet"], s["status"]) for s in listed["streams"]]
        if not streams or time.time() - listed["updated"] > STREAM_LIST_MAX_AGE:
            log.info("checking the channel for streams")
            streams = replays.stream_list(self.settings.channel)
        d = self.out / job.game_id
        new = job.redo or not (d / "throws.csv").exists()
        ok = replays.process_game(job.game(), self.settings, streams, cache, redo=job.redo)
        with self.lock:
            replays.save_cache(self.cache_path, {**replays.load_cache(self.cache_path), **cache})
        if ok:
            # only kept when it isn't the league's, so the game follows a change to that
            if new and job.rule and job.rule != game_rule(d, self.league_rule):
                keep_rule(d, job.rule)
            if job.analyse:
                try:
                    self.analyse_game(d)
                except Exception:  # noqa: BLE001  (the game itself is fine)
                    log.exception("the throws of %s aren't analysed", job.game_id)
            self._done(job, d)
        else:
            job.status = "failed"
            job.message = next((line.split(": ", 2)[-1] for line in reversed(job.log)
                                if f"sheet {job.sheet}:" in line), "no replay found")


# ------------------------------------------------------------------ games on disk
def _read_throws(path: Path) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _source(d: Path) -> dict:
    try:
        return json.loads((d / "source.json").read_text())
    except (OSError, ValueError):
        return {}


def _stones_per_end(d: Path) -> int:
    known = _source(d).get("stones_per_end") or pipeline.info(d).get("stones_per_end")
    if known:
        return known
    # not recorded for the first games: no stone above 10 means doubles
    top = max((t.stone or 0 for t in pipeline.detected(d) if not t.suspect), default=16)
    return 16 if top > 10 else 10


def _game_summary(d: Path) -> dict:
    src = _source(d)
    rows = [r for r in _read_throws(d / "throws.csv") if not r["flag"].startswith("suspect")]
    folder = d.parent.name
    try:
        draw = dt.datetime.strptime(folder[:15], "%Y-%m-%d_%H%M").isoformat(timespec="minutes")
    except ValueError:
        draw = ""
    return {
        "id": f"{folder}/{d.name}", "folder": folder, "sheet": int(d.name[5:] or 0),
        "name": src.get("name") or folder[16:].replace("-", " "),
        "draw": src.get("draw") or draw,
        "throws": len(rows), "ends": len({r["end"] for r in rows}),
        "checks": len({r["end"] for r in rows if r["check"]}),
        "flagged": marked(d),
        "clips": sum(1 for r in rows if r["clip"]),
        "stones_per_end": _stones_per_end(d),
        "outdated": pipeline.method_used(d) < pipeline.METHOD,
        "video": src.get("video", ""),
        "has_game_video": videostore.available(d),
        "video_stored": videostore.stored(d) is not None,
        "video_on_disk": (d / "game.mp4").exists(),
        "has_review": (d / "review.jpg").exists(),
    }


# ------------------------------------------------------------------ zip streaming
class _Sink(io.RawIOBase):
    """Unseekable write target: ZipFile then writes data descriptors, so the
    archive can be streamed while it's built."""

    def __init__(self):
        self.chunks: list[bytes] = []

    def writable(self):
        return True

    def write(self, b):
        self.chunks.append(bytes(b))
        return len(b)

    def pop(self) -> bytes:
        data, self.chunks = b"".join(self.chunks), []
        return data


def _clip_sizes(d: Path, names: list[str]) -> list[int]:
    """Bytes of each clip: an estimate, from its length, for those still to be made."""
    found = {n: f.stat().st_size for n in names if (f := d / "clips" / n).exists()}
    if len(found) == len(names):
        return [found[n] for n in names]
    windows, info = clip_files.windows(d), videostore.stored(d) or {}
    size = info.get("bytes") or ((d / "game.mp4").stat().st_size if (d / "game.mp4").exists() else 0)
    rate = size / info["seconds"] if info.get("seconds") else 130_000
    return [found.get(n) or int(rate * (windows[n][1] - windows[n][0])) for n in names]


def _file_stream(path: Path):
    with open(path, "rb") as f:
        while chunk := f.read(1 << 18):
            yield chunk


def _zip_stream(files: list[tuple[str, Path | bytes]]):
    """Yield a ZIP (stored: clips are already compressed video) as it's built."""
    sink = _Sink()
    making = ThreadPoolExecutor(3)                       # clips that were cleaned up are cut a few ahead
    try:
        ready = [(n, making.submit(clip_files.at_hand, f) if isinstance(f, Path) else f) for n, f in files]
        yield from _zip(sink, ready)
    finally:
        making.shutdown(wait=False, cancel_futures=True)


def _zip(sink: _Sink, files):
    with zipfile.ZipFile(sink, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
        for name, src in files:
            if isinstance(src, bytes):
                z.writestr(name, src)
            else:
                src = src.result()
                info = zipfile.ZipInfo(name, time.localtime(src.stat().st_mtime)[:6])
                with z.open(info, "w", force_zip64=True) as w, open(src, "rb") as f:
                    while chunk := f.read(1 << 20):
                        w.write(chunk)
                        yield sink.pop()
            yield sink.pop()
    yield sink.pop()


# ------------------------------------------------------------------ app
def create_app(settings: config.Settings) -> FastAPI:
    app = FastAPI(title="Detroit CC Stream Analyzer", docs_url="/api/docs", openapi_url="/api/openapi.json")
    state = State(settings)
    out = settings.output_dir.resolve()
    app.state.dcc = state

    def sheet_dir(folder: str, sheet: str) -> Path:
        d = (out / folder / sheet).resolve()
        if out not in d.parents or not (d / "throws.csv").exists():
            raise HTTPException(404, "game not found")
        return d

    @app.get("/api/streams")
    def streams():
        data = state.streams()
        # opening the page brings an old list up to date
        if time.time() - max(data["updated"], state.refresh_tried) > STREAM_LIST_MAX_AGE:
            state.refresh_streams()
            data["refreshing"] = True
        return data

    @app.post("/api/streams/refresh", status_code=202)
    def refresh():
        state.refresh_streams()
        return {"refreshing": True}

    @app.get("/api/jobs")
    def jobs():
        return state.views()

    @app.post("/api/jobs", status_code=202)
    def submit(req: JobRequest):
        dur = req.duration_min or (120 if req.stones_per_end == 10 else 135)
        if dt.datetime.now() < req.start + dt.timedelta(minutes=dur):
            raise HTTPException(400, "That game hasn't finished yet, so its replay isn't complete.")
        return asdict(state.submit(req))

    @app.get("/api/activity")
    def activity():
        """Everything that's running, waiting or done since the app started, newest first."""
        jobs = [{**j, "log": j["log"][-6:]} for j in state.views()]
        return {"streams": jobs, "analyses": analyses.view(), "downloads": downloads.view()}

    @app.delete("/api/activity/{kind}/{id_}", status_code=202)
    def cancel(kind: Literal["streams", "analyses", "downloads"], id_: int):
        {"streams": state, "analyses": analyses, "downloads": downloads}[kind].cancel(id_)
        return {"cancelling": True}

    @app.get("/api/games")
    def games():
        found = []
        for f in out.glob("*/sheet*/throws.csv"):
            try:
                found.append({**_game_summary(f.parent), "corrections": state.corrections(f.parent)})
            except (OSError, ValueError, KeyError):
                continue
        return sorted(found, key=lambda g: g["draw"], reverse=True)

    @app.get("/api/games/{folder}/{sheet}")
    def game(folder: str, sheet: str):
        d = sheet_dir(folder, sheet)
        return {**_game_summary(d), "corrections": state.corrections(d), "rows": _read_throws(d / "throws.csv")}

    @app.post("/api/games/{folder}/{sheet}/rerun", status_code=202)
    def rerun(folder: str, sheet: str):
        d = sheet_dir(folder, sheet)
        if not videostore.available(d):
            raise HTTPException(400, "The full game video is missing. Process the game again from Streams.")
        return asdict(state.rerun(d))

    @app.post("/api/games/{folder}/{sheet}/corrections/apply", status_code=202)
    def apply_corrections(folder: str, sheet: str):
        state.apply_soon(sheet_dir(folder, sheet), delay=0)
        return {"state": "updating"}

    @app.get("/api/games/{folder}/{sheet}/export.zip")
    def export(folder: str, sheet: str, clips: str | None = Query(None, description="comma-separated clip names"),
               label: str = Query("", max_length=40)):
        d = sheet_dir(folder, sheet)
        rows = _read_throws(d / "throws.csv")
        if clips:
            wanted = set(clips.split(","))
            rows = [r for r in rows if r["clip"] in wanted]
        rows = [r for r in rows if clip_files.available(d, r["clip"])]
        if not rows:
            raise HTTPException(404, "no clips to export")
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
        base = f"{folder}_{sheet}"
        files: list[tuple[str, Path | bytes]] = [(f"{base}/throws.csv", buf.getvalue().encode())]
        files += [(f"{base}/{r['clip']}", d / "clips" / r["clip"]) for r in rows]
        fname = f"{base}{'_selection' if clips else ''}.zip"
        g = _game_summary(d)
        data = downloads.send(g["id"], g["name"], g["sheet"], label or ("" if clips else "game"),
                              _clip_sizes(d, [r["clip"] for r in rows]), _zip_stream(files))
        return StreamingResponse(data, media_type="application/zip",
                                 headers={"Content-Disposition": f'attachment; filename="{fname}"'})

    add_label_routes(app, settings.labels_dir, out, sheet_dir, changed=state.apply_soon)
    analyses = add_shot_routes(app, out, sheet_dir, state.league_rule, _stones_per_end, _game_summary, hold=state.busy)
    state.analyse_game = analyses.want
    for f in out.glob(f"*/sheet*/shots/{WANTED}"):            # not finished when the app was stopped
        try:
            analyses.want(f.parent.parent)
        except Exception:  # noqa: BLE001
            log.exception("the throws of %s aren't analysed", f.parent.parent)
    downloads = Downloads()
    leagues.add_league_routes(app, state.leagues_path, state.cancelled_path)

    @app.get("/media/{path:path}")
    def media(path: str, download: bool = False):
        full = (out / path).resolve()
        if out in full.parents and full.name == videostore.VIDEO:
            try:
                url = videostore.play_link(full.parent)
            except videostore.StoreError as e:
                log.error("no link to the video of %s: %s", full.parent, e)
                raise HTTPException(502, "The video store can't be reached right now.") from None
            # asked for again each time, as the address stops working after a while
            if url:
                return RedirectResponse(url, 307, {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
        if out in full.parents and full.parent.name == "clips" and not full.exists():
            try:
                clip_files.at_hand(full)
            except FileNotFoundError:
                raise HTTPException(404) from None
            except OSError as e:
                log.error("no clip %s: %s", full, e)
                raise HTTPException(502, "This clip can't be made right now.") from None
        if out not in full.parents or not full.is_file() or full.suffix not in (".mp4", ".jpg"):
            raise HTTPException(404)
        if download and full.parent.name == "clips":     # followed like the zips
            d = full.parent.parent
            g = _game_summary(d)
            data = downloads.send(g["id"], g["name"], g["sheet"], f"throw {full.name}", [full.stat().st_size], _file_stream(full))
            return StreamingResponse(data, media_type="video/mp4", headers={
                "Content-Disposition": f'attachment; filename="{full.name}"', "Content-Length": str(full.stat().st_size)})
        return FileResponse(full, filename=full.name if download else None,
                            content_disposition_type="attachment" if download else "inline")

    if (STATIC / "index.html").exists():
        app.mount("/", StaticFiles(directory=STATIC, html=True), name="frontend")
    else:
        @app.get("/", response_class=HTMLResponse)
        def no_frontend():
            return ("<h1>Frontend not built</h1><p>Run <code>npm install && npm run build</code> "
                    "in <code>frontend/</code>, or use the dev server (<code>npm run dev</code>).</p>")
    return app


def serve(settings: config.Settings, host="127.0.0.1", port=8765, open_browser=True):
    import uvicorn
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    app = create_app(settings)
    url = f"http://{host}:{port}/"
    if open_browser:
        import webbrowser
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"dcc-segment web: {url}  (results in {settings.output_dir.resolve()}; Ctrl-C to stop)")
    uvicorn.run(app, host=host, port=port, log_level="warning")
