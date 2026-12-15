from __future__ import annotations

from ..features.base import FeatureTrack
from ..io.calibration import Calibration
from ..model import Evidence


class Detector:
    name: str = ""
    needs: tuple[str, ...] = ()        # feature names

    def detect(self, feats: dict[str, FeatureTrack], calib: Calibration) -> list[Evidence]:
        raise NotImplementedError


def run(detectors, feats: dict[str, FeatureTrack], calib: Calibration | None = None) -> list[Evidence]:
    """All detectors' evidence, sorted by start time."""
    calib = calib or Calibration()
    out = []
    for d in detectors:
        missing = [n for n in d.needs if n not in feats]
        if missing:
            raise KeyError(f"{d.name} needs features {missing}")
        out.extend(d.detect(feats, calib))
    return sorted(out, key=lambda e: e.t_start)
