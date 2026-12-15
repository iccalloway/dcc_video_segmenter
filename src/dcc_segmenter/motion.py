"""Sample the video at 5 fps and record per-panel motion features.

Columns:
  0        time (s)
  1..12    fraction of changed pixels, 4 panels x 3 bands (top/mid/bottom),
           panel order as in layout.PANELS
  13, 14   end_blue / end_red: motion-weighted vertical centroid of changed
           pixels in the lower 2/3 of the panel (0 = top, 1 = bottom), NaN
           when almost nothing moved. Its slope tells whether people are
           moving away from the camera (up: a throw going down the sheet) or
           toward it (down: walking back to the hack).
Frames are decoded by ffmpeg (multithreaded, scaled to 640x360 grey).
"""
import numpy as np

from .io.layout import PANELS, crop
from .io.video import GameVideo

FPS = 5
W, H = 640, 360


def frames(path):
    yield from GameVideo(path).frames(FPS, (W, H), gray=True)


def extract(path) -> np.ndarray:
    """Motion features for the whole video, one row per 1/FPS s."""
    import cv2
    prev, rows = {}, []
    for t, g in frames(str(path)):
        g = cv2.GaussianBlur(g, (5, 5), 0)
        r = [t]
        cents = []
        for name in PANELS:
            c = crop(g, name).astype(np.int16)
            h = c.shape[0]
            d = np.abs(c - prev[name]) > 20 if name in prev else np.zeros(c.shape, bool)
            for band in (slice(0, h // 3), slice(h // 3, 2 * h // 3), slice(2 * h // 3, h)):
                r.append(float(d[band].mean()))
            if name.startswith("end_"):
                low = d[h // 3:]
                ys = low.sum(1)
                tot = ys.sum()
                cents.append(float((ys * np.arange(len(ys))).sum() / tot / len(ys)) if tot > 150 else np.nan)
            prev[name] = c
        rows.append(r + cents)
    return np.array(rows)
