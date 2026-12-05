"""Analyse one sheet's game video: throws, teams, clips.

Writes into out_dir:
  throws.csv    one row per throw (end, stone, team, time, direction, clip, check, flag)
  clips/        E<end>_S<stone>_<team>.mp4, one per throw
  review.jpg    per throw: the delivery and the target house afterwards
  motion.npy, occupancy.npy   cached features (delete to recompute)
"""
from __future__ import annotations

import csv
import logging
from pathlib import Path

import numpy as np

from . import motion, segment, teams

log = logging.getLogger(__name__)

CSV_FIELDS = ["end", "stone", "team", "time_s", "timestamp", "direction", "clip", "check", "flag"]


def _cached(path: Path, compute):
    if path.exists():
        return np.load(path)
    arr = compute()
    np.save(path, arr)
    return arr


def analyse(video: str | Path, out_dir: str | Path, stones_per_end: int = 16,
            clips: bool = True) -> list[dict]:
    video, out_dir = Path(video), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    log.info("extracting motion from %s", video.name)
    mot = _cached(out_dir / "motion.npy", lambda: motion.extract(video))
    log.info("counting stones in the houses")
    occ = _cached(out_dir / "occupancy.npy", lambda: teams.occupancy(str(video)))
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
    write_csv(throws, out_dir / "throws.csv")
    segment.review_sheet(str(video), throws, str(out_dir / "review.jpg"))
    for line in summary(throws):
        log.info(line)
    return throws


def write_csv(throws, path: Path):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_FIELDS)
        for th in throws:
            ts = f"{int(th['t'] // 60)}:{th['t'] % 60:04.1f}"
            w.writerow([th["end"], th["stone"], th.get("team") or "", f"{th['t']:.1f}", ts,
                        th["dir"], th.get("clip", ""), th.get("check", ""), th["flag"]])


def summary(throws) -> list[str]:
    other = {"red": "yellow", "yellow": "red"}
    out = []
    for e in sorted({th["end"] for th in throws}):
        ts = [th for th in throws if th["end"] == e]
        if ts[0]["flag"].startswith("suspect"):
            continue
        first = ts[0].get("team") if ts[0]["stone"] % 2 else other.get(ts[0].get("team"))
        out.append(f"end {e}: {len(ts)} throws toward the {ts[0]['dir'][3:].replace('_', ' ')}, "
                   f"first stone {first}, {ts[0]['t'] / 60:.1f}-{ts[-1]['t'] / 60:.1f} min")
    return out
