"""Motion bursts in the near band of each end camera (moved from segment.py,
unchanged)."""
from __future__ import annotations

import numpy as np

from ..model import MotionBurst
from .base import Detector

FPS = 5
BURST_TH, BURST_MIN, BURST_GAP = 0.03, 1.0, 1.5
# the camera behind the thrower for each direction: its near (bottom) band
NEAR_BAND = {"to_scoreboard_end": "end_blue_bottom", "to_window_end": "end_red_bottom"}


def smooth(x, n=FPS):
    return np.convolve(x, np.ones(n) / n, "same")


def bursts(x):
    """Return [(start_s, end_s)] of contiguous runs above threshold."""
    on = x > BURST_TH
    edges = np.flatnonzero(np.diff(np.r_[0, on.astype(int), 0]))
    runs = [[s / FPS, e / FPS] for s, e in zip(edges[::2], edges[1::2])]
    merged = []
    for r in runs:
        if merged and r[0] - merged[-1][1] < BURST_GAP:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    return [r for r in merged if r[1] - r[0] >= BURST_MIN]


class MotionBursts(Detector):
    name = "motion_bursts"
    needs = ("motion",)

    def detect(self, feats, calib):
        m = feats["motion"]
        out = []
        for toward, col in NEAR_BAND.items():
            for s, e in bursts(smooth(m.col(col))):
                out.append(MotionBurst(t_start=s, t_end=e, toward=toward, source=self.name,
                                       camera=col.rsplit("_", 1)[0]))
        return out
