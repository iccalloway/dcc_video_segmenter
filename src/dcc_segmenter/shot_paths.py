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
LATEST_S = 30               # s into a clip; the thrown stone is over the hog line by then, usually after 13 to 25
GAP = 7                     # frames a stone may go unseen, under a broom or a sweeper
REACH_FT = 1.0              # how far from where it's expected a stone is looked for
CONTRAST = {"red": 12, "yellow": 25}     # how much more colour the handle has than the granite
FAINT_RED = 4.5
FAST_FT = 2.2               # the most a stone moves in a frame
TOUCH = 0.02                # how much of the ring around a stone a broom at it covers, at least
TOUCHES = 4                 # in a row; anything passing by is gone sooner
TURNED = 0.94               # cosine of how far a stone that slides by itself turns at most, while it's fast
EVERY = 5                   # frames between the positions that are kept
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


def not_clothes(ts: list[Track], frames: np.ndarray, bare: np.ndarray, house: S.House) -> list[Track]:
    """The tracks without those of someone in red, whose jacket reaches well past
    the size of a stone. Only a track's first half counts: later on, a skip may
    be sweeping the stone out."""
    import cv2
    r, scale = house.stone, house.r / S.HOUSE_FT
    n = int(4 * r)

    def spills(f: int, p) -> bool:
        x, y = p[0] * scale + house.x, p[1] * scale + house.y
        cut = slice(max(0, int(y) - n), int(y) + n), slice(max(0, int(x) - n), int(x) + n)
        a, b = frames[f][cut].astype(np.int32), bare[cut].astype(np.int32)
        red = (a[..., 2] - a[..., :2].max(axis=2) > 45) & (np.abs(a - b).max(axis=2) > 35)
        yy, xx = np.mgrid[cut[0].start:cut[0].start + a.shape[0], cut[1].start:cut[1].start + a.shape[1]]
        d = np.hypot(xx - x, yy - y)
        _, part = cv2.connectedComponents(red.astype(np.uint8))
        same = np.isin(part, np.setdiff1d(part[d < r * 0.8], [0]))
        ring = (d > r * 1.15) & (d < r * 2.2)
        return bool(ring.any() and same[ring].mean() > 0.12)

    def person(t: Track) -> bool:
        k = np.unique(np.linspace(0, len(t.t) // 2, 15).astype(int))
        return t.colour == "red" and t.length > MOVED_FT / 2 and float(np.mean([spills(t.t[i], t.p[i]) for i in k])) >= 0.2
    return [t for t in ts if not person(t)]


def _incoming(ts: list[Track], colour: str, hog: float, before: list[S.Stone], rest=None) -> Track | None:
    """The thrown stone coming in: nearly straight down the sheet, which people
    walking or sweeping beside it aren't, unless it ends where the thrown stone
    came to rest (`rest`, if known). What starts where a stone of its colour lay
    is that stone: a guard near the hog line that was hit. And a stone doesn't
    come back up the sheet, so what starts beyond `rest` is someone walking, as is
    what turns up late. One that got to `rest` comes before any other: a sweeper
    may be followed better than the stone."""
    best = None                                  # (whether it got to `rest`, how far and straight it came), the track
    ts = [t for t in ts if t.t[0] < LATEST_S * FPS and (rest is None or t.p[0][1] > rest.y - 1)]
    ts = [t for t in ts if not any(s.colour == colour and np.hypot(s.x - t.p[0][0], s.y - t.p[0][1]) < 0.6 for s in before)]
    for t in ts:
        p = np.array(t.p)
        got_there = rest is not None and np.hypot(rest.x - p[-1, 0], rest.y - p[-1, 1]) < 1.5 and p[0, 1] - p[-1, 1] > 5
        if t.colour != colour or p[0, 1] < hog - (9 if got_there else 6) or p[0, 1] - p[:, 1].min() < 2:
            continue
        # one that hits a guard soon after the hog line turns there, so then only the way up to that counts,
        # and it says half as much
        soon = p[0, 1] > hog - 1.5 and p[0, 1] - p[:, 1].min() > 5
        for ft in (5, 3) if soon else (5,):
            q = p[p[:, 1] > p[0, 1] - ft]
            if len(q) < 4 or np.ptp(q[:, 1]) < 1.5:
                continue
            slope, at = np.polyfit(q[:, 1], q[:, 0], 1)
            rough = float(np.abs(q[:, 0] - slope * q[:, 1] - at).mean())
            if abs(slope) < 0.25 and rough < 0.12:
                score = got_there, (1 if ft == 5 else 0.5) * (p[0, 1] - p[:, 1].min()) / (0.05 + rough)
                best = max(best or (score, t), (score, t), key=lambda x: x[0])
                break
    if best is None and rest is not None:        # a slow stone that curls a lot
        slow = [t for t in ts if t.colour == colour and t.p[0][1] > hog - 3 and t.length > MOVED_FT
                and np.hypot(rest.x - t.p[-1][0], rest.y - t.p[-1][1]) < 0.5]
        return max(slow, key=lambda t: len(t.t), default=None)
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
            struck = _near(t.p[0], others, 1.8) and turn > 0.2 and 0 < along < np.hypot(*v) * gap + 1.5 and aside < 0.3 + 0.15 * along
            if slower and (hit and far < 2 and turn > 0.2 or struck) or _carries_on(out, t):      # struck: seen again as it hits
                nxt.append((aside + 2 * (1 - turn) + 0.02 * gap, t))
        if not nxt:
            return out
        t = min(nxt, key=lambda x: x[0])[1]
        used.add(id(t))
        out.t += t.t
        out.p += t.p


def _over(p, d, hog: float) -> str:
    """Which line a stone at p heading in direction d goes out over first, or
    went out over if p is already past one."""
    left = {"back": p[1] - (S.BACK_FT - S.STONE_FT), "side": S.SIDE_FT - S.STONE_FT - abs(p[0]), "hog": hog - S.STONE_FT - p[1]}
    speed = {"back": -d[1], "side": np.sign(p[0]) * d[0], "hog": d[1]}
    when = {k: left[k] / speed[k] for k in left if speed[k] > 0.05}
    return min(when, key=when.get) if when else min(left, key=left.get)


def _exit(track: Track, hog: float, others: list[S.Stone], view: tuple[float, float] = (-np.inf, np.inf)) -> dict | None:
    """Where a stone known to have gone out left play: its last point or, if it
    was lost while moving, where it was heading. None if that can't be told.
    view: how far the picture reaches to the sides, which is short of the side lines."""
    p, v = np.array(track.p[-1]), track.heading()
    edge = p[1] < S.BACK_FT + 0.5 or abs(p[0]) > S.SIDE_FT - 1.2
    lost, side = p, np.sign(p[0])
    if S.in_play(*p, hog) and not edge:
        if np.hypot(*v) < 0.03 or _near(p, others, 1.5):
            return None                          # stopped, or lost in a collision
        while S.in_play(*p, hog):
            p = p + v
    d = _unit(v) if np.hypot(*v) > 0.02 else np.array([0.0, -1.0 if p[1] < hog / 2 else 1.0])
    over = _over(p, d, hog)
    if over == "back" and lost[1] > S.BACK_FT + 3 and side * v[0] > -0.02 and min(lost[0] - view[0], view[1] - lost[0]) < 0.9:
        over, p = "side", np.array([side * (S.SIDE_FT - S.STONE_FT), lost[1]])      # it left the picture there, and didn't come back into it
    if over == "side":                           # most drift over it: point across the line, not along it
        d = _unit(np.array([side * np.abs(d).max(), d[1]]))
    return {"x": round(float(p[0]), 2), "y": round(float(p[1]), 2), "dx": round(float(d[0]), 2), "dy": round(float(d[1]), 2),
            "over": over}


def _pushed(track: Track, others: list[S.Stone]) -> bool:
    """Whether a player pushed the stone along, as they do to clear away one that
    was hogged: it turned with nothing there to hit, and was as fast as before.
    A stone that slides by itself only curls that much when it has almost stopped."""
    t, p = np.array(track.t), np.array(track.p)
    way = track.heading(first=True)
    for k in range(FPS, len(t) - FPS // 2):
        on = (t >= t[k]) & (t <= t[k] + FPS)
        if any(_near(q, others, 1.8) for q in p[on]):
            return False                         # it may have hit that one
        if on.sum() > FPS // 2 and t[on][-1] - t[k] >= 0.7 * FPS:
            v = np.polyfit(t[on], p[on], 1)[0]
            if np.hypot(*v) < 0.2 * np.hypot(*way):
                return False                     # it stopped first, so it did come this far
            if np.hypot(*v) > max(0.2, 0.8 * np.hypot(*way)) and _unit(v) @ _unit(way) < TURNED:
                return True
    return False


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
        if len(close[k:k + TOUCHES]) == TOUCHES and all(close[k:k + TOUCHES]) and np.hypot(*(at[k + TOUCHES - 1] - at[k])) > 0.3 \
                and _disturbed(track, k):
            return k
    p, v = np.array(track.p[-1]), track.heading()
    ahead = [(track.t[-1] + i, p + v * i) for i in range(1, 2 * FPS)]
    ahead = [(t, q) for t, q in ahead if t < len(frames) and S.in_play(*q, hog)]
    if p[1] < 0 and S.in_play(*p, hog) and np.hypot(*v) > 0.03 and len(ahead) >= 2 and \
            np.mean([min(beside(t, q)) > 0.4 for t, q in ahead[:6]]) > 0.6 and sum(beside(t, q)[1] < 0.2 for t, q in ahead) >= 3:
        return len(track.p)                      # it went under a player and didn't come out where it should have
    return None


def _disturbed(track: Track, k: int) -> bool:
    """Whether a stone slowed down or turned at about its k-th point, and stayed
    so, more than one that's left alone does. A skip may sweep it out from right
    beside it, without touching it."""
    t, p = np.array(track.t), np.array(track.p)
    way = lambda i: np.polyfit(t[i], p[i], 1)[0]
    for j in range(max(5, k - 1), min(k + FPS, len(t) - 5)):
        v, w = way(slice(max(0, j - 15), j + 1)), way(slice(j, None))
        if np.hypot(*v) > 0.1 and (np.hypot(*w) < 0.65 * np.hypot(*v) or _unit(v) @ _unit(w) < 0.9):
            return True
    return False


def _hit(ts: list[Track], stone: S.Stone, others: list[S.Stone]) -> list[Track]:
    """What may be the track of a stone that was hit, the longest first: it starts
    where the stone lay or, if it was first seen a little later, leads straight
    away from there."""
    at = np.array([stone.x, stone.y])
    near = lambda t, s: min(np.hypot(s.x - p[0], s.y - p[1]) for p in t.p[:5])
    ts = [t for t in ts if t.colour == stone.colour and t.length > MOVED_FT
          and not any(near(t, o) < min(0.5, near(t, stone)) for o in others if o.colour == stone.colour)]      # that one's
    here = [t for t in ts if min(np.hypot(*(at - p)) for p in t.p[:5]) < 1.2]
    later = [t for t in ts if not any(t is x for x in here) and np.hypot(*(at - t.p[0])) < 4
             and _unit(np.array(t.p[0]) - at) @ _unit(np.array(t.p[min(4, len(t.p) - 1)]) - t.p[0]) > 0.9]
    long = lambda x: sorted(x, key=lambda t: -t.length)
    return long(here) + long(later)


def _nudged(ts: list[Track], stone: S.Stone, end: np.ndarray) -> list[Track]:
    """Tracks of a stone that was only pushed a little, to a place that's known.
    It may have been seen only from somewhere on its way there."""
    at = np.array([stone.x, stone.y])

    def from_there(t: Track) -> bool:
        step, way = np.array(t.p[0]) - at, end - at
        along = float(step @ _unit(way))
        return np.hypot(*step) < 0.4 or (t.length > 0.7 and 0 < along < np.hypot(*way) and np.hypot(*(step - along * _unit(way))) < 0.4)
    return [t for t in ts if t.colour == stone.colour and np.hypot(*(end - t.p[-1])) < 0.4 and from_there(t)]


def _but(ts: list[Track], one: Track | None) -> list[Track]:
    return [t for t in ts if t is not one]


def went(ts: list[Track], before: list[S.Stone], i: int | None, colour: str, hog: float) -> list[tuple]:
    """Where stone i of `before`, or the thrown one (None), may have been last
    seen if it moved, and how it was moving then, in feet per frame."""
    others = [s for k, s in enumerate(before) if k != i]
    came = _incoming(ts, colour, hog, before)
    found = [t for t in [came] if t] if i is None else _hit(_but(ts, came), before[i], others)
    found = [_follow(t, ts, hog, others) for t in found]
    return [(np.array(t.p[-1]), t.heading()) for t in found]


def came_to_rest(ts: list[Track], colour: str, hog: float, before: list[S.Stone]) -> tuple[int, np.ndarray] | None:
    """The frame in which the thrown stone stopped in play, and where; None if
    it wasn't followed that far."""
    came = _incoming(ts, colour, hog, before)
    if came is None:
        return None
    track = _follow(came, ts, hog, before)
    t, p = np.array(track.t), np.array(track.p)
    for k in range(5, len(t)):
        lies = (t >= t[k]) & (t < t[k] + 2 * FPS)
        if lies.sum() > FPS and t[lies][-1] >= t[k] + 1.5 * FPS and np.hypot(*(p[lies] - p[k]).T).max() < S.SAME_FT:
            at = np.median(p[lies], axis=0)
            return (int(t[k]), at) if S.in_play(*at, hog) else None
    return None


def _strays(p: np.ndarray, start: np.ndarray | None, end: np.ndarray | None) -> np.ndarray:
    """Which of the points a stone was seen at between two places are too far
    from any curve it can have taken: a broom or a foot. start, end: where it
    has to begin and finish, if known."""
    a, b = p[0] if start is None else start, p[-1] if end is None else end
    along = _unit(b - a)
    if len(p) < 3 or not along.any():
        return np.zeros(len(p), bool)
    across, size = np.array([-along[1], along[0]]), float(np.hypot(*(b - a)))
    u, v = (p - a) @ along / size, (p - a) @ across
    # a straight line plus a bend: a stone curls one way, a little more as it slows
    m = np.stack([1 - u, u, u * (1 - u), u * (1 - u) * (2 * u - 1)], axis=1)
    known, w = np.array([1e3 * (start is not None), 1e3 * (end is not None), 0.02, 0.1]), np.ones(len(p))
    for reach in np.geomspace(1.5, 0.2, 15):     # points far from the curve count for less and less
        off = np.abs(m @ np.linalg.solve(m.T @ (m * w[:, None]) + np.diag(known + 1e-6), m.T @ (w * v)) - v)
        w = 1 / (1 + (off / reach) ** 2)
    return (off > 0.5) | (u < -0.1) | (u > 1.1)


@dataclass
class Move:
    """A stone that moved. stone: its index in `before`, None for the thrown one;
    begin: the frame it started moving; end: where it went, if known."""
    stone: int | None
    track: Track
    begin: float
    end: np.ndarray | None
    hits: list[tuple[float, np.ndarray, int]] = field(default_factory=list)      # when, where it was, which stone

    def at(self, t: np.ndarray) -> np.ndarray:
        """Where it was at some frames; carries on for a moment after it was last seen."""
        k, p = self.track.t, np.array(self.track.p)
        out = np.stack([np.interp(t, k, p[:, i]) for i in (0, 1)], axis=1)
        return out + self.track.heading() * np.clip(t - k[-1], 0, FPS)[:, None]


def _began(track: Track, at: np.ndarray) -> float:
    """The frame in which a stone that lay at a place started to move."""
    d = np.hypot(*(np.array(track.p) - at).T)
    away = int(np.argmax(d > 1.2)) if (d > 1.2).any() else len(d)
    near = np.nonzero(d[:away] < 0.4)[0]
    if len(near):
        return float(track.t[near[-1]])
    return float(track.t[0] - min(FPS, d[0] / max(0.05, float(np.hypot(*track.heading(first=True))))))


def _contact(by: Move, struck: Move, lay: np.ndarray) -> tuple[float, float, np.ndarray] | None:
    """When and where `by` was when it hit a stone that lay at a place, with how
    badly that fits; None if it wasn't there when the stone started to move."""
    t = np.arange(max(by.begin, by.track.t[0], struck.begin - 2.5 * FPS), struck.begin + 0.4 * FPS, 0.1)
    if not len(t):
        return None
    p = by.at(t)
    d = np.hypot(*(p - lay).T)
    k = int(np.argmax(d <= 2 * S.STONE_FT)) if (d <= 2 * S.STONE_FT).any() else int(d.argmin())
    if d[k] > 1.7:
        return None
    side = _unit(p[k] - lay)
    return float(max(0.0, d[k] - 2 * S.STONE_FT) + 0.03 * abs(t[k] - struck.begin)), float(t[k]), lay + side * 2 * S.STONE_FT


def _collisions(moves: list[Move], before: list[S.Stone]):
    """Works out which stone hit which, from the thrown stone on."""
    known, left = [m for m in moves if m.stone is None], [m for m in moves if m.stone is not None]
    lay = lambda m: np.array([before[m.stone].x, before[m.stone].y])

    def passed_on(by: Move, m: Move) -> bool:
        """Whether two stones lay touching and left together: then the first pushed the other."""
        return by.stone is not None and abs(by.begin - m.begin) <= 0.5 * FPS and np.hypot(*(lay(by) - lay(m))) < 1.3
    while left:
        found = [(c, by, m) for m in left for by in known
                 if (c := _contact(by, m, lay(m)))]
        if found:
            first = min(found, key=lambda x: x[0][1])[2]     # the next one that was reached
            found = [x for x in found if x[2] is first]
            (_, t, p), by, m = min(found, key=lambda x: x[0][0] - passed_on(x[1], x[2]))
            by.hits.append((t, p, m.stone))
        else:
            m = min(left, key=lambda m: m.begin)     # what hit it wasn't seen
        known.append(m)
        left = [x for x in left if x is not m]


def _grazes(moves: list[Move], before: list[S.Stone]):
    """Adds the hits that didn't move the other stone, or too little to tell: the
    stones came as close as touching while the one passing by was seen."""
    still = [i for i in range(len(before)) if all(m.stone != i for m in moves)]
    for m in moves:
        seen = np.array(m.track.t)
        t = np.arange(max(m.begin, seen[0]), seen[-1] + 0.1, 0.1)
        for i in still:
            if not len(t):
                continue
            lay = np.array([before[i].x, before[i].y])
            d = np.hypot(*(m.at(t) - lay).T)
            k = int(d.argmin())
            away = np.nonzero(np.hypot(*(m.at(t[:k + 1]) - m.at(t[k:k + 1])).T) > 0.25)[0]
            near, k = d[k], int(away[-1]) + 1 if len(away) else 0      # if it stopped there, when it came
            if near < 0.95 * 2 * S.STONE_FT and np.abs(seen - t[k]).min() <= 3 and (m.stone is None or np.hypot(*(lay - [before[m.stone].x, before[m.stone].y])) > 1.3):
                m.hits.append((float(t[k]), lay + _unit(m.at(t[k:k + 1])[0] - lay) * 2 * S.STONE_FT, i))


def _unseen_hit(moves: list[Move], before: list[S.Stone], rest: S.Stone | None) -> dict | None:
    """Where the thrown stone hit the first one that moved, if it wasn't seen
    coming: nothing else can have. That stone left directly away from it."""
    m = min(moves, key=lambda m: m.begin, default=None)
    if m is None or m.track.length < MOVED_FT:
        return None
    lay = np.array([before[m.stone].x, before[m.stone].y])
    away = [p - lay for p in np.array(m.track.p) if np.hypot(*(p - lay)) > 1]
    if not away or _unit(away[0])[1] > -0.3:     # it can't have been pushed that way
        return None
    x, y = lay - _unit(away[0]) * 2 * S.STONE_FT
    if rest is not None and rest.y > y + 1.5:
        return None                              # nor does it come back that far
    return {"x": round(float(x), 2), "y": round(float(y), 2), "t": round(m.begin / FPS, 2), "hit": m.stone}


def _points(m: Move, lay: np.ndarray | None) -> list[dict]:
    """Where a stone was seen every half second on its way, and where it was when it hit others."""
    t, p = np.array(m.track.t), np.array(m.track.p)
    keep = t > m.begin
    if m.end is not None:
        d = np.hypot(*(p - m.end).T)
        keep &= np.arange(len(t)) <= int(np.argmax(d < max(0.3, d.min() + 0.01)))      # then it lies there
    stops = [(-np.inf, lay, None), *sorted(m.hits, key=lambda h: h[0]), (np.inf, m.end, None)]
    out = []
    for (t0, a, _), (t1, b, hit) in zip(stops, stops[1:]):
        k = np.nonzero(keep & (t > t0) & (t < t1))[0]
        k = k[~_strays(p[k], a, b)] if len(k) else k
        for beat in range(0, int(t[-1]) + EVERY, EVERY):
            near = k[np.abs(t[k] - beat) <= 1]
            if len(near):
                j = near[np.abs(t[near] - beat).argmin()]
                out.append({"x": p[j, 0], "y": p[j, 1], "t": t[j] / FPS})
        if hit is not None:
            out.append({"x": b[0], "y": b[1], "t": t1 / FPS, "hit": hit})
    return [{k: v if k == "hit" else round(float(v), 2) for k, v in x.items()} for x in out]


def follow(frames: np.ndarray, bare: np.ndarray, house: S.House, hog: float, before: list[S.Stone],
           gone: list[int], thrown: str, rest: S.Stone | None, moved: dict[int, S.Stone],
           ts: list[Track] | None = None) -> dict:
    """What happened to the stones that moved. frames: the clip at FPS frames a
    second; gone: the stones of `before` that left play; thrown: the thrown
    stone's colour; rest: where it came to rest, None if it left play; moved:
    where the stones of `before` that moved but stayed in play came to rest; ts:
    the clip's tracks, if they're known.
    gone_to, thrown_to: where those stones left play, a position and a
      direction, or None if they weren't followed that far. `over`: the line
      they went out over (back, side or hog). thrown_to has `short` instead if
      the stone never came over the hog line. `burned` if a player
      touched it while it was sliding: then it's the last place before that.
    moves: for each stone that was seen moving, `stone` (its index in `before`,
      None for the thrown one) and `points`: where it was seen, every half
      second, and where it was when it hit another (`hit`, that one's index).
      t is in seconds from the clip's start."""
    view = house.feet(0, 0)[0], house.feet(bare.shape[1], 0)[0]

    def leaves(track, others) -> tuple[Track, dict | None]:
        k = _burned(track, frames, bare, house, hog, others)
        if k is None:
            return track, _exit(track, hog, others, view)
        x, y = track.p[k - 1]
        return Track(track.colour, track.t[:k], track.p[:k]), {
            "x": round(float(x), 2), "y": round(float(y), 2), "dx": 0.0, "dy": 0.0, "burned": True}

    def spot(to) -> np.ndarray | None:
        return np.array([to["x"], to["y"]]) if to else None
    ts = tracks(frames, bare, house, 8 * FPS) if ts is None else ts
    out: dict = {"thrown_to": None, "gone_to": [], "moves": []}
    moves: list[Move] = []
    came = _incoming(ts, thrown, hog, before, rest)
    for i in [*gone, *moved]:
        others, to = before[:i] + before[i + 1:], None
        found = [_follow(t, ts, hog, others) for t in _hit(_but(ts, came), before[i], others)]
        if i in moved:
            found += _nudged(_but(ts, came), before[i], np.array([moved[i].x, moved[i].y]))
        if found:
            if i in gone:
                t, to = leaves(found[0], others)
                end = spot(to)
            else:
                end = np.array([moved[i].x, moved[i].y])
                off = [float(np.hypot(*(end - t.p[-1]))) for t in found]
                t = found[0] if min(off) > 1 else found[int(np.argmin(off))]
            moves.append(Move(i, t, _began(t, np.array([before[i].x, before[i].y])), end))
        if i in gone:
            out["gone_to"].append(to)
    if came is not None and any(m.begin < came.t[0] - FPS / 2 for m in moves):
        came = None                              # someone walking by, after the stone had hit another
    whole = None if came is None else _follow(came, ts, hog, before)
    if rest is None and not gone and not moved and whole is not None and _pushed(whole, before):
        came = None                              # the clean-up: the throw itself was hogged
    if came is not None:
        if rest is None:
            whole, out["thrown_to"] = leaves(whole, before)
            end = spot(out["thrown_to"])
        else:
            end = np.array([rest.x, rest.y])
            whole = min((whole, came), key=lambda t: float(np.hypot(*(np.array(t.p) - end).T).min()))
        moves.append(Move(None, whole, float(whole.t[0]) - 1, end))
    elif rest is None and not gone and not moved:
        out["thrown_to"] = {"x": 0.0, "y": hog, "dx": 0.0, "dy": 1.0, "short": True}
    _collisions(moves, before)
    _grazes(moves, before)
    if came is None and (first := _unseen_hit(moves, before, rest)):
        out["moves"].append({"stone": None, "points": [first]})
    out["moves"] += [{"stone": m.stone, "points": _points(m, None if m.stone is None else np.array([before[m.stone].x, before[m.stone].y]))}
                    for m in moves]
    return out
