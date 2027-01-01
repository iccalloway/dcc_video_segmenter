"""The club's leagues: when they play and by which rules.

Edited in the web app and kept in <output_dir>/leagues.json; until that's saved
once, DEFAULTS are used. The Streams page marks their draws, and a game follows
its league's free guard zone rule unless it has one of its own. Leagues that don't
play on some day are in cancelled_leagues.json next to it, by date. (A [[league]] in
a config file is something else: one team's weekly game, processed by itself.)
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import threading
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI
from pydantic import BaseModel, Field, StringConstraints, TypeAdapter, ValidationError, field_validator, model_validator

log = logging.getLogger(__name__)
NEAR = 30 * 60                     # s a game's start may be off its league's draw time

Rule = Literal["four", "five", "doubles", "off"]


class League(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    weekday: int = Field(ge=0, le=6, description="0 is Monday")
    times: list[Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]] = Field(
        min_length=1, max_length=12, description="draw times, HH:MM, club time")
    stones_per_end: Literal[16, 10] = 16
    rule: Rule = "four"
    duration_min: int | None = Field(default=None, ge=30, le=300)
    preroll_min: int | None = Field(default=None, ge=0, le=60)

    @field_validator("times")
    @classmethod
    def in_order(cls, v):
        return sorted(set(v))


class Leagues(BaseModel):
    leagues: list[League] = Field(max_length=50)

    @model_validator(mode="after")
    def names_differ(self):
        names = [x.name.lower() for x in self.leagues]
        if twice := next((x.name for x in self.leagues if names.count(x.name.lower()) > 1), None):
            raise ValueError(f"Two leagues are called {twice}")
        return self


# the club's 2026-27 leagues, juniors left out
DEFAULTS = [
    League(name="Sunday Social", weekday=6, times=["16:45", "19:00"]),
    League(name="Tutors League", weekday=6, times=["21:00"]),
    League(name="Monday Ladies", weekday=0, times=["17:00", "18:45"]),
    League(name="Monday Open", weekday=0, times=["20:30"]),
    League(name="Royal Order of Curlers", weekday=1, times=["10:00"]),
    League(name="Tuesday Men's", weekday=1, times=["17:45", "20:15"]),
    League(name="Wednesday Doubles", weekday=2, times=["07:00"], stones_per_end=10, rule="doubles"),
    League(name="Andrews League", weekday=2, times=["10:00"]),
    League(name="Wednesday Premium Doubles", weekday=2, times=["17:30", "18:45"], stones_per_end=10, rule="doubles"),
    League(name="Skip's Choice", weekday=2, times=["20:30"]),
    League(name="Thursday Men's", weekday=3, times=["13:00"]),
    League(name="Thursday Competitive", weekday=3, times=["16:45", "19:00", "21:15"]),
    League(name="Skip's Ladder", weekday=4, times=["18:00"]),
    League(name="Friday Mixed", weekday=4, times=["20:15"]),
    League(name="Friday Open", weekday=4, times=["22:15"]),
]


class Cancel(BaseModel):
    leagues: list[Annotated[str, StringConstraints(min_length=1, max_length=80)]] = Field(max_length=50)
    cancelled: bool


def load_cancelled(f: Path) -> dict[str, list[str]]:
    """Date (YYYY-MM-DD) -> the names of the leagues that don't play that day."""
    try:
        return TypeAdapter(dict[str, list[str]]).validate_json(f.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValidationError) as e:
        log.warning("%s can't be read, so no league is taken to be cancelled: %s", f, e)
        return {}


def load(f: Path) -> list[League]:
    try:
        return Leagues.model_validate_json(f.read_text()).leagues
    except FileNotFoundError:
        return DEFAULTS
    except (OSError, ValidationError) as e:
        log.warning("%s can't be read, so the standard leagues are used: %s", f, e)
        return DEFAULTS


def find(leagues: list[League], start: dt.datetime, stones_per_end: int, name: str = "",
         cancelled: dict[str, list[str]] | None = None) -> League | None:
    """The league a game was played in, by its draw time. Its name decides between two at once."""
    off_today = (cancelled or {}).get(start.date().isoformat(), [])

    def off(x: League) -> float:
        return min(abs((dt.datetime.combine(start.date(), dt.time.fromisoformat(t)) - start).total_seconds())
                   for t in x.times)

    found = [x for x in leagues if x.weekday == start.weekday() and x.stones_per_end == stones_per_end
             and off(x) <= NEAR and x.name not in off_today]
    return min(found, key=lambda x: (not name.lower().startswith(x.name.lower()), off(x)), default=None)


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(path)


def add_league_routes(app: FastAPI, path: Path, cancelled_path: Path) -> None:
    lock = threading.Lock()

    @app.get("/api/leagues")
    def leagues() -> list[League]:
        return load(path)

    @app.put("/api/leagues")
    def save(body: Leagues) -> list[League]:
        with lock:
            _write(path, body.model_dump())
        return body.leagues

    @app.get("/api/leagues/cancelled")
    def cancelled() -> dict[str, list[str]]:
        return load_cancelled(cancelled_path)

    @app.put("/api/leagues/cancelled/{date}")
    def cancel(date: dt.date, body: Cancel) -> dict[str, list[str]]:
        """Cancel leagues on one day, or have them play after all."""
        with lock:
            days = load_cancelled(cancelled_path)
            names = set(days.pop(date.isoformat(), []))
            names = names | set(body.leagues) if body.cancelled else names - set(body.leagues)
            if names:
                days[date.isoformat()] = sorted(names)
            _write(cancelled_path, dict(sorted(days.items())))
        return days
