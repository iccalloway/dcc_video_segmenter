"""The cards on the club's scoreboard around the end of a game, every 5 s.

The board hangs behind the house the scoreboard-end camera looks at: a red
bar, the points 1 to 12, and a yellow bar. After an end the team that scored
gets a card with the end's number above or below its new total. So the board
at the end of the game tells the score of every end on it. Only that is read:
earlier it may still show the game before, and later it may be cleared.

One column per place (red 1-12, yellow 1-12): the number on its card, 0
without a card, -1 when it can't be seen. The printed points serve as the
examples for reading the cards, so nothing is trained.
"""
from __future__ import annotations

import logging
from fractions import Fraction
from itertools import islice

import numpy as np

from ..io.layout import crop
from .base import FeatureTrack, SeekFeature

log = logging.getLogger(__name__)

AROUND = 600      # s read before and after the game's last throw
STEP = 5          # s between samples; the streams have a key frame about as often
PLACES = 12
MAX_END = 10      # the highest end number read; 12 is easily taken for a 2
PLACE = [(c, k) for c in ("red", "yellow") for k in range(1, PLACES + 1)]
COLUMNS = [f"{c}{k}" for c, k in PLACE]
HUES = {"red": ((0, 8), (168, 180)), "yellow": ((22, 36),)}
ZOOM = 3          # cards are only about 17 px wide
MATCH = 0.6       # correlation a card's number needs with the printed one,
CLEAR = 0.05      # and how much better that must be than for any other number
SPREAD = 40       # pictures from the whole video to find the board in


def painted(bgr, colour):
    """Pixels in the colour of one of the bars."""
    import cv2
    h, s, v = cv2.split(cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV))
    hue = np.any([(h >= lo) & (h <= hi) for lo, hi in HUES[colour]], axis=0)
    return hue & (s > 110) & (v > 70)


def find_board(frames):
    """(x0, x1, red (y0, y1), yellow (y0, y1)) of the bars, or None."""
    import cv2
    h, w = frames[0].shape[:2]
    bars = {}
    for colour in HUES:
        # most of the time a place has no card and nobody in front of it
        seen = np.mean([painted(f, colour) for f in frames], axis=0) > 0.12
        m = cv2.morphologyEx(seen.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((1, w // 12), np.uint8))
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((h // 80, w // 6), np.uint8))
        n, _, st, _ = cv2.connectedComponentsWithStats(m)
        bars[colour] = [tuple(map(int, st[i, :4])) for i in range(1, n) if st[i, 2] > 4 * st[i, 3]]
    best = None
    for rx, ry, rw, rh in bars["red"]:
        for yx, yy, yw, yh in bars["yellow"]:
            gap = yy - (ry + rh)
            apart = abs(rx - yx) + abs(rx + rw - yx - yw)
            if 0.5 * rh < gap < 2 * rh and 0.6 * rh < yh < 1.6 * rh and apart < 0.2 * rw:
                if best is None or apart < best[0]:
                    best = apart, (min(rx, yx), max(rx + rw, yx + yw), (ry, ry + rh), (yy, yy + yh))
    return best and best[1]


def _cell(frame, x0, x1, ys, k, pad=0):
    w = (x1 - x0) / PLACES
    a, b = round(x0 + k * w), round(x0 + (k + 1) * w)
    return frame[max(0, ys[0] - pad):ys[1] + pad, max(0, a - pad):b + pad]


def _grey(bgr):
    import cv2
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, None, fx=ZOOM, fy=ZOOM, interpolation=cv2.INTER_CUBIC)


def printed(frame, board):
    """The printed points, as examples of what the numbers look like."""
    x0, x1, red, yellow = board
    ys = red[1], yellow[0]
    edge = max(1, round((ys[1] - ys[0]) * 0.12))
    return [_grey(_cell(frame, x0, x1, (ys[0] + edge, ys[1] - edge), k)[:, 2:-2]) for k in range(MAX_END)]


def read_place(frame, board, colour, k, examples) -> int:
    import cv2
    ys = board[2] if colour == "red" else board[3]
    cell = _cell(frame, board[0], board[1], ys, k)
    inner = cell[2:-2, 3:-3]
    if painted(inner, colour).mean() > 0.8:
        return 0
    hsv = cv2.cvtColor(inner, cv2.COLOR_BGR2HSV)
    if ((hsv[..., 1] < 70) & (hsv[..., 2] > 120)).mean() < 0.4:      # a card is mostly white
        return -1
    g = _grey(_cell(frame, board[0], board[1], ys, k, pad=3))
    score = [cv2.matchTemplate(g, e, cv2.TM_CCOEFF_NORMED).max() if e.shape[0] <= g.shape[0] and e.shape[1] <= g.shape[1]
             else 0 for e in examples]
    second, first = sorted(score)[-2:]
    return int(np.argmax(score)) + 1 if first >= MATCH and first - second >= CLEAR else -1


class Scoreboard(SeekFeature):
    name = "scoreboard"
    version = 1
    cache = False                      # depends on when the last throw was
    columns = COLUMNS

    def compute(self, video, calib, inputs):
        """inputs: last_throw, in seconds."""
        (w, h), last = video.size, inputs["last_throw"]
        def views(between):
            for t, f in video.frames(Fraction(1, STEP), (w, h), keyframes=True, between=between):
                yield t, crop(f, "end_blue")[:h // 2].copy()

        # by the end cards can cover the board's edges, so look for it in pictures of the whole video
        some = [f for t in np.linspace(0, max(0, video.duration - 2 * STEP), SPREAD)
                for _, f in islice(views((t, t + STEP)), 1)]
        board = find_board(some) if some else None
        if board is None:
            log.info("no scoreboard found")
            return FeatureTrack.from_array(np.zeros((0, 1 + len(COLUMNS))), COLUMNS)
        examples = printed(np.median(some, axis=0).astype(np.uint8), board)
        rows = [[t] + [read_place(f, board, c, k - 1, examples) for c, k in PLACE]
                for t, f in views((last - AROUND, last + AROUND))]
        return FeatureTrack.from_array(np.array(rows).reshape(-1, 1 + len(COLUMNS)), COLUMNS, board=board)
