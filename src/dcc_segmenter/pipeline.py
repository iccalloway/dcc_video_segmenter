"""Analyse one sheet's game video: throws, teams, clips.

Writes into out_dir:
  throws.csv    one row per throw (end, stone, team, time, direction, clip, check, flag)
  clips/        E<end>_S<stone>_<team>.mp4, one per throw
  review.jpg    per throw: the delivery and the target house afterwards
  features/     cached feature tracks (delete to recompute); older
                motion.npy / occupancy.npy files are adopted if present
  analysis.json version of the method that made the results, and when
  calibration.json   per-sheet calibration, when there is one
"""
from __future__ import annotations

import csv
import json
import logging
import shutil
import time
from pathlib import Path

from . import features, output
from .features.motion import Motion
from .features.occupancy import Occupancy
from .features.overhead_flow import OverheadFlow
from .infer import infer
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
METHOD = 4
ANALYSIS = "analysis.json"

CSV_FIELDS = ["end", "stone", "team", "time_s", "timestamp", "direction", "clip", "check", "flag"]


def analyse(video: str | Path, out_dir: str | Path, stones_per_end: int = 16,
            clips: bool = True, review: bool = True) -> Game:
    video, out_dir = Path(video), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    log.info("motion and house stone counts for %s", video.name)
    vid, calib = GameVideo(video), Calibration.load(out_dir)
    tracks = features.compute(vid, calib, [Motion(), OverheadFlow(), Occupancy()], out_dir)
    game = Game(video, stones_per_end, infer(vid, tracks, calib, stones_per_end))
    vid.close()
    if clips:
        log.info("cutting clips")
        fresh = out_dir / "clips.new"           # the old clips stay until all new ones are cut
        shutil.rmtree(fresh, ignore_errors=True)
        output.export_clips(game, str(fresh))
        clip_dir = out_dir / "clips"
        clip_dir.mkdir(exist_ok=True)
        for old in clip_dir.glob("*.mp4"):      # names change when labels change
            old.unlink()
        for new in fresh.iterdir():
            new.rename(clip_dir / new.name)
        fresh.rmdir()
    write_csv(game, out_dir / "throws.csv")
    (out_dir / ANALYSIS).write_text(json.dumps(
        {"method": METHOD, "time": time.time(), "stones_per_end": stones_per_end}) + "\n")
    if review:
        output.review_sheet(game, str(out_dir / "review.jpg"))
    for line in summary(game):
        log.info(line)
    return game


def method_used(out_dir: str | Path) -> int:
    """Version of the method behind the results in out_dir (1 if not recorded)."""
    try:
        return int(json.loads((Path(out_dir) / ANALYSIS).read_text())["method"])
    except (OSError, ValueError, KeyError, TypeError):
        return 1


def write_csv(game: Game, path: Path):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_FIELDS)
        for th in game.throws:
            w.writerow([th.end, th.stone, th.colour or "", f"{th.t:.1f}", th.timestamp,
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
