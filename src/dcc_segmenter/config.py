"""Read a games config (TOML).

A config lists games to process and, optionally, settings:

    [settings]                      # all optional
    output_dir = "games"            # relative to the current directory
    channel = "https://www.youtube.com/@detroitcurlingclub/streams"
    preroll_min = 15                # start the cut this early (games start early)
    settle_min = 15                 # wait this long after a game before fetching it
    max_age_days = 21               # stop retrying a game after this
    clips = true                    # cut one video clip per throw
    video_store = "r2:dcc-games"    # keep full videos and a backup of results here ("" = only on disk)
    keep_days = 14                  # then remove videos and clips from the disk after this (0 = never)

    [[draw]]                        # one game
    name = "Thursday Competitive"
    start = "2026-12-03T19:00"      # draw start, local time
    sheet = 2                       # a number, "1,3", or "all"
    stones_per_end = 16             # 16 fours (default), 10 doubles
    duration_min = 135              # minutes from draw start (default 135)
    preroll_min = 20                # per-game override

    [[league]]                      # weekly; the last `lookback_days` occurrences
    name = "Tuesday Evening"
    weekday = "tue"
    time = "19:00"
    sheet = 3
"""
from __future__ import annotations

import datetime as dt
import logging
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)
DAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


RETIRED = {"upload", "upload_video"}       # ignored, so that older configs still work


@dataclass
class Settings:
    output_dir: Path = Path("games")
    labels_dir: Path = Path("labels")   # hand-checked throws (the web app's Manual corrections tab)
    channel: str = "https://www.youtube.com/@detroitcurlingclub/streams"
    preroll_min: float = 15
    settle_min: float = 15
    max_age_days: float = 21
    lookback_days: int = 14
    clips: bool = True
    video_store: str = ""         # rclone remote and bucket for videos and backups (videostore.py, backup.py); "" = off
    keep_days: float = 0          # with video_store: free the disk after this many days (tidy.py); 0 = never


@dataclass
class Game:
    name: str
    start: dt.datetime
    sheets: list[int] | None      # None = every sheet that streamed
    stones_per_end: int = 16
    duration_min: float = 135
    preroll_min: float = 15

    @property
    def end(self) -> dt.datetime:
        return self.start + dt.timedelta(minutes=self.duration_min)

    @property
    def folder(self) -> str:
        slug = re.sub(r"[^A-Za-z0-9]+", "-", self.name).strip("-")
        return f"{self.start:%Y-%m-%d_%H%M}_{slug}"


def _sheets(value) -> list[int] | None:
    s = str(value if value is not None else "all").strip().lower()
    return None if s == "all" else [int(x) for x in s.split(",")]


def load(path: str | Path, now: dt.datetime | None = None) -> tuple[Settings, list[Game]]:
    path = Path(path)
    cfg = tomllib.loads(path.read_text())
    now = now or dt.datetime.now()
    st = cfg.get("settings", {})
    if old := [k for k in st if k in RETIRED]:
        log.warning("%s: %s isn't used any more; video_store keeps videos and backups now", path, " and ".join(old))
        st = {k: v for k, v in st.items() if k not in RETIRED}
    unknown = set(st) - set(Settings.__dataclass_fields__)
    if unknown:
        raise ValueError(f"{path}: unknown setting(s) {sorted(unknown)}")
    settings = Settings(**{k: (Path(v) if k in ("output_dir", "labels_dir") else v) for k, v in st.items()})

    def game(e, start):
        return Game(name=e["name"], start=start, sheets=_sheets(e.get("sheet")),
                    stones_per_end=int(e.get("stones_per_end", 16)),
                    duration_min=float(e.get("duration_min", 135)),
                    preroll_min=float(e.get("preroll_min", settings.preroll_min)))

    games = [game(d, dt.datetime.fromisoformat(d["start"])) for d in cfg.get("draw", [])]
    for lg in cfg.get("league", []):
        h, m = map(int, lg["time"].split(":"))
        wd = DAYS[lg["weekday"][:3].lower()]
        for back in range(settings.lookback_days + 1):
            day = (now - dt.timedelta(days=back)).date()
            if day.weekday() == wd:
                games.append(game(lg, dt.datetime.combine(day, dt.time(h, m))))
    for g in games:
        if g.stones_per_end not in (10, 16):
            raise ValueError(f"{g.name}: stones_per_end must be 16 (fours) or 10 (doubles)")
    return settings, sorted(games, key=lambda g: g.start)
