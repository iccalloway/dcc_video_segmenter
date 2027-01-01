"""Handle colour of the stone being delivered, read from the end camera that
sees the delivery (wraps handle.throw_colour, unchanged).

A seek feature: it looks at a few seconds after each given delivery time.
inputs["deliveries"] = [(t, toward), ...]. One row per delivery:
votes_yellow, votes_red. Not cached: it depends on the delivery times.
"""
from __future__ import annotations

import numpy as np

from .. import progress
from .base import FeatureTrack, SeekFeature

COLUMNS = ["votes_yellow", "votes_red"]


class DeliveryColour(SeekFeature):
    name = "delivery_colour"
    version = 1
    cache = False
    columns = COLUMNS

    def compute(self, video, calib, inputs):
        from ..handle import throw_colour
        rows = []
        for t, toward in progress.each(inputs.get("deliveries", [])):
            _, y, r = throw_colour(video, t, toward)
            rows.append((t, y, r))
        arr = np.array(rows, dtype=float) if rows else np.zeros((0, 3))
        return FeatureTrack.from_array(arr, COLUMNS)
