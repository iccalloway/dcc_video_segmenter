"""Moved to features.motion (the Motion feature); kept for scripts that call
motion.extract / motion.frames directly."""
import numpy as np

from .features.motion import COLUMNS, FPS, H, W  # noqa: F401
from .io.video import GameVideo


def frames(path):
    yield from GameVideo(path).frames(FPS, (W, H), gray=True)


def extract(path) -> np.ndarray:
    """Motion features for the whole video, one row per 1/FPS s (time in column 0)."""
    from . import features
    from .features.motion import Motion
    from .io.calibration import Calibration
    return features.compute(GameVideo(path), Calibration(), [Motion()])["motion"].as_array()
