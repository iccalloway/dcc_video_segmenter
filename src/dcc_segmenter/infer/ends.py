"""Direction of play through a game, and the stretches of play that are ends.

The two end-view cameras face each other, so for a throw toward the scoreboard
house the camera behind the thrower fires first and the far one 5-10 s later.
A sliding cross-correlation of the two gives the direction. When the overhead
stone counts are available, the houses being cleared settle it: each interval
between two clears is one end, played toward the house cleared at its close.
Slides seen from above then correct a clear found too early: a stone moved or
hidden can look like one while the end is still being played.
"""
from __future__ import annotations

import numpy as np

from ..detect.house_clear import find as find_clears

FPS = 5
MIN_SEG = 180.0                # s; shorter direction flips are treated as noise
AFTERMATH = (5.0, 40.0)        # s after a slide at one end when movement at the other is its result
EARLY_CLEAR = 1                # slides for the old direction, over those against, that overrule a clear


def direction_track(b, r, win=90, step=10, maxlag=15):
    """Signed lag (s) of red-cam after blue-cam, per window centre.
    Positive -> throws toward blue house; negative -> toward red house."""
    W, S, L = win * FPS, step * FPS, maxlag * FPS
    centres, lags, act = [], [], []
    for i in range(0, len(b) - W, S):
        bb = b[i:i + W] - b[i:i + W].mean()
        rr = r[i:i + W] - r[i:i + W].mean()
        cc = [np.dot(bb[max(0, -l):W - max(0, l)], rr[max(0, l):W - max(0, -l)])
              for l in range(-L, L + 1)]
        centres.append((i + W / 2) / FPS)
        lags.append((int(np.argmax(cc)) - L) / FPS)
        act.append(b[i:i + W].mean() + r[i:i + W].mean())
    lags = np.array(lags)
    # median filter over ~70 s to remove single-window blips
    k = 3
    med = np.array([np.median(lags[max(0, j - k):j + k + 1]) for j in range(len(lags))])
    return np.array(centres), med, np.array(act)


def direction_segments(centres, lag, act, min_len=MIN_SEG):
    """Turn the per-window lag sign into time segments of constant direction.
    Segments shorter than min_len seconds are absorbed by the longer
    neighbour (an end takes several minutes; short flips are sweeper noise)."""
    lab = np.where(act < 0.005, 0, np.sign(lag)).astype(int)
    segs = []  # [label, t0, t1]
    for c, l in zip(centres, lab):
        if segs and segs[-1][0] == l:
            segs[-1][2] = c
        else:
            segs.append([l, c, c])
    def merge(segs):
        out = []
        for sgm in segs:
            if out and out[-1][0] == sgm[0]:
                out[-1][2] = sgm[2]
            else:
                out.append(list(sgm))
        return out

    # Repeatedly absorb the SHORTEST too-short segment into its longer
    # neighbour, then re-merge. (Doing several at once in one pass can
    # relabel a real segment toward the wrong side.)
    segs = merge(segs)
    while True:
        short = [i for i, (l, t0, t1) in enumerate(segs)
                 if l != 0 and t1 - t0 < min_len
                 and any(0 <= j < len(segs) and segs[j][0] != 0 for j in (i - 1, i + 1))]
        if not short:
            break
        i = min(short, key=lambda i: segs[i][2] - segs[i][1])
        nb = [j for j in (i - 1, i + 1) if 0 <= j < len(segs) and segs[j][0] != 0]
        j = max(nb, key=lambda j: segs[j][2] - segs[j][1])
        segs[i][0] = segs[j][0]
        segs = merge(segs)
    return segs


def local_lag(b, r, s, pre=3, post=22, L=15):
    """Cross-correlation lag (s) of red-cam after blue-cam in a short window
    around one throw: >0 means it went toward the blue/scoreboard end."""
    i0, i1 = max(0, int((s - pre) * FPS)), int((s + post) * FPS)
    bb, rr = b[i0:i1] - b[i0:i1].mean(), r[i0:i1] - r[i0:i1].mean()
    W = len(bb)
    Lf = min(L * FPS, W - 1)             # shorter at the end of the video
    cc = [np.dot(bb[max(0, -l):W - max(0, l)], rr[max(0, l):W - max(0, -l)])
          for l in range(-Lf, Lf + 1)]
    return (int(np.argmax(cc)) - Lf) / FPS


def occ_segments(occ, step=5):
    """Ends from the house overhead stone counts (features/occupancy.py).
    When an end is over, its house is cleared: the yellow count drops from
    several stones to none. Each interval between two clears is one end,
    played toward the house cleared at its close. Returns [label, t0, t1]
    (+1 toward the scoreboard/blue house, -1 toward the window/red house)."""
    if occ is None or len(occ) < 30:
        return []
    t = occ[:, 0]
    clears = []
    for col, lab, house, toward in ((1, 1, "over_blue", "to_scoreboard_end"), (2, -1, "over_red", "to_window_end")):
        clears += [(c.t_start, lab, col, c.base) for c in find_clears(t, occ[:, col], house, toward)]
    clears.sort()
    segs, prev = [], None
    for tc, lab, col, base in clears:
        if prev is None:   # first end: from shortly before stones appear
            above = np.flatnonzero((occ[:, col] > base + 0.5) & (t < tc))
            t0 = max(0.0, t[above[0]] - 180) if len(above) else tc - 600
        else:
            t0 = prev
        segs.append([lab, t0, tc])
        prev = tc
    return segs


def deliveries(slides) -> list:
    """Slides without the ones that only look like it: the sweepers and stone
    reaching the other house AFTERMATH seconds after a delivery."""
    out = []
    for s in slides:
        if not any(p.toward != s.toward and AFTERMATH[0] <= s.t_start - p.t_start <= AFTERMATH[1] for p in out[-4:]):
            out.append(s)
    return out


def emptied(t, counts) -> list[float]:
    """Times a house's stone count falls to its lowest level and stays for 30 s."""
    m = np.array([np.median(counts[max(0, i - 2):i + 3]) for i in range(len(counts))])
    base = np.percentile(m, 10)
    return [float(t[i]) for i in range(1, len(m) - 6) if m[i - 1] > base and np.all(m[i:i + 6] <= base)]


def move_early_clears(segs, occ, slides):
    """Where throws keep going to a house after its clear, end that end later,
    when the house really emptied."""
    segs, sl = [list(s) for s in segs], deliveries(slides)
    for a, b in zip(segs, segs[1:]):
        if a[0] == b[0]:
            continue
        way, best, most = _name(a[0]), None, EARLY_CLEAR - 1
        for t in emptied(occ[:, 0], occ[:, 1 if a[0] > 0 else 2]):
            if b[1] < t < b[2]:
                between = [s.toward == way for s in sl if b[1] <= s.t_start < t]
                gain = 2 * sum(between) - len(between)
                if gain > most:
                    best, most = t, gain
        if best is not None:
            a[2] = b[1] = best
    return segs


class Play:
    """Which way play is going at any time, and whether that's inside an end
    bounded by house clears."""

    def __init__(self, blue, red, occ=None, slides=()):
        """blue, red: smoothed near-band motion of the two end cameras."""
        self.clears = move_early_clears(occ_segments(occ), occ, slides)
        self.motion = [s for s in direction_segments(*direction_track(blue, red)) if s[0] != 0]

    def toward(self, t: float) -> str | None:
        for label, t0, t1 in self.clears:
            if t0 <= t < t1:
                return _name(label)
        # the segment containing t, else the nearest one within 45 s
        # (window centres don't reach the very start/end of play)
        if not self.motion:
            return None
        dist = [0 if t0 <= t <= t1 else min(abs(t - t0), abs(t - t1)) for _, t0, t1 in self.motion]
        j = int(np.argmin(dist))
        return _name(self.motion[j][0]) if dist[j] <= 45 else None

    def inside(self, t: float) -> bool:
        return any(t0 <= t < t1 for _, t0, t1 in self.clears)


def _name(label) -> str:
    return "to_scoreboard_end" if label > 0 else "to_window_end"


def group(cands, play: Play) -> list[list]:
    """Candidates split where the direction changes, or play enters or leaves
    an end bounded by house clears."""
    out, prev = [], None
    for c in cands:
        key = (c.toward, play.inside(c.t))
        if key != prev:
            out.append([])
        out[-1].append(c)
        prev = key
    return out
