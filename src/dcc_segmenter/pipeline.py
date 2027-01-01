"""Analyse one sheet's game video: throws, teams, clips.

Writes into out_dir:
  throws.csv    one row per throw (end, stone, team, time, direction, clip, check, flag),
                with any manual corrections applied
  detected.csv  the same before corrections: what the pipeline found
  clips/        E<end>_S<stone>_<team>.mp4, one per throw
  review.jpg    per throw: the delivery and the target house afterwards
  features/     cached feature tracks (delete to recompute); older
                motion.npy / occupancy.npy files are adopted if present
  scoreboard.json  the cards on the scoreboard at the end of the game
  analysis.json version of the method that made the results, and when
  calibration.json   per-sheet calibration, when there is one
"""
from __future__ import annotations

import csv
import json
import logging
import time
from dataclasses import asdict
from pathlib import Path

from . import clips as clip_files
from . import corrections, features, output, progress, stopping, videostore
from .eval import labels as L
from .features.motion import Motion
from .features.occupancy import Occupancy
from .features.overhead_flow import OverheadFlow
from .features.scoreboard import Scoreboard
from .infer import infer
from .infer.scores import Card, cards
from .io.calibration import Calibration
from .io.video import GameVideo
from .model import Game, Throw

log = logging.getLogger(__name__)

# Raise this by one when a change makes the throws, ends, numbers or colours
# better: the web app then offers to re-run games made with an older method.
#   1  rules (also any result without an analysis.json)
#   2  solver
#   3  overhead slides
#   4  slides overrule a house clear found too early
#   5  ends are numbered from 1; practice long after the game isn't one
METHOD = 5
ANALYSIS = "analysis.json"
BOARD = "scoreboard.json"

CSV_FIELDS = ["end", "stone", "team", "time_s", "timestamp", "direction", "clip", "check", "flag"]


DETECTED = "detected.csv"


def analyse(video: str | Path, out_dir: str | Path, stones_per_end: int = 16,
            clips: bool = True, review: bool = True, labels: str | Path | None = None) -> Game:
    """labels: the sheet's manual corrections file, if it can have one. They
    are kept through a new analysis (see corrections.merge)."""
    video, out_dir = Path(video), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    log.info("motion and house stone counts for %s", video.name)
    vid, calib = GameVideo(video), Calibration.load(out_dir)
    progress.stage(progress.THROWS)
    with progress.part(0, 0.9):
        tracks = features.compute(vid, calib, [Motion(), OverheadFlow(), Occupancy()], out_dir)
    with progress.part(0.9, 1):
        game = Game(video, stones_per_end, infer(vid, tracks, calib, stones_per_end))
    vid.close()
    with stopping.protected():                      # from here on the old results are replaced
        rows, applied = corrections.bring_up_to_date(labels, detected(out_dir), game.throws)
        write_csv(game, out_dir / DETECTED)
        if rows is not None:
            log.info("applying manual corrections")
            game.throws = corrections.result(rows, game.throws, stones_per_end)
        progress.stage(progress.CLIPS)
        with clip_files.changing(out_dir), progress.part(0, 0.5):
            if clips:
                log.info("cutting clips")
                output.export_clips(game, out_dir / "clips")
            write_csv(game, out_dir / "throws.csv")
        _write_info(out_dir, method=METHOD, time=time.time(), stones_per_end=stones_per_end, corrections=applied)
        if review:
            with progress.part(0.5, 0.9):
                output.review_sheet(game, str(out_dir / "review.jpg"))
        for line in summary(game):
            log.info(line)
        log.info("reading the scoreboard")
        board_cards(out_dir)
    return game


def apply_corrections(out_dir: str | Path, labels: str | Path, stones_per_end: int, clips: bool = True) -> Game:
    """Rewrite the results of an analysed sheet with its manual corrections (or
    without, if the labels file is gone). Only clips whose stretch of video
    changed are cut again."""
    out_dir = Path(out_dir)
    if not (out_dir / DETECTED).exists():           # analysed before corrections were applied
        (out_dir / DETECTED).write_bytes((out_dir / "throws.csv").read_bytes())
    found, before = detected(out_dir), read_csv(out_dir / "throws.csv")
    with corrections.LOCK:
        applied = corrections.version(labels)
        rows = L.load(labels) if applied else None
    throws = found if rows is None else corrections.result(rows, found, stones_per_end)
    game = Game(out_dir / "game.mp4", stones_per_end, throws)
    for th in throws:
        th.clip = ""
    with clip_files.changing(out_dir):
        if clips:
            output.export_clips(game, out_dir / "clips", before)
        write_csv(game, out_dir / "throws.csv")
    _write_info(out_dir, corrections=applied)
    if (out_dir / "review.jpg").exists():
        output.review_sheet(game, str(out_dir / "review.jpg"))
    board_cards(out_dir)                            # while the video is here; only read again if the last throw changed
    return game


def detected(out_dir: str | Path) -> list[Throw]:
    """What the last analysis found, before manual corrections."""
    for name in (DETECTED, "throws.csv"):
        if (Path(out_dir) / name).exists():
            return read_csv(Path(out_dir) / name)
    return []


def board_cards(out_dir: str | Path) -> list[Card]:
    """The cards on the scoreboard around the game's last throw. Read once (it
    takes a few seconds, or a minute if the video has to be fetched) and kept in
    scoreboard.json; [] without a video."""
    out_dir = Path(out_dir)
    last = max((t.t for t in read_csv(out_dir / "throws.csv") if not t.suspect), default=None)
    made_for = {"version": Scoreboard.version, "last_throw": last}
    try:
        d = json.loads((out_dir / BOARD).read_text())
        if {k: d[k] for k in made_for} == made_for:
            return [Card(**c) for c in d["cards"]]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if last is None or not videostore.available(out_dir):
        return []
    with videostore.at_hand(out_dir), GameVideo(out_dir / "game.mp4") as video:
        up = cards(Scoreboard().compute(video, None, {"last_throw": last}))
    tmp = out_dir / (BOARD + ".tmp")
    tmp.write_text(json.dumps({**made_for, "cards": [asdict(c) for c in up]}) + "\n")
    tmp.replace(out_dir / BOARD)
    return up


def info(out_dir: str | Path) -> dict:
    """analysis.json: method, time, stones_per_end, and corrections (the
    version of the labels file applied, "" for none)."""
    try:
        d = json.loads((Path(out_dir) / ANALYSIS).read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_info(out_dir: Path, **changes):
    (out_dir / ANALYSIS).write_text(json.dumps({**info(out_dir), **changes}) + "\n")


def method_used(out_dir: str | Path) -> int:
    """Version of the method behind the results in out_dir (1 if not recorded)."""
    m = info(out_dir).get("method")
    return m if isinstance(m, int) else 1


def write_csv(game: Game, path: Path):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_FIELDS)
        for th in game.throws:
            w.writerow([th.end or "", th.stone or "", th.colour or "", f"{th.t:.1f}", th.timestamp,
                        th.toward, th.clip, th.check, th.flag])


def read_csv(path: str | Path) -> list[Throw]:
    """Throws from a throws.csv written by write_csv."""
    out = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            out.append(Throw(t=float(r["time_s"]), toward=r["direction"],
                             end=int(r["end"]) if r["end"] else None,
                             stone=int(r["stone"]) if r["stone"] else None,
                             colour=r["team"] or None, flag=r["flag"], check=r["check"], clip=r["clip"]))
    return out


def summary(game: Game) -> list[str]:
    out = []
    for end in game.ends:
        ts = end.throws
        out.append(f"end {end.number}: {len(ts)} throws toward the {end.toward[3:].replace('_', ' ')}, "
                   f"first stone {end.first_colour}, {ts[0].t / 60:.1f}-{ts[-1].t / 60:.1f} min")
    return out
