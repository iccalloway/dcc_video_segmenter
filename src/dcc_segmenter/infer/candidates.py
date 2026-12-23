"""Possible throws, in the direction of play: every motion burst in front of
the delivery-end camera that something followed at the far end, and every
slide seen from above without such a burst (in doubles, with no sweepers,
some throws leave none). Nothing is ruled out here for being too close to
another or too weak: the solver decides that, seeing the whole end.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..model import Evidence, MotionBurst, Slide
from .ends import FPS, Play, local_lag

LAG_MIN, LAG_MAX = 3.0, 16.0   # s between a throw's near and far bursts
MIN_ARRIVAL = 0.2              # least target-house motion after a throw
STRONG_ARRIVAL = 0.4           # enough on its own when the far camera saw nothing
SLIDE_BEFORE, SLIDE_AFTER = 7.0, 2.0   # s from a throw's burst to its slide's start


@dataclass
class Candidate:
    t: float                   # the delivery: start of the burst, or the slide's release
    toward: str
    arrival: float             # target-house overhead motion 8-30 s later
    lag: float | None          # s to the far camera's burst; None if it saw nothing
    agrees: bool               # motion around it runs in the direction of play
    power: float               # near-camera motion over its first 5 s
    burst: MotionBurst | None = None
    slide: Slide | None = None
    votes_yellow: int = 0      # frames showing the delivered stone in each colour
    votes_red: int = 0

    @property
    def seen(self) -> str | None:
        """Colour read from the stone during the delivery."""
        y, r = self.votes_yellow, self.votes_red
        return "yellow" if y > r else "red" if r > y else None

    @property
    def evidence(self) -> list[Evidence]:
        return [e for e in (self.slide, self.burst) if e is not None]

    @property
    def certainty(self) -> float:
        """0..1: how clear-cut that reading is."""
        y, r = self.votes_yellow, self.votes_red
        return abs(y - r) / (y + r) * min(1.0, (y + r) / 3) if y + r else 0.0


def find(motion, bursts: list[MotionBurst], slides: list[Slide], play: Play, blue, red) -> list[Candidate]:
    """motion: the motion track's array; blue, red: smoothed near-band motion."""
    # overhead motion of each target house (cols 4-6 over_blue, 7-9 over_red)
    over = {"to_scoreboard_end": motion[:, 4:7].sum(1), "to_window_end": motion[:, 7:10].sum(1)}
    near = {"to_scoreboard_end": blue, "to_window_end": red}

    def candidate(t, toward, **seen):
        i = int(t * FPS)
        return Candidate(t=t, toward=toward,
                         arrival=float(over[toward][int((t + 8) * FPS):int((t + 30) * FPS)].sum() / FPS),
                         agrees=(local_lag(blue, red, t) > 0) == (toward == "to_scoreboard_end"),
                         power=float(np.mean(near[toward][i:i + 5 * FPS])), **seen)

    out = []
    for b in sorted(bursts, key=lambda b: b.t_start):
        t = b.t_start
        if play.toward(t) != b.toward:
            continue
        # far camera active 3-16 s later: a burst starting then, or one already
        # running (doubles: the skip stands in the far house)
        lags = [max(f.t_start - t, LAG_MIN) for f in bursts if f.toward != b.toward
                and f.t_start <= t + LAG_MAX and f.t_end >= t + LAG_MIN]
        c = candidate(t, b.toward, lag=lags[0] if lags else None, burst=b)
        if c.arrival >= (MIN_ARRIVAL if lags else STRONG_ARRIVAL):
            out.append(c)
    # a slide in the last 10 s: too late to see anything of the throw
    return attach(out, slides, play, candidate, end=len(blue) / FPS - 10)


def attach(cands: list[Candidate], slides: list[Slide], play: Play, make, end: float) -> list[Candidate]:
    """Give each slide to the burst it belongs with, or make it a candidate of
    its own with make(t, toward, lag=, slide=)."""
    out = list(cands)
    for s in slides:
        if play.toward(s.t_start) != s.toward or s.t_release > end:
            continue
        beside = [c for c in out if c.burst and c.slide is None and c.toward == s.toward
                  and -SLIDE_BEFORE <= s.t_start - c.t <= SLIDE_AFTER]
        if beside:
            min(beside, key=lambda c: abs(c.t - s.t_release)).slide = s
        else:
            out.append(make(s.t_release, s.toward, lag=None, slide=s))
    return sorted(out, key=lambda c: c.t)
