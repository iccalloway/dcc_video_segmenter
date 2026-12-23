"""Delivery slides, from the overhead of the house the thrower slides through.

A slide is a wave of movement away from the hack that starts at the hack edge
and crosses the overhead's zones in order within a few seconds. Walking is
slower or doesn't start at the hack; sweepers and stones arriving move the
other way.
"""
from __future__ import annotations

import numpy as np

from ..features.overhead_flow import FPS, ZONES
from ..io.layout import DELIVERY_HOUSE
from ..model import Slide
from .base import Detector

# per zone: earliest and latest start after the first zone's (s), least flow
WINDOW = [(0.0, 0.0), (0.0, 1.6), (0.2, 2.6), (0.4, 3.6)]
LEAST = [150, 600, 1500, 1000]
QUIET = 5.0            # s after a slide in which no other starts
RELEASE = 2.5          # s from the slide's start to where the end camera sees the throw begin


def find(away: np.ndarray) -> list[tuple[int, int, float]]:
    """(first sample, last sample, strength >= 1) of each slide; away: (N, zones)."""
    sm = np.maximum(away, np.vstack([away[1:], away[-1:]])) if len(away) else away
    out, i, n = [], 0, len(sm)
    while i < n:
        peaks, last = [sm[i, 0]], i
        if peaks[0] >= LEAST[0]:
            for z in range(1, len(ZONES)):
                lo = max(last, i + int(WINDOW[z][0] * FPS))
                hi = min(n, i + int(WINDOW[z][1] * FPS) + 1)
                if lo >= hi:
                    break
                j = lo + int(np.argmax(sm[lo:hi, z]))
                if sm[j, z] < LEAST[z]:
                    break
                peaks.append(sm[j, z])
                last = j
            if len(peaks) == len(ZONES):
                out.append((i, last, float(min(p / least for p, least in zip(peaks, LEAST)))))
                i = last + int(QUIET * FPS)
                continue
        i += 1
    return out


class Slides(Detector):
    name = "slide"
    needs = ("overhead_flow",)

    def detect(self, feats, calib):
        tr = feats["overhead_flow"]
        out = []
        for toward, house in DELIVERY_HOUSE.items():
            away = np.column_stack([tr.col(f"{house}_away{z}") for z in range(len(ZONES))])
            for i, last, strength in find(away):
                t = float(tr.t[i])
                out.append(Slide(t_start=t, t_end=float(tr.t[last]), toward=toward, source=self.name,
                                 t_release=t + RELEASE, house=house, strength=strength))
        return sorted(out, key=lambda s: s.t_start)
