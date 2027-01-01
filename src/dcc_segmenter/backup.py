"""Back up what the video store doesn't have yet: results, corrections and leagues.

With `video_store` set, these go to the same bucket as the videos (videostore.py):

    results/games/<game folder>/sheet<N>/   throws.csv, review.jpg, shots/, ...
    results/games/leagues.json              the league settings
    results/games/cancelled_leagues.json    the days they don't play
    results/labels/                         the manual corrections
    replaced/<time>/...                     earlier versions of any of them

Nothing is ever deleted there. Clips and cached features aren't included, as
they can be made again from the video. `restore` brings it all back, on a new
server for example; videos stay in the store and are played from there.
"""
from __future__ import annotations

import datetime as dt
import logging
import subprocess
from pathlib import Path

from . import config, videostore

log = logging.getLogger(__name__)
GAMES = ["- upload.json", "- wanted.json", "+ /leagues.json", "+ /cancelled_leagues.json",
         "+ /*/DONE", "+ /*/GAVE_UP", "+ /*/sheet*/*.json", "+ /*/sheet*/*.csv",
         "+ /*/sheet*/review.jpg", "+ /*/sheet*/shots/*.json", "- **"]
LABELS = ["+ /*.csv", "- **"]
LOCAL = ["leagues.json", "cancelled_leagues.json", "*/DONE", "*/GAVE_UP", "*/sheet*/*.json", "*/sheet*/*.csv", "*/sheet*/review.jpg",
         "*/sheet*/shots/*.json"]                        # GAMES, as patterns for glob


def _parts(settings: config.Settings) -> list[tuple[str, Path, list[str]]]:
    return [("games", Path(settings.output_dir), GAMES), ("labels", Path(settings.labels_dir), LABELS)]


def _filters(rules: list[str]) -> list[str]:
    return [arg for r in rules for arg in ("--filter", r)]


def _store(settings: config.Settings) -> str:
    return settings.video_store.rstrip("/")


def state(settings: config.Settings) -> frozenset:
    """Changes whenever something does that belongs in the backup."""
    found = []
    for f in [*(f for p in LOCAL for f in Path(settings.output_dir).glob(p)), *Path(settings.labels_dir).glob("*.csv")]:
        try:
            s = f.stat()
            found.append((str(f), s.st_size, s.st_mtime_ns))
        except OSError:                                  # replaced just now
            continue
    return frozenset(found)


def back_up(settings: config.Settings, dry_run=False) -> bool:
    """Copy what's new or changed. True on success."""
    if not settings.video_store:
        return False
    stamp, ok = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S"), True
    for name, here, rules in _parts(settings):
        if not here.is_dir():
            continue
        try:
            videostore.rclone("copy", str(here), f"{_store(settings)}/results/{name}", "--checksum",
                              "--backup-dir", f"{_store(settings)}/replaced/{stamp}/{name}",
                              *_filters(rules), *(["--dry-run"] if dry_run else []), timeout=3600)
        except videostore.StoreError as e:
            log.error("  backing up %s failed: %s", name, e)
            ok = False
    if ok:
        log.info("backup: results and corrections %s %s/results", "would go to" if dry_run else "are in", _store(settings))
    return ok


def restore(settings: config.Settings, replace=False) -> list[str]:
    """Bring back what's missing here. Files that are here but differ are left
    alone and returned, or with `replace` also brought back, keeping the ones
    that were here under another name. Raises StoreError."""
    stamp, differ = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S"), []
    for name, here, rules in _parts(settings):
        there = f"{_store(settings)}/results/{name}"
        if not videostore.rclone("lsf", there, "--max-depth", "1", *videostore.QUICK, timeout=60, missing_ok=True):
            log.info("nothing backed up in %s", there)
            continue
        here.mkdir(parents=True, exist_ok=True)
        videostore.rclone("copy", there, str(here), "--checksum", *_filters(rules),
                          *(["--suffix", f".before-restore-{stamp}"] if replace else ["--ignore-existing"]), timeout=3600)
        if not replace:
            out = videostore.rclone("check", there, str(here), "--one-way", "--differ", "-", *_filters(rules),
                                    timeout=3600, run=_check)
            differ += [f"{name}/{line}" for line in out.splitlines() if line]
        log.info("restored %s from %s", here, there)
    return differ


def _check(cmd, **kw):
    """`rclone check` fails when files differ, which is what's being asked."""
    r = subprocess.run(cmd, **kw)
    return subprocess.CompletedProcess(cmd, 0, r.stdout, r.stderr) if r.returncode == 1 and "differences found" in r.stderr else r
