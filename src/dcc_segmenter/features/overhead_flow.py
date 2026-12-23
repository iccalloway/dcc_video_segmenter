"""Movement along the sheet in each house overhead, at 5 fps.

Each overhead is cut into four zones across the sheet, from the hack edge (0)
to the hog-line side (3). Per zone: the summed optical flow (px per frame) of
moving pixels away from the hack, the way a delivery goes, and toward it.

Columns: <panel>_away<zone>, <panel>_toward<zone>.
Frames: 640x360 grey, the same pass over the video as `motion`.
"""
from __future__ import annotations

from fractions import Fraction

import numpy as np

from ..io.layout import HACK_AT_TOP, crop
from .base import FeatureTrack, FrameFeature

FPS = 5
W, H = 640, 360
PW, PH = 96, 178                    # each panel is analysed at this size
ZONES = [(0, .15), (.15, .5), (.5, .8), (.8, 1.0)]
MOVING = 1.0                        # px per frame
CHANGED = 10                        # grey levels; with no pixel changing this much, nothing moved
COLUMNS = [f"{p}_{way}{z}" for p in HACK_AT_TOP for way in ("away", "toward") for z in range(len(ZONES))]


class OverheadFlow(FrameFeature):
    name = "overhead_flow"
    version = 1
    columns = COLUMNS

    def decode(self, video):
        return Fraction(FPS), (W, H), True

    def init(self, video, calib):
        self.prev, self.rows = {}, []
        self.bands = [slice(int(a * PH), int(b * PH)) for a, b in ZONES]

    def update(self, t, g):
        import cv2
        row = [t]
        for name, hack_at_top in HACK_AT_TOP.items():
            c = cv2.resize(crop(g, name), (PW, PH), interpolation=cv2.INTER_AREA)
            c = cv2.GaussianBlur(c if hack_at_top else c[::-1], (5, 5), 0)
            prev, self.prev[name] = self.prev.get(name), c
            if prev is None or cv2.absdiff(prev, c).max() < CHANGED:
                row += [0.0] * (2 * len(ZONES))
                continue
            flow = cv2.calcOpticalFlowFarneback(prev, c, None, 0.5, 2, 9, 2, 5, 1.1, 0)
            along = np.where(np.hypot(flow[..., 0], flow[..., 1]) > MOVING, flow[..., 1], 0.0)
            zones = [along[b] for b in self.bands]
            row += [float(z[z > 0].sum()) for z in zones] + [float(-z[z < 0].sum()) for z in zones]
        self.rows.append(row)

    def finalize(self):
        arr = np.array(self.rows) if self.rows else np.zeros((0, 1 + len(COLUMNS)))
        self.prev, self.rows = {}, []
        return FeatureTrack.from_array(arr, COLUMNS, fps=FPS)
