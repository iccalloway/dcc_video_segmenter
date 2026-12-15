"""House clears from the overhead yellow-handle counts (moved from
segment.occ_segments, unchanged): when an end is over its house is cleared,
the count dropping from several stones to none."""
from __future__ import annotations

import numpy as np

from ..model import HouseClear
from .base import Detector

# occupancy column -> (house, direction of the end that finishes there)
HOUSES = {"n_scoreboard_house": ("over_blue", "to_scoreboard_end"),
          "n_window_house": ("over_red", "to_window_end")}


def find(t, counts, house, toward, source="house_clear"):
    m = np.array([np.median(counts[max(0, i - 2):i + 3]) for i in range(len(counts))])
    base = np.percentile(m, 10)
    out, last = [], -1e9
    for i in range(12, len(m) - 6):
        if (m[i - 1] > base + 1.5 and np.all(m[i:i + 6] <= base + 1)
                and np.median(m[i - 12:i]) >= base + 2 and t[i] - last > 240):
            out.append(HouseClear(t_start=t[i], t_end=t[i], toward=toward, source=source,
                                  house=house, base=base))
            last = t[i]
    return out


class HouseClears(Detector):
    name = "house_clear"
    needs = ("occupancy",)

    def detect(self, feats, calib):
        occ = feats["occupancy"]
        out = []
        for col, (house, toward) in HOUSES.items():
            out += find(occ.t, occ.col(col), house, toward, self.name)
        return out
