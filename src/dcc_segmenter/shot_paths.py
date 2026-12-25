"""How stones moved during a throw, and where they went out of play (for shots.py).

Stone-coloured discs are linked from frame to frame into tracks. The thrown
stone is the track that comes in over the hog line; a stone that was hit is the
track that starts where it lay. Positions are in feet, as in shots.py.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from . import shots as S

FPS = 10
GAP = 7                     # frames a stone may go unseen, under a broom or a sweeper
REACH_FT = 1.0              # how far from where it's expected a stone is looked for
CONTRAST = {"red": 12, "yellow": 25}     # how much more colour the handle has than the granite
FAINT_RED = 4.5
FAST_FT = 2.2               # the most a stone moves in a frame
TOUCH = 0.02                # how much of the ring around a stone a broom at it covers, at least
TOUCHES = 4                 # in a row; anything passing by is gone sooner
MOVED_FT = 1.5              # a track that covers less than this stood still


@dataclass
class Track:
    colour: str
    t: list[int] = field(default_factory=list)      # frames
    p: list[tuple[float, float]] = field(default_factory=list)

    def speed(self) -> np.ndarray:
        """Feet per frame over the last few points."""
        k = max(0, len(self.t) - 5)
        return (np.array(self.p[-1]) - self.p[k]) / max(1, self.t[-1] - self.t[k])

    def heading(self, first: bool = False) -> np.ndarray:
        """Feet per frame over the last second it was seen, or the first."""
        n = min(len(self.t), FPS)
        t, p = (self.t[:n], self.p[:n]) if first else (self.t[-n:], self.p[-n:])
        return np.polyfit(t, np.array(p), 1)[0] if n > 2 else np.zeros(2)

    def ahead(self, frame: int) -> np.ndarray:
        return np.array(self.p[-1]) + self.speed() * (frame - self.t[-1])

    @property
    def length(self) -> float:
        return float(np.hypot(*(np.array(self.p[-1]) - self.p[0])))


def moving(frame: np.ndarray, blurred_bare: np.ndarray, house: S.House) -> list[tuple[float, float, str]]:
    """(x, y, colour) in pixels of what looks like a stone, also with sweepers
    right beside it: a coloured handle in a ring of granite, or, as video smears
    the colour of a moving stone, a disc more coloured than what's around it.
    A red jacket is bigger than that. Colour "": a stone-shaped change from the
    bare sheet on red paint, where a moving red stone has no colour to tell."""
    import cv2
    ringed, solid, disc = _parts(house.stone)
    f = cv2.GaussianBlur(frame, (3, 3), 0)
    change = cv2.absdiff(f, blurred_bare).max(axis=2).astype(np.float32)
    new = (change > 20).astype(np.float32)
    inside = cv2.filter2D(new, -1, disc, borderType=cv2.BORDER_CONSTANT)
    b, g, r = (f[..., i].astype(np.float32) for i in range(3))
    out = []
    for colour, strength in (("red", r - np.maximum(g, b)), ("yellow", np.minimum(r, g) - b)):
        c = np.maximum(cv2.filter2D(strength, -1, ringed), cv2.filter2D(strength, -1, solid))
        enough = c > CONTRAST[colour]
        if colour == "red":                      # fades to almost grey while moving; then it has to be a dark disc
            enough |= (c > FAINT_RED) & (cv2.filter2D(f.max(axis=2).astype(np.float32), -1, solid) < -30)
        peak = (c == cv2.dilate(c, np.ones((7, 7)))) & enough & (inside > 0.6)
        out += [(float(x), float(y), colour) for y, x in zip(*np.nonzero(peak))]
    c = cv2.filter2D(np.minimum(change, 80), -1, solid)
    paint = blurred_bare[..., 2].astype(np.int16) - blurred_bare[..., :2].max(axis=2) > 40
    peak = (c == cv2.dilate(c, np.ones((7, 7)))) & (c > 15) & (inside > 0.8) & (cv2.dilate(paint.astype(np.uint8), np.ones((9, 9))) > 0)
    out += [(float(x), float(y), "") for y, x in zip(*np.nonzero(peak))
            if all(np.hypot(x - o[0], y - o[1]) > house.stone * 0.6 for o in out if o[2])]
    return out


@lru_cache(maxsize=4)
def _parts(r: float):
    n = int(np.ceil(r * 1.6))
    yy, xx = np.mgrid[-n:n + 1, -n:n + 1]
    d = np.hypot(xx, yy) / r
    handle, body, disc, around = (m.astype(np.float32) / m.sum() for m in (
        d <= 0.5, (d >= 0.7) & (d <= 1.0), d <= 0.95, (d >= 1.15) & (d <= 1.55)))
    return handle - body, disc - around, disc


def tracks(frames: np.ndarray, bare: np.ndarray, house: S.House, start: int) -> list[Track]:
    import cv2
    live: list[Track] = []
    done: list[Track] = []
    empty = cv2.GaussianBlur(bare, (3, 3), 0)
    for f in range(start, len(frames)):
        found = [(*house.feet(x, y), c) for x, y, c in moving(frames[f], empty, house)]
        pairs = []
        if live and found:
            at = np.array([x[:2] for x in found])
            last = np.array([t.p[-1] for t in live])
            ahead = last + np.array([t.speed() * (f - t.t[-1]) for t in live])
            d = np.minimum(*(np.hypot(*(q[:, None] - at[None]).transpose(2, 0, 1)) for q in (ahead, last)))
            step = at[None] - last[:, None]      # a fast stone's second point: further on, straight down the sheet
            new = np.array([len(t.t) == 1 for t in live])[:, None] & (step[..., 1] > -FAST_FT) & (step[..., 1] < 0)
            d = np.where(new & (np.abs(step[..., 0]) < 0.35), np.minimum(d, REACH_FT * 0.99), d)
            seen = np.array([x[2] for x in found])[None]
            d[(np.array([t.colour for t in live])[:, None] != seen) & ((seen != "") | (np.array([t.colour for t in live])[:, None] != "red"))] = np.inf
            d += 0.3 * (seen == "")              # rather one of its own colour
            pairs = sorted((float(d[i, j]), int(i), int(j)) for i, j in zip(*np.nonzero(d < REACH_FT)))
        used, taken = set(), set()
        for d, i, j in pairs:
            if i not in used and j not in taken:
                used.add(i), taken.add(j)
                live[i].t.append(f), live[i].p.append(found[j][:2])
        done += [t for t in live if f - t.t[-1] > GAP]
        live = [t for t in live if f - t.t[-1] <= GAP]
        live += [Track(c, [f], [(x, y)]) for j, (x, y, c) in enumerate(found) if c and j not in taken]
    return [t for t in done + live if len(t.t) >= 3]


def arrived(ts: list[Track], at) -> str | None:
    """The colour of the stone last seen moving up to a place."""
    near = [t for t in ts if t.length > MOVED_FT and np.hypot(*(np.array(t.p[-1]) - at)) < 1.5]
    return max(near, key=lambda t: t.length).colour if near else None


def _incoming(ts: list[Track], colour: str, hog: float) -> Track | None:
    """The thrown stone coming in: nearly straight down the sheet, which people
    walking or sweeping beside it aren't."""
    best = None
    for t in ts:
        p = np.array(t.p)
        if t.colour != colour or p[0, 1] < hog - 6 or p[0, 1] - p[:, 1].min() < 2:
            continue
        q = p[p[:, 1] > p[0, 1] - 5]
        if len(q) < 4 or np.ptp(q[:, 1]) < 1.5:
            continue
        slope, at = np.polyfit(q[:, 1], q[:, 0], 1)
        rough = float(np.abs(q[:, 0] - slope * q[:, 1] - at).mean())
        if abs(slope) < 0.25 and rough < 0.12:
            score = (p[0, 1] - p[:, 1].min()) / (0.05 + rough)
            best = max(best or (0, None), (score, t), key=lambda x: x[0])
    return best[1] if best else None


def _unit(v) -> np.ndarray:
    n = float(np.hypot(*v))
    return np.asarray(v) / n if n > 1e-6 else np.zeros(2)


def _near(p, stones: list[S.Stone], ft: float) -> bool:
    return any(np.hypot(s.x - p[0], s.y - p[1]) < ft for s in stones)


def _join(a: Track, b: Track):
    """How b lies as seen from the end of a: the distance to its start, along and
    beside a's heading, the cosine of the turn, and whether it's no faster."""
    v, w, step = a.heading(), b.heading(first=True), np.array(b.p[0]) - a.p[-1]
    far, along = float(np.hypot(*step)), float(_unit(v) @ step)
    aside = float(np.sqrt(max(0.0, far ** 2 - along ** 2)))
    return far, along, aside, float(_unit(v) @ _unit(w)), np.hypot(*w) < 1.4 * np.hypot(*v) + 0.05


def _carries_on(a: Track, b: Track) -> bool:
    """Whether b is a's stone, seen again further on in a straight line."""
    gap = b.t[0] - a.t[-1]
    if b.colour != a.colour or not 0 < gap <= 4 * GAP or b.length < MOVED_FT / 2:
        return False
    _, along, aside, turn, slower = _join(a, b)
    return bool(slower and turn > 0.94 and -0.3 < along < np.hypot(*a.heading()) * gap + 1.5 and aside < 0.3 + 0.15 * along)


def _stuck(track: Track) -> int:
    """How many of a track's last points stand still though it was moving well
    just before; 0 if it didn't stop so suddenly."""
    p = np.array(track.p)
    n = int((np.cumprod((np.hypot(*(p - p[-1]).T) < 0.5)[::-1])).sum())
    if n < 3 or len(p) - n < 5:
        return 0
    v = Track(track.colour, track.t[:-n], track.p[:-n]).heading()
    return n if np.hypot(*v) * (track.t[-1] - track.t[-n]) > 1 else 0


def _follow(track: Track, among: list[Track], hog: float, others: list[S.Stone]) -> Track:
    """The track up to where it leaves play, with the ones that carry on where
    it was lost (behind a sweeper, or over paint of its colour). A stone only
    turns where it can hit one of the `others`; elsewhere it carries on straight."""
    out, used = Track(track.colour, list(track.t), list(track.p)), {id(track)}
    while True:
        inside = [S.in_play(*p, hog) for p in out.p]
        if True in inside and False in inside[inside.index(True):]:
            k = inside.index(False, inside.index(True)) + 1
            return Track(out.colour, out.t[:k], out.p[:k])
        v, nxt = out.heading(), []
        hit = _near(out.p[-1], others, 1.8)
        stuck = _stuck(out)
        if stuck and not hit:                    # on a foot or a broom, while the stone went on
            cut = Track(out.colour, out.t[:-stuck], out.p[:-stuck])
            if any(id(t) not in used and _carries_on(cut, t) for t in among):
                out, v = cut, cut.heading()
        for t in among:
            gap = t.t[0] - out.t[-1]
            if id(t) in used or t.colour != out.colour or not 0 < gap <= (GAP if hit else 4 * GAP) or t.length < MOVED_FT / 2:
                continue
            far, along, aside, turn, slower = _join(out, t)
            if slower and hit and far < 2 and turn > 0.2 or _carries_on(out, t):
                nxt.append((aside + 2 * (1 - turn) + 0.02 * gap, t))
        if not nxt:
            return out
        t = min(nxt, key=lambda x: x[0])[1]
        used.add(id(t))
        out.t += t.t
        out.p += t.p


def _exit(track: Track, hog: float, others: list[S.Stone]) -> dict | None:
    """Where a stone known to have gone out left play: its last point or, if it
    was lost while moving, where it was heading. None if that can't be told."""
    p, v = np.array(track.p[-1]), track.heading()
    edge = p[1] < S.BACK_FT + 0.5 or abs(p[0]) > S.SIDE_FT - 1.2
    if S.in_play(*p, hog) and not edge:
        if np.hypot(*v) < 0.03 or _near(p, others, 1.5):
            return None                          # stopped, or lost in a collision
        while S.in_play(*p, hog):
            p = p + v
    d = _unit(v) if np.hypot(*v) > 0.02 else np.array([0.0, -1.0 if p[1] < hog / 2 else 1.0])
    return {"x": round(float(p[0]), 2), "y": round(float(p[1]), 2), "dx": round(float(d[0]), 2), "dy": round(float(d[1]), 2)}


def _burned(track: Track, frames: np.ndarray, bare: np.ndarray, house: S.House, hog: float,
            others: list[S.Stone]) -> int | None:
    """How many of the track's points come before a player touched the stone, or
    None. Players often stop or brush out a stone that's sliding through the
    house before it gets to the back line. Only looked at behind the tee line:
    in front of it, sweepers are always this close."""
    import cv2
    stone, scale = house.stone, house.r / S.HOUSE_FT
    yy, xx = np.mgrid[:bare.shape[0], :bare.shape[1]]
    clean = np.ones(bare.shape[:2], bool)
    for o in others:
        clean &= np.hypot(xx - o.x * scale - house.x, yy - o.y * scale - house.y) > stone * 1.5
    empty = cv2.GaussianBlur(bare, (3, 3), 0)

    def beside(frame: int, p) -> tuple[float, float]:
        """How much of the ring around p is covered by something that reaches
        further out, as a broom or a player does and a blurred stone doesn't,
        and how much of p itself isn't the bare sheet."""
        x, y = p[0] * scale + house.x, p[1] * scale + house.y
        x0, y0, n = max(0, int(x - 5 * stone)), max(0, int(y - 5 * stone)), int(10 * stone)
        cut = slice(y0, y0 + n), slice(x0, x0 + n)
        new = cv2.absdiff(cv2.GaussianBlur(frames[frame][cut], (3, 3), 0), empty[cut]).max(axis=2) > 25
        d = np.hypot(xx[cut] - x, yy[cut] - y)
        ring, disc, free = (d > stone * 1.3) & (d < stone * 1.9), d < stone * 0.9, clean[cut]
        if not disc.any() or (ring & free).sum() < 30:
            return 0.0, 0.0
        other = (new & free & (d > stone * 1.3)).astype(np.uint8)
        _, part = cv2.connectedComponents(cv2.dilate(other, np.ones((3, 3), np.uint8)))      # a broom's handle is thin
        far = np.setdiff1d(part[(d > stone * 2.5) & (other > 0)], [0])
        return float((np.isin(part, far) & (other > 0))[ring & free].mean()), float(new[disc].mean())
    at = np.array(track.p)
    start = 0 if at[0, 1] > hog - 6 else int((np.hypot(*(at - at[0]).T) < 2.5).sum())      # what hit it is still there
    close = [k >= start and p[1] < 1 and S.in_play(*p, hog) and beside(t, p)[0] > TOUCH
             for k, (t, p) in enumerate(zip(track.t, track.p))]
    for k in range(1, len(close)):
        if len(close[k:k + TOUCHES]) == TOUCHES and all(close[k:k + TOUCHES]) and np.hypot(*(at[k + TOUCHES - 1] - at[k])) > 0.3:
            return k
    p, v = np.array(track.p[-1]), track.heading()
    ahead = [(track.t[-1] + i, p + v * i) for i in range(1, FPS)]
    ahead = [(t, q) for t, q in ahead if t < len(frames) and S.in_play(*q, hog)][:6]
    if p[1] < 0 and S.in_play(*p, hog) and np.hypot(*v) > 0.03 and len(ahead) >= 2 and \
            np.mean([min(beside(t, q)) > 0.4 for t, q in ahead]) > 0.6:
        return len(track.p)                      # it went under a player and didn't come out
    return None


def _hit(ts: list[Track], stone: S.Stone) -> Track | None:
    """The track of a stone that was hit: it starts where the stone lay or, if
    the stone was first seen a little later, leads straight away from there."""
    ts = [t for t in ts if t.colour == stone.colour and t.length > MOVED_FT]
    at = np.array([stone.x, stone.y])
    here = [t for t in ts if min(np.hypot(*(at - p)) for p in t.p[:5]) < 1.2]
    if not here:
        here = [t for t in ts if np.hypot(*(at - t.p[0])) < 4 and _unit(np.array(t.p[0]) - at) @ _unit(np.array(t.p[-1]) - t.p[0]) > 0.95]
    return max(here, key=lambda t: t.length, default=None)


def _leg(p: np.ndarray, start: np.ndarray | None, end: np.ndarray | None) -> tuple[np.ndarray, np.ndarray]:
    """The smooth curve a stone took through the points p, which wobble by a few
    inches and may include some that were a broom or a foot, and how far each
    point is from it. start, end: where it has to begin and finish, if known."""
    a, b = p[0] if start is None else start, p[-1] if end is None else end
    along = _unit(b - a)
    if not along.any():
        return np.array([a, b]), np.zeros(len(p))
    across, size = np.array([-along[1], along[0]]), float(np.hypot(*(b - a)))
    u, v = (p - a) @ along / size, (p - a) @ across
    # a straight line plus a bend: a stone curls one way, a little more as it slows
    basis = lambda u: np.stack([1 - u, u, u * (1 - u), u * (1 - u) * (2 * u - 1)], axis=1)
    known = np.array([1e3 * (start is not None), 1e3 * (end is not None), 0.02, 0.1])
    m, w = basis(u), np.ones(len(p))
    for reach in np.geomspace(1.5, 0.2, 15):     # points far from the curve count for less and less
        c = np.linalg.solve(m.T @ (m * w[:, None]) + np.diag(known + 1e-6), m.T @ (w * v))
        off = np.abs(m @ c - v)
        w = 1 / (1 + (off / reach) ** 2)
    x = np.linspace(0, 1, max(2, int(size) + 2))
    return a + x[:, None] * size * along + (basis(x) @ c)[:, None] * across, off


def _path(track: Track, end: tuple[float, float] | None, moved: list[S.Stone]) -> list[list[float]]:
    """A track to draw, finished at `end`, where the stone is known to have gone.
    It's smooth, but for a corner where it hit one of the `moved` stones."""
    p, stop = np.array(track.p), None if end is None else np.array(end)
    if stop is not None:
        p = p[:int(np.hypot(*(p - stop).T).argmin()) + 1]
    cost = lambda off: float(np.minimum(off, 0.6).sum())
    line, off = _leg(p, None, stop)
    best = cost(off) - 0.6                       # a corner has to explain more than the odd stray point
    for k in range(3, len(p)):
        if not _near(p[k], moved, 1.8):
            continue
        first, off1 = _leg(p[:k + 1], None, None)
        rest = p[k:] if stop is None else np.concatenate([p[k:], [stop]])
        if len(rest) < 2:
            continue
        second, off2 = _leg(rest, first[-1], stop)
        c = cost(off1) + cost(off2[1:])
        if c < best:
            best, line = c, np.concatenate([first, second[1:]])
    return [[round(float(x), 2), round(float(y), 2)] for x, y in line]


def follow(frames: np.ndarray, bare: np.ndarray, house: S.House, hog: float, before: list[S.Stone],
           gone: list[int], thrown: str, rest: S.Stone | None, moved: list[int],
           ts: list[Track] | None = None) -> dict:
    """What happened to the stones that moved. frames: the clip at FPS frames a
    second; gone: the stones of `before` that left play; thrown: the thrown
    stone's colour; rest: where it came to rest, None if it left play; moved: the
    stones of `before` that moved or left play, so that something hit them; ts:
    the clip's tracks, if they're known.
    gone_to, thrown_to: where those stones left play, a position and a
      direction, or None if they weren't followed that far. thrown_to has
      `short` if the stone never came over the hog line. `burned` if a player
      touched it while it was sliding: then it's the last place before that.
    path: the thrown stone's, as points; empty if it wasn't seen coming."""
    def leaves(track, others) -> tuple[Track, dict | None]:
        k = _burned(track, frames, bare, house, hog, others)
        if k is None:
            return track, _exit(track, hog, others)
        x, y = track.p[k - 1]
        return Track(track.colour, track.t[:k], track.p[:k]), {
            "x": round(float(x), 2), "y": round(float(y), 2), "dx": 0.0, "dy": 0.0, "burned": True}
    ts = tracks(frames, bare, house, 8 * FPS) if ts is None else ts
    left = []
    for i in gone:
        t, others = _hit(ts, before[i]), before[:i] + before[i + 1:]
        left.append(leaves(_follow(t, ts, hog, others), others)[1] if t else None)
    out: dict = {"thrown_to": None, "gone_to": left, "path": []}
    came = _incoming(ts, thrown, hog)
    if came is None:
        if rest is None and not moved:
            out["thrown_to"] = {"x": 0.0, "y": hog, "dx": 0.0, "dy": 1.0, "short": True}
        return out
    whole, struck = _follow(came, ts, hog, before), [before[i] for i in moved]
    if rest is None:
        whole, to = leaves(whole, before)
        out["thrown_to"] = to
        out["path"] = _path(whole, (to["x"], to["y"]) if to else None, struck)
    else:
        end = (rest.x, rest.y)
        out["path"] = _path(min((whole, came), key=lambda t: float(np.hypot(*(np.array(t.p) - end).T).min())), end, struck)
    return out
