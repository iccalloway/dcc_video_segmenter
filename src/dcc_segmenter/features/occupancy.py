"""Yellow stone handles in each house overhead every 5 s (moved from
teams.occupancy, unchanged).

Columns: n_scoreboard_house (over_blue), n_window_house (over_red). Pixels
yellow in most samples (e.g. Sheet 4's lime four-foot ring) are static
paint, not stones, and are masked out.
"""
from __future__ import annotations

from fractions import Fraction

import numpy as np

from ..io.layout import crop
from .base import FeatureTrack, FrameFeature

STEP = 5          # s between samples
WIDTH = 960       # decode width; height keeps the aspect ratio
# stone handles: hue 27-31, sat 150+. Sheet 4's lime four-foot paint is hue
# ~36, sat ~125, so the range stops short of it.
YELLOW_LO, YELLOW_HI = (18, 140, 120), (33, 255, 255)
HOUSES = ("over_blue", "over_red")
COLUMNS = ["n_scoreboard_house", "n_window_house"]


def handle_blobs(mask, k):
    """Connected yellow blobs of handle size (areas calibrated at 355 px panel height, scaled by k)."""
    import cv2
    m = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    n, _, stats, cent = cv2.connectedComponentsWithStats(m)
    return [cent[i] for i in range(1, n) if 12 * k <= stats[i, cv2.CC_STAT_AREA] <= 220 * k]


class Occupancy(FrameFeature):
    name = "occupancy"
    version = 1
    legacy = "occupancy.npy"
    columns = COLUMNS

    def decode(self, video):
        w0, h0 = video.size
        return Fraction(1, STEP), (WIDTH, int(round(WIDTH * h0 / w0 / 2) * 2)), False

    def init(self, video, calib):
        self.masks = {h: [] for h in HOUSES}

    def update(self, t, f):
        import cv2
        for house in HOUSES:
            hsv = cv2.cvtColor(crop(f, house), cv2.COLOR_BGR2HSV)
            self.masks[house].append(cv2.inRange(hsv, YELLOW_LO, YELLOW_HI) > 0)

    def finalize(self):
        cols = []
        for house in HOUSES:
            ms = self.masks[house]
            if not ms:
                return FeatureTrack.from_array(np.zeros((0, 3)), COLUMNS, step=STEP)
            static = np.mean(ms, axis=0) > 0.5
            k = (ms[0].shape[0] / 355) ** 2
            cols.append([len(handle_blobs(m & ~static, k)) for m in ms])
        self.masks = {}
        t = np.arange(len(cols[0])) * STEP
        return FeatureTrack.from_array(np.column_stack([t, cols[0], cols[1]]), COLUMNS, step=STEP)
