"""Per-panel motion at 5 fps (moved from motion.py, unchanged).

Columns, panel order as in io.layout.PANELS:
  <panel>_top/_mid/_bottom   fraction of changed pixels in each third
  end_blue_cy, end_red_cy     motion-weighted vertical centroid of changed
      pixels in the lower 2/3 of the end camera (0 = top, 1 = bottom), NaN
      when almost nothing moved. Its slope tells whether people move away
      from the camera (a throw going down the sheet) or toward it.
Frames: 640x360 grey, ffmpeg-scaled.
"""
from __future__ import annotations

from fractions import Fraction

import numpy as np

from ..io.layout import PANELS, crop
from .base import FeatureTrack, FrameFeature

FPS = 5
W, H = 640, 360
COLUMNS = [f"{p}_{b}" for p in PANELS for b in ("top", "mid", "bottom")] + \
          [f"{p}_cy" for p in PANELS if p.startswith("end_")]


class Motion(FrameFeature):
    name = "motion"
    version = 1
    legacy = "motion.npy"
    columns = COLUMNS

    def decode(self, video):
        return Fraction(FPS), (W, H), True

    def init(self, video, calib):
        self.prev, self.rows = {}, []

    def update(self, t, g):
        import cv2
        g = cv2.GaussianBlur(g, (5, 5), 0)
        r = [t]
        cents = []
        for name in PANELS:
            c = crop(g, name).astype(np.int16)
            h = c.shape[0]
            d = np.abs(c - self.prev[name]) > 20 if name in self.prev else np.zeros(c.shape, bool)
            for band in (slice(0, h // 3), slice(h // 3, 2 * h // 3), slice(2 * h // 3, h)):
                r.append(float(d[band].mean()))
            if name.startswith("end_"):
                low = d[h // 3:]
                ys = low.sum(1)
                tot = ys.sum()
                cents.append(float((ys * np.arange(len(ys))).sum() / tot / len(ys)) if tot > 150 else np.nan)
            self.prev[name] = c
        self.rows.append(r + cents)

    def finalize(self):
        arr = np.array(self.rows) if self.rows else np.zeros((0, 1 + len(COLUMNS)))
        self.prev, self.rows = {}, []
        return FeatureTrack.from_array(arr, COLUMNS, fps=FPS)
