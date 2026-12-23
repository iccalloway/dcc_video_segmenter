"""Possible throws: every motion burst behind the thrower, in the direction of
play, that something followed at the far end. Nothing is ruled out here for
being too close to another or too weak: the solver decides that, seeing the
whole end.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..model import MotionBurst
from .ends import FPS, Play, local_lag

LAG_MIN, LAG_MAX = 3.0, 16.0   # s between a throw's near and far bursts
MIN_ARRIVAL = 0.2              # least target-house motion after a throw
STRONG_ARRIVAL = 0.4           # enough on its own when the far camera saw nothing


@dataclass
class Candidate:
    t: float                   # start of the burst: the delivery time
    toward: str
    arrival: float             # target-house overhead motion 8-30 s later
    lag: float | None          # s to the far camera's burst; None if it saw nothing
    agrees: bool               # motion around it runs in the direction of play
    power: float               # near-camera motion over its first 5 s
    burst: MotionBurst | None = None
    votes_yellow: int = 0      # frames showing the delivered stone in each colour
    votes_red: int = 0

    @property
    def seen(self) -> str | None:
        """Colour read from the stone during the delivery."""
        y, r = self.votes_yellow, self.votes_red
        return "yellow" if y > r else "red" if r > y else None

    @property
    def certainty(self) -> float:
        """0..1: how clear-cut that reading is."""
        y, r = self.votes_yellow, self.votes_red
        return abs(y - r) / (y + r) * min(1.0, (y + r) / 3) if y + r else 0.0


def find(motion, bursts: list[MotionBurst], play: Play, blue, red) -> list[Candidate]:
    """motion: the motion track's array; blue, red: smoothed near-band motion."""
    # overhead motion of each target house (cols 4-6 over_blue, 7-9 over_red)
    over = {"to_scoreboard_end": motion[:, 4:7].sum(1), "to_window_end": motion[:, 7:10].sum(1)}
    near = {"to_scoreboard_end": blue, "to_window_end": red}
    out = []
    for b in sorted(bursts, key=lambda b: b.t_start):
        t = b.t_start
        if play.toward(t) != b.toward:
            continue
        # far camera active 3-16 s later: a burst starting then, or one already
        # running (doubles: the skip stands in the far house)
        lags = [max(f.t_start - t, LAG_MIN) for f in bursts if f.toward != b.toward
                and f.t_start <= t + LAG_MAX and f.t_end >= t + LAG_MIN]
        arrival = float(over[b.toward][int((t + 8) * FPS):int((t + 30) * FPS)].sum() / FPS)
        if arrival < MIN_ARRIVAL or (not lags and arrival < STRONG_ARRIVAL):
            continue
        i = int(t * FPS)
        out.append(Candidate(t=t, toward=b.toward, arrival=arrival, lag=lags[0] if lags else None,
                             agrees=(local_lag(blue, red, t) > 0) == (b.toward == "to_scoreboard_end"),
                             power=float(np.mean(near[b.toward][i:i + 5 * FPS])), burst=b))
    return out
