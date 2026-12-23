"""Analyse one sheet's game video: throws, teams, clips.

Writes into out_dir:
  throws.csv    one row per throw (end, stone, team, time, direction, clip, check, flag)
  clips/        E<end>_S<stone>_<team>.mp4, one per throw
  review.jpg    per throw: the delivery and the target house afterwards
  features/     cached feature tracks (delete to recompute); older
                motion.npy / occupancy.npy files are adopted if present
  calibration.json   per-sheet calibration, when there is one
"""
from __future__ import annotations

import csv
import logging
from pathlib import Path

from . import features, segment, teams
from .features.motion import Motion
from .features.occupancy import Occupancy
from .io.calibration import Calibration
from .io.video import GameVideo
from .model import Game, Throw

log = logging.getLogger(__name__)

CSV_FIELDS = ["end", "stone", "team", "time_s", "timestamp", "direction", "clip", "check", "flag"]


def analyse(video: str | Path, out_dir: str | Path, stones_per_end: int = 16,
            clips: bool = True) -> list[dict]:
    video, out_dir = Path(video), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    log.info("motion and house stone counts for %s", video.name)
    tracks = features.compute(GameVideo(video), Calibration.load(out_dir), [Motion(), Occupancy()], out_dir)
    mot, occ = tracks["motion"].as_array(), tracks["occupancy"].as_array()
    throws = segment.detect(mot, stones_per_end, occ)
    log.info("reading stone colours (%d throws)", len(throws))
    teams.assign_teams(str(video), throws, stones_per_end)
    segment.label_checks(throws, stones_per_end)
    if clips:
        clip_dir = out_dir / "clips"
        for old in clip_dir.glob("*.mp4"):      # names change when labels change
            old.unlink()
        log.info("cutting clips")
        segment.export_clips(str(video), throws, str(clip_dir), stones_per_end)
    game = Game.from_dicts(throws, video, stones_per_end)
    write_csv(game, out_dir / "throws.csv")
    segment.review_sheet(game, str(out_dir / "review.jpg"))
    for line in summary(game):
        log.info(line)
    return throws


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
