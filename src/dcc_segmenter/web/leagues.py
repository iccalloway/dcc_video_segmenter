"""The club's leagues: when they play and by which rules.

Edited in the web app and kept in <output_dir>/leagues.json; until that's saved
once, DEFAULTS are used. The Streams page marks their draws, and a game follows
its league's free guard zone rule unless it has one of its own. (A [[league]] in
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
from pydantic import BaseModel, Field, StringConstraints, ValidationError, field_validator, model_validator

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


def load(f: Path) -> list[League]:
    try:
        return Leagues.model_validate_json(f.read_text()).leagues
    except FileNotFoundError:
        return DEFAULTS
    except (OSError, ValidationError) as e:
        log.warning("%s can't be read, so the standard leagues are used: %s", f, e)
        return DEFAULTS


def find(leagues: list[League], start: dt.datetime, stones_per_end: int, name: str = "") -> League | None:
    """The league a game was played in, by its draw time. Its name decides between two at once."""
    def off(x: League) -> float:
        return min(abs((dt.datetime.combine(start.date(), dt.time.fromisoformat(t)) - start).total_seconds())
                   for t in x.times)

    found = [x for x in leagues if x.weekday == start.weekday() and x.stones_per_end == stones_per_end
             and off(x) <= NEAR]
    return min(found, key=lambda x: (not name.lower().startswith(x.name.lower()), off(x)), default=None)


def add_league_routes(app: FastAPI, path: Path) -> None:
    lock = threading.Lock()

    @app.get("/api/leagues")
    def leagues() -> list[League]:
        return load(path)

    @app.put("/api/leagues")
    def save(body: Leagues) -> list[League]:
        with lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(body.model_dump(), indent=1))
            tmp.replace(path)
        return body.leagues
