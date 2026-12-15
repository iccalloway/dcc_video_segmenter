"""Layer 4: what happened in a game, as plain data. See docs/architecture.md.

The detection code still passes throws around as dicts; `Game.from_dicts`
turns its result into this model, and everything written out (throws.csv,
the log summary) is read from the model.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

DIR_LABELS = {"to_scoreboard_end", "to_window_end"}
SUSPECT = "suspect"


@dataclass
class Throw:
    t: float                         # delivery time, seconds into the video
    toward: str                      # "to_scoreboard_end" | "to_window_end"
    end: int | None = None
    stone: int | None = None
    colour: str | None = None        # "red" | "yellow" | None (unknown)
    flag: str = ""                   # why this throw is doubtful
    check: str = ""                  # why its end needs a human look
    clip: str = ""                   # clip file name, when cut
    evidence: list = field(default_factory=list)   # filled from phase 2 on
    extra: dict = field(default_factory=dict)      # detector internals (lag, arrival, votes)

    @property
    def suspect(self) -> bool:
        return self.flag.startswith(SUSPECT)

    @property
    def timestamp(self) -> str:
        return f"{int(self.t // 60)}:{self.t % 60:04.1f}"


@dataclass
class End:
    number: int
    toward: str
    stones: int                      # stones per end: 16 fours, 10 doubles
    throws: list[Throw]

    @property
    def first_colour(self) -> str | None:
        """Colour of stone 1 (from the first throw seen and its number)."""
        th = self.throws[0]
        if th.colour is None or th.stone is None:
            return None
        other = {"red": "yellow", "yellow": "red"}
        return th.colour if th.stone % 2 else other[th.colour]


@dataclass
class Game:
    video: Path
    stones_per_end: int
    throws: list[Throw]              # every detected throw, in time order

    @property
    def kind(self) -> str:
        return "doubles" if self.stones_per_end == 10 else "fours"

    @property
    def ends(self) -> list[End]:
        """Ends of the game proper: groups not flagged as practice or partial."""
        out = []
        for e in sorted({th.end for th in self.throws if th.end is not None}):
            grp = [th for th in self.throws if th.end == e]
            if grp[0].suspect:
                continue
            out.append(End(e, grp[0].toward, self.stones_per_end, grp))
        return out

    @property
    def other(self) -> list[Throw]:
        """Throw-like events outside the game: practice, partial ends, next draw."""
        return [th for th in self.throws if th.suspect]

    _KNOWN = {"t", "dir", "end", "stone", "team", "flag", "check", "clip"}

    @classmethod
    def from_dicts(cls, throws: list[dict], video, stones_per_end: int) -> "Game":
        out = []
        for d in throws:
            if d["dir"] not in DIR_LABELS:
                raise ValueError(f"unknown direction {d['dir']!r}")
            out.append(Throw(t=d["t"], toward=d["dir"], end=d.get("end"), stone=d.get("stone"),
                             colour=d.get("team") or None, flag=d.get("flag", ""),
                             check=d.get("check", ""), clip=d.get("clip", ""),
                             extra={k: v for k, v in d.items() if k not in cls._KNOWN}))
        return cls(Path(video), stones_per_end, out)


# -- evidence: what a detector saw (layer 3 output) --------------------------

@dataclass
class Evidence:
    t_start: float                   # observed interval, seconds
    t_end: float
    toward: str | None               # direction of play it relates to, if any
    source: str                      # detector name
    confidence: float = 1.0
    t_release: float | None = None   # estimated release time (phase 6; None until fitted)
    release_sd: float | None = None


@dataclass
class MotionBurst(Evidence):
    """Sustained motion in the near band of an end camera. A delivery toward
    `toward` starts with one under the camera behind the thrower; the camera
    at the other end sees the stone and sweepers arrive later."""
    camera: str = ""


@dataclass
class HouseClear(Evidence):
    """A house overhead emptied of yellow handles after holding several: an
    end played toward that house is over."""
    house: str = ""
    base: float = 0.0                # the house's empty-sheet count level


@dataclass
class HandleColour(Evidence):
    """Colour read from the stone during the delivery."""
    colour: str | None = None        # "yellow" | "red" | None (tie / unseen)
    votes_yellow: int = 0
    votes_red: int = 0
