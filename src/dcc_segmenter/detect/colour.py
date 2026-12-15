"""Delivered stone colour as evidence, from the delivery_colour feature."""
from __future__ import annotations

from ..model import HandleColour
from .base import Detector


class DeliveryColours(Detector):
    name = "delivery_colour"
    needs = ("delivery_colour",)

    def detect(self, feats, calib):
        tr = feats["delivery_colour"]
        out = []
        for t, (y, r) in zip(tr.t, tr.values):
            y, r = int(y), int(r)
            colour = "yellow" if y > r else "red" if r > y else None
            out.append(HandleColour(t_start=float(t), t_end=float(t), toward=None, source=self.name,
                                    colour=colour, votes_yellow=y, votes_red=r))
        return out
