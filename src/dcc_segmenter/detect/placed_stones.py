"""Mixed doubles: which colour throws first, from the stones placed before the
end. One stone per team is placed, one in the house and one as a centre
guard, and the guard's team throws first."""
from __future__ import annotations

import numpy as np

from ..features.occupancy import YELLOW_HI, YELLOW_LO, handle_blobs
from ..io.layout import TARGET_HOUSE, crop


def yellow_blobs_y(frame, house):
    """Normalised vertical positions (0 top, 1 bottom) of yellow handles."""
    import cv2
    c = crop(frame, house)
    h = c.shape[0]
    return [y / h for _, y in handle_blobs(cv2.inRange(cv2.cvtColor(c, cv2.COLOR_BGR2HSV), YELLOW_LO, YELLOW_HI),
                                           (h / 355) ** 2)]


def guard_colour(ys, house):
    """The overhead shows the rings in one half (top half for the scoreboard
    house, bottom half for the window house) and the guard area in the other.
    None without a single yellow stone to judge by."""
    if len(ys) != 1:
        return None
    guard_side = ys[0] > 0.5 if house == "over_blue" else ys[0] < 0.5
    return "yellow" if guard_side else "red"


def first_colour(video, toward: str, t_first: float, t_previous: float | None) -> str | None:
    """Colour that throws first in the end whose first detected throw is at
    t_first. Looks from just after the previous throw (when the stones are
    placed) up to that throw, for stones that sit still for 3 samples (15 s)."""
    house = TARGET_HOUSE[toward]
    t0 = max(t_previous + 40 if t_previous is not None else t_first - 150, t_first - 240)
    run = []
    for sec in np.arange(t0, t_first - 1, 5):
        f = video.frame_at(sec)
        if f is None:
            continue
        ys = yellow_blobs_y(f, house)
        first = guard_colour(ys, house)
        if first and run and run[-1][0] == first and abs(run[-1][1] - ys[0]) < 0.02:
            run.append((first, ys[0]))
        else:
            run = [(first, ys[0])] if first else []
        if len(run) >= 3:
            return first
    return None
