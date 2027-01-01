"""Shot diagrams (proof of concept): the stones in play before and after a throw.

Works on the clips of a processed game, using the overhead camera of the house
the throw is played to:
  1. bare_sheet: what that overhead looks like without stones, from clips of
     throws going the other way and from before an end's first throw (that
     house is then empty);
  2. before_after: stone-sized discs that differ from the bare sheet and stay
     put, at the start of the clip (before) and once the stones have stopped;
  3. compare: which stones stayed, moved, arrived or left.

Positions are in feet with the button at (0, 0): x to the right, y towards the
hog line the stone comes over, whichever way the throw goes. The back line is
at y = -6.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Callable

import numpy as np

from . import clips as clips_
from .io.layout import DELIVERY_HOUSE, HACK_AT_TOP, TARGET_HOUSE, panel_box

VERSION = 12
SIZE = (1280, 720)          # frames are analysed at this size
HOUSE_FT = 6.0              # radius of the house (12-foot ring)
STONE_FT = 0.475            # radius of a stone
BACK_FT, SIDE_FT = -6.0, 7.5
BEFORE_S = 11               # the clip starts 5 s before delivery; no stone arrives in its first 11 s
AFTER_S = 10                # s at the clip's end, when the stones have stopped
CLEARING_S = 10             # s from the first stone hit to the last one stopping, at most
SAME_FT = 0.4               # a stone that shifted less than this hasn't moved
NUDGE_FT = 3.0
COLOURS = ("red", "yellow")
BARE_CLIPS = 24             # clips used for the bare sheet


@dataclass
class House:
    """Where the house is in an overhead picture, in pixels."""
    x: float
    y: float
    r: float

    @property
    def stone(self) -> float:
        return self.r * STONE_FT / HOUSE_FT

    def feet(self, px: float, py: float) -> tuple[float, float]:
        k = HOUSE_FT / self.r
        return round((px - self.x) * k, 2), round((py - self.y) * k, 2)


@dataclass
class Stone:
    x: float                # feet, see above
    y: float
    colour: str             # "red" or "yellow"


# ---------------------------------------------------------------- pictures
def duration(clip: str | Path) -> float:
    clip = clips_.at_hand(clip)
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                          str(clip)], capture_output=True, text=True, check=True).stdout
    return float(out)


def overhead(clip: str | Path, house: str, start: float, length: float, fps: float = 1) -> np.ndarray:
    """Frames of one overhead, turned so the back line is at the top."""
    clip = clips_.at_hand(clip)
    w, h = SIZE
    x0, y0, x1, y1 = panel_box(house, (h, w))
    pw, ph = x1 - x0, y1 - y0
    raw = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-threads", "2", "-ss", f"{max(0, start):.2f}",
                          "-i", str(clip), "-t", f"{length:.2f}", "-vf",
                          f"fps={fps},scale={w}:{h},crop={pw}:{ph}:{x0}:{y0}",
                          "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True, check=True).stdout
    n = len(raw) // (pw * ph * 3)
    f = np.frombuffer(raw[:n * pw * ph * 3], np.uint8).reshape(n, ph, pw, 3)
    return f if HACK_AT_TOP[house] else f[:, ::-1, ::-1]


def bare_sheet(clips: list[tuple[Path, str]], house: str, firsts: list[Path] = ()) -> np.ndarray:
    """The overhead of `house` without stones or people. clips: (path, direction).
    firsts: clips of throws to `house` that start with it empty."""
    away = [p for p, d in clips if DELIVERY_HOUSE[d] == house]
    pick = [(away[i], None) for i in np.unique(np.linspace(0, len(away) - 1, BARE_CLIPS).astype(int))] if away else []
    pick += [(p, 0) for p in firsts] + ([(p, 7) for p in firsts] if len(away) < 6 else [])
    if len(pick) < 6:
        # stones lying still would end up in the picture, and bare paint would then look like a stone
        raise ValueError("not enough clips yet to tell what the empty sheet looks like: "
                         "this needs throws in both directions")

    def one(p):
        clip, start = p
        return overhead(clip, house, duration(clip) - 4 if start is None else start, 2)[:1]
    with ThreadPoolExecutor(4) as pool:
        frames = [f for f in pool.map(one, pick) if len(f)]
    if not frames:
        raise ValueError("couldn't read the clips")
    return np.median(np.concatenate(frames), axis=0).astype(np.uint8)


def find_house(bare: np.ndarray) -> House:
    """The 12-foot ring in a bare-sheet picture."""
    import cv2
    h, w = bare.shape[:2]
    best = None
    grey = [cv2.medianBlur(c, 5) for c in (cv2.cvtColor(bare, cv2.COLOR_BGR2GRAY), cv2.cvtColor(bare, cv2.COLOR_BGR2HSV)[..., 1])]
    edges = [np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)) for g in grey]
    edge = cv2.GaussianBlur(np.minimum(sum(edges), 300), (3, 3), 0)
    a = np.linspace(0, 2 * np.pi, 120, endpoint=False)
    for r in np.arange(0.38 * w, 0.49 * w, 1):
        for cy in np.arange(r - 8, r + 12, 1):
            for cx in np.arange(0.42 * w, 0.58 * w, 1):
                x, y = (cx + r * np.cos(a)).astype(int), (cy + r * np.sin(a)).astype(int)
                ok = (x >= 0) & (x < w) & (y >= 0) & (y < h)
                s = edge[y[ok], x[ok]].mean() if ok.sum() > 90 else 0
                if best is None or s > best[0]:
                    best = (s, cx, cy, r)
    return House(*map(float, best[1:]))


def find_hog(bare: np.ndarray) -> float:
    """Row where the hog line (a red band across the sheet) starts, or the
    bottom of the picture."""
    b = bare.astype(int)
    h, w = b.shape[:2]
    mid = b[:, w // 5:-w // 5]
    red = ((mid[..., 2] - np.maximum(mid[..., 0], mid[..., 1])) > 35).mean(axis=1) > 0.5
    rows = np.nonzero(red[int(h * 0.85):])[0]
    return float(int(h * 0.85) + rows[0]) if len(rows) else float(h)


# ---------------------------------------------------------------- stones
# A stone is found in three steps: discs that differ from the bare sheet in each
# frame, discs that stay in one place over several frames, and a small
# classifier (shots_model.json) that tells stones from people standing still.
RINGS = (0, 0.3, 0.55, 0.8, 1.05, 1.35, 1.7)      # of a stone's radius, for the classifier
MODEL = Path(__file__).with_name("shots_model.json")


@dataclass
class Spot:
    """Something stone-sized that stayed in one place."""
    x: float                # pixels
    y: float
    frames: list[int]       # frames it was found in
    colour: str
    features: list[float]


@lru_cache(maxsize=4)
def _discs(r: float):
    n = int(np.ceil(r * 1.75))
    yy, xx = np.mgrid[-n:n + 1, -n:n + 1]
    d = np.hypot(xx, yy)
    parts = d <= r * 0.95, (d >= r * 1.3) & (d <= r * 1.7), d <= r * 0.7
    return [m.astype(np.float32) / m.sum() for m in parts], d / r


def _colours(img):
    import cv2
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    yellow = (h >= 18) & (h <= 38) & (s > 80) & (v > 60)
    red = ((h <= 9) | (h >= 155)) & (s > 65) & (v > 50)
    return red.astype(np.float32), yellow.astype(np.float32)


def candidates(frame: np.ndarray, bare: np.ndarray, house: House):
    """(x, y, redness, yellowness) of the stone-sized discs in one frame."""
    import cv2
    (inner, ring, handle), _ = _discs(house.stone)
    diff = cv2.absdiff(cv2.GaussianBlur(frame, (3, 3), 0), cv2.GaussianBlur(bare, (3, 3), 0)).max(axis=2)
    new = (diff > 20).astype(np.float32)
    pad = dict(borderType=cv2.BORDER_CONSTANT)
    inside, around = cv2.filter2D(new, -1, inner, **pad), cv2.filter2D(new, -1, ring, **pad)
    red, yellow = (cv2.filter2D(c * (diff > 12), -1, handle, **pad) for c in _colours(frame))   # not the paint's
    score = inside - 0.5 * around + 0.3 * np.maximum(red, yellow)
    peak = (score == cv2.dilate(score, np.ones((9, 9)))) & (inside > 0.5) & (around < 0.75)
    peak &= np.maximum(red, yellow) > 0.1        # some of the handle's colour
    e = int(house.stone * 0.7)                   # mostly cut off by the picture's edge
    peak[:e] = peak[-e:] = peak[:, :e] = peak[:, -e:] = False
    return [(float(x), float(y), float(red[y, x]), float(yellow[y, x])) for y, x in zip(*np.nonzero(peak))]


def _cut(img, x, y, n):
    import cv2
    x, y = int(round(x)), int(round(y))
    return cv2.copyMakeBorder(img, n, n, n, n, cv2.BORDER_REPLICATE)[y:y + 2 * n + 1, x:x + 2 * n + 1]


def _features(looks: np.ndarray, bare: np.ndarray, r: float) -> list[float]:
    """What the classifier sees: colour, evenness and difference from the bare
    sheet in rings around the centre, and how much the looks differ."""
    import cv2
    _, d = _discs(r)
    look = np.median(looks, axis=0).astype(np.uint8)
    a, b = (cv2.cvtColor(i, cv2.COLOR_BGR2LAB).astype(np.float32) for i in (look, bare))
    diff, out = np.abs(a - b).sum(axis=2), []
    for lo, hi in zip(RINGS, RINGS[1:]):
        m = (d >= lo) & (d < hi)
        out += [*a[m].mean(0), *a[m].std(0), diff[m].mean(), diff[m].min()]
    still = np.median(np.abs(looks.astype(np.float32) - look).mean(axis=(1, 2, 3)))
    return [float(v) for v in (*out, still)]


def find_spots(frames: np.ndarray, bare: np.ndarray, house: House) -> list[Spot]:
    """Everything stone-sized that stayed put for at least 3 frames."""
    groups: list[list] = []
    for i, f in enumerate(frames):
        for c in candidates(f, bare, house):
            near = next((g for g in groups if np.hypot(g[-1][1] - c[0], g[-1][2] - c[1]) < house.stone * 0.6), None)
            if near is None:
                groups.append([(i, *c)])
            elif near[-1][0] != i:
                near.append((i, *c))
    n, out = int(np.ceil(house.stone * 1.75)), []
    for g in groups:
        if len(g) < 3:
            continue
        x, y = np.median([p[1] for p in g]), np.median([p[2] for p in g])
        looks = np.stack([_cut(frames[p[0]], x, y, n) for p in g])
        red, yellow = np.median([p[3] for p in g]), np.median([p[4] for p in g])
        out.append(Spot(float(x), float(y), [p[0] for p in g], "yellow" if yellow > red else "red",
                        _features(looks, _cut(bare, x, y, n), house.stone)))
    return out


@lru_cache(maxsize=1)
def _model():
    m = json.loads(MODEL.read_text())
    return tuple(np.array(m[k]) for k in ("mean", "scale", "weights"))


def is_stone(spot: Spot) -> bool:
    mean, scale, w = _model()
    return float((np.array(spot.features) - mean) / scale @ w[:-1] + w[-1]) > 0


def in_play(x: float, y: float, hog: float) -> bool:
    """Touching the back line is in; touching the hog line or a side line is out."""
    return BACK_FT - STONE_FT < y < hog - STONE_FT and abs(x) < SIDE_FT - STONE_FT


def _stones(spots: list[Spot], house: House, hog: float, left: list[Spot] = ()) -> list[Stone]:
    """The spots that are in play. left: those still there when the next throw
    starts. A stone that doesn't clear the hog line is out unless it hit a stone
    in play. Players take a hogged one off, so one left there is in play."""
    out: list[Stone] = []
    for s in sorted(spots, key=lambda s: -len(s.frames)):
        x, y = house.feet(s.x, s.y)
        on_line = hog - STONE_FT <= y < hog + 2 * STONE_FT and any(s is o for o in left)
        if (in_play(x, y, hog) or on_line and in_play(x, 0, hog)) and all(np.hypot(x - o.x, y - o.y) > 1.5 * STONE_FT for o in out):
            out.append(Stone(x, y, s.colour))
    return out


# ---------------------------------------------------------------- one throw
def settled(spots: list[Spot], n: int, stopped: int | None = None) -> int:
    """Index of a frame when the last throw of an end has stopped. Players may
    be clearing the house before the clip ends, so take the moment with the most
    stones from when one first came to rest. If that's only long after stones
    began to leave, players put it there, and the throw itself brought none.
    stopped: when the thrown stone was seen to stop, if it was."""
    left = sorted(s.frames[-1] for s in spots if s.frames[0] <= 2)
    came = min((s.frames[0] for s in spots if s.frames[0] > 2), default=12)
    if sum(t < came for t in left) > 1 and came - left[0] > CLEARING_S:
        came = min(12, left[0] - 1)
    if stopped is not None:
        came = min(came, stopped + 1)            # what it hit may only just have left
    first = max(0, min(came + 1, n - 3))
    alive = [sum(s.frames[0] <= t <= s.frames[-1] for s in spots) for t in range(n)]
    return max(range(first, n - 2), key=lambda t: (alive[t], -t))


def _empty(frames, spot: Spot, bare, house: House) -> int:
    """In how many frames the bare sheet is seen at a spot."""
    n = int(np.ceil(house.stone * 1.75))
    (inner, _, _), _ = _discs(house.stone)
    empty = _cut(bare, spot.x, spot.y, n).astype(np.float32)
    return sum((np.abs(_cut(f, spot.x, spot.y, n) - empty).mean(axis=2) * inner).sum() <= 14 for f in frames)


def _hidden(frames, spot: Spot, bare, house: House) -> bool:
    """Whether the bare sheet is never seen at a spot: something covers it throughout."""
    return not _empty(frames, spot, bare, house)


def _stay(spot: Spot, frames, bare, house: House) -> Spot:
    """The spot without a sighting or two before or after the bare sheet was
    seen there: that was someone passing by. A stone seen there for longer on
    both sides never left: a red one hardly shows on red paint."""
    runs = [[spot.frames[0]]]
    for a, b in zip(spot.frames, spot.frames[1:]):
        if b - a > 2 and _empty(frames[a + 1:b], spot, bare, house) >= 2:
            runs.append([])
        runs[-1].append(b)
    long = [r for r in runs if len(r) >= 3]
    return replace(spot, frames=sum(long, [])) if long else spot


def _between(earlier: list[Spot], later: list[Spot], view, bare, house: House) -> list[Spot]:
    """Stones between two throws, seen at the end of one clip and the start of
    the next. view: the frames of each. A stone seen in only one counts if it's
    hidden in the other, or if it's there all through the later one (it came to
    rest after the first clip ended)."""
    def same(s, o):
        return s.colour == o.colour and np.hypot(s.x - o.x, s.y - o.y) < house.stone * 0.7
    out = [s for s in later if any(same(s, o) for o in earlier) or len(s.frames) >= 0.9 * len(view[1])
           or _hidden(view[0], s, bare, house)]
    return out + [s for s in earlier if not any(same(s, o) for o in later) and _hidden(view[1], s, bare, house)]


def before_after(frames: np.ndarray, bare: np.ndarray, house: House, hog: float,
                 previous: np.ndarray | None = None, following: np.ndarray | None = None,
                 first: bool = False, rests: Callable[[list[Stone]], tuple[int, np.ndarray, str] | None] = lambda before: None):
    """Stones in play before and after a throw. frames: its clip at one frame a
    second. previous, following: the clips of the throws before and after it in
    the same end, for a second look at the same stones; None at an end's first
    and last throw. first: nothing has been thrown before it in its end. rests:
    given the stones before, the second in which the thrown stone was seen to
    stop, where (in feet) and its colour."""
    head, late = frames[:BEFORE_S], frames[BEFORE_S:]
    if len(head) < 3 or len(late) < 5:
        raise ValueError("this clip is too short")

    def stones(f, still=False):
        """still: nothing moves in these frames, so what leaves a bare sheet behind was a person."""
        return [s for s in find_spots(f, bare, house) if is_stone(s)
                and _empty(f if still else f[s.frames[-1] + 1:], s, bare, house) < 2]
    before = [] if first else stones(head, still=True)
    if previous is not None and not first:
        tail = previous[-AFTER_S:]
        before = _between(stones(tail), before, (tail, head), bare, house)
    if following is not None:
        tail, nxt = frames[-AFTER_S:], following[:BEFORE_S]
        after = left = _between(stones(tail), stones(nxt, still=True), (tail, nxt), bare, house)
    else:
        spots = [s for s in find_spots(late, bare, house) if is_stone(s)]
        stop = rests(_stones(before, house, hog, before))
        t = settled(spots, len(late), stop and stop[0] - BEFORE_S)
        after = [s for s in (_stay(s, late, bare, house) for s in spots) if s.frames[0] <= t + 1 and s.frames[-1] >= t - 1]
        if stop and abs(stop[0] - BEFORE_S - t) <= 3:                 # someone may stand too close to it for a spot
            x, y = stop[1] * house.r / HOUSE_FT + (house.x, house.y)
            if all(np.hypot(s.x - x, s.y - y) > house.stone * 1.5 for s in after):
                after.append(Spot(float(x), float(y), [t], stop[2], []))
        view = late[max(0, t - 6):t + 3]
        after += [s for s in before if all(np.hypot(s.x - o.x, s.y - o.y) > house.stone * 1.5 for o in after)
                  and _hidden(view, s, bare, house)]
        # no next throw to tell a hogged stone by: it's in play if it was there before, or if it hit another
        still = lambda s, among: any(np.hypot(s.x - o.x, s.y - o.y) < SAME_FT * house.r / HOUSE_FT for o in among)
        left = after if not all(still(s, after) for s in before) else [s for s in after if still(s, before)]
    return _stones(before, house, hog, before), _stones(after, house, hog, left)


def compare(before: list[Stone], after: list[Stone], thrown: str) -> dict:
    """What a throw of colour `thrown` changed, from the two pictures alone.
    was: for each stone after, its index in `before`, or None;
    gone: stones of `before` that left play;
    thrown: index in `after` of the thrown stone, None if it isn't in play;
    extra: how many stones after are explained by neither;
    sure: False when the pictures don't settle which stone is which."""
    was: dict[int, int] = {}

    def match(limit=np.inf, colours=COLOURS):
        pairs = sorted((float(np.hypot(b.x - a.x, b.y - a.y)), i, j) for i, b in enumerate(before)
                       for j, a in enumerate(after) if a.colour == b.colour and a.colour in colours)
        for d, i, j in pairs:
            if d <= limit and j not in was and i not in was.values():
                was[j] = i

    def open_(colour):
        return ([i for i, s in enumerate(before) if s.colour == colour and i not in was.values()],
                [j for j, s in enumerate(after) if s.colour == colour and j not in was])

    match(SAME_FT)                                 # stones that didn't move
    match(colours=[c for c in COLOURS if c != thrown])
    left, new = open_(thrown)
    star, sure = None, True
    if left and new:                               # another stone of its colour moved or went out
        sure = False
        if len(new) <= len(left):                  # a short move is a nudge, a long one a replacement
            match(NUDGE_FT, [thrown])
        else:
            match(colours=[thrown])
        left, new = open_(thrown)
    if new:
        star = new[0]
    extra = [j for j in range(len(after)) if j not in was and j != star]
    return {"was": [was.get(j) for j in range(len(after))],
            "gone": [i for i in range(len(before)) if i not in was.values()],
            "thrown": star, "sure": sure and not extra, "extra": len(extra)}


def explain(before: list[Stone], after: list[Stone], listed: str) -> dict:
    """compare, but if a stone nobody threw turns up and taking the thrown stone
    as the other colour explains everything, the throw list has it wrong.
    colour: the thrown stone's, as seen; listed: as in the throw list."""
    out, colour = compare(before, after, listed), listed
    if out["extra"]:
        other = next(c for c in COLOURS if c != listed)
        swapped = compare(before, after, other)
        if not swapped["extra"] and swapped["thrown"] is not None:
            out, colour = swapped, other
    return {**out, "colour": colour, "listed": listed}


def retrace(result: dict, before: list[Stone], after: list[Stone], ends: dict) -> dict:
    """explain's result, with stones of one colour that moved told apart by where
    they were seen going, not by which places are nearest. ends: where each
    stone of `before`, or the thrown one (None), may have gone, and how it was
    moving when it was last seen."""
    def fit(e, a: Stone) -> float:
        """How badly a place fits: how far it is, or, if the stone was lost while moving, whether it's ahead."""
        step, speed = np.array([a.x - e[0][0], a.y - e[0][1]]), float(np.hypot(*e[1]))
        far = float(np.hypot(*step))
        if far < 0.7 or speed < 0.05:
            return far if far < 0.7 else np.inf
        along = float(step @ e[1]) / speed
        return 0.7 + far / 10 if 0 < along < 6 and np.sqrt(max(0.0, far ** 2 - along ** 2)) < 0.3 + 0.35 * along else np.inf
    was, thrown, sure = list(result["was"]), result["thrown"], result["sure"]
    for c in COLOURS:
        still = {w for a, w in zip(after, was) if w is not None and np.hypot(a.x - before[w].x, a.y - before[w].y) < SAME_FT}
        to = [j for j, a in enumerate(after) if a.colour == c and was[j] not in still and (was[j] is not None or j == thrown)]
        of = [i for i, b in enumerate(before) if b.colour == c and i not in still] + [None] * (c == result["colour"])
        if len(of) < 2 or not to:
            continue
        pairs = sorted((fit(e, after[j]), n, j)
                       for n, i in enumerate(of) for e in ends.get(i, []) for j in to)
        now: dict = {}                           # place after: index in `of`
        for d, n, j in pairs:
            if d < np.inf and j not in now and n not in now.values():
                now[j] = n
        if not now:
            continue
        seen = len(now) == len(to) or len(now) == len(to) - 1 == len(of) - 1      # the last one is what's left
        for j in to:                             # the others stay as they were, if they can
            n = of.index(was[j])
            if j not in now and n not in now.values():
                now[j] = n
        for j in to:
            free = [n for n in range(len(of)) if n not in now.values()]
            if j not in now and free:
                now[j] = min(free, key=lambda n: 99 if of[n] is None else np.hypot(before[of[n]].x - after[j].x, before[of[n]].y - after[j].y))
        for j in to:
            was[j] = of[now[j]]
        if None in of:
            thrown = next((j for j in to if was[j] is None), None)
            sure = sure or seen and not result["extra"]
    return {**result, "was": was, "thrown": thrown, "sure": sure, "gone": [i for i in range(len(before)) if i not in was]}


# ---------------------------------------------------------------- a game
# The overhead picture ends just behind the back line, so of a stone that bites
# the line from behind only part shows, sometimes without any of its handle.
def _sliver(frames: np.ndarray, bare: np.ndarray, house: House, known: list[Stone],
            rows: tuple[float, float] | None = None) -> tuple[float, float, float, str]:
    """How well a stone cut off by the picture's top edge explains what's there
    (1 is perfectly), where its centre would be, in feet, and its colour, "" if
    its handle can't be seen. rows: where to look for its centre, if not at the
    back line."""
    import cv2
    r, line = house.stone, house.y - house.r
    k = int(np.ceil(3 * r))
    look = np.median(frames, axis=0).astype(np.uint8)[:k]
    yy, xx = np.mgrid[:k, :bare.shape[1]]
    free = np.ones(xx.shape, bool)
    for s in known:                              # the ones that are seen whole
        free &= np.hypot(xx - s.x * house.r / HOUSE_FT - house.x, yy - s.y * house.r / HOUSE_FT - house.y) > r * 1.25
    new = cv2.absdiff(cv2.GaussianBlur(look, (3, 3), 0), cv2.GaussianBlur(bare[:k], (3, 3), 0)).max(axis=2) > 45      # not a shadow
    fits = []
    for cy in np.arange(*(rows or (max(3 - r, line - r - 1), max(line, 0.7 * r) + 0.5)), 0.5):
        for cx in range(int(r), bare.shape[1] - int(r)):
            box = slice(None), slice(max(0, int(cx - 2 * r)), int(cx + 2 * r) + 1)
            d = np.hypot(xx[box] - cx, yy[box] - cy)
            disc, ring = (d < r * 0.9) & free[box], (d > r * 1.25) & (d < r * 1.8) & free[box]
            if disc.sum() > 15 and disc.sum() > 0.7 * (d < r * 0.9).sum() and ring.sum() > 15:
                fits.append((float(new[box][disc].mean() - new[box][ring].mean()), cx, cy))
    if not fits:
        return 0.0, 0.0, 0.0, ""
    best = max(fits)[0]
    x, y = np.mean([f[1:] for f in fits if f[0] > best - 0.03 and abs(f[1] - max(fits)[1]) < r], axis=0)
    handle = np.hypot(xx - x, yy - y) < r * 0.6
    share = [float((c * new)[handle].mean()) if handle.sum() > 8 else 0.0 for c in _colours(look)]
    x, y = house.feet(x, y)
    return best, float(x), float(y), COLOURS[int(np.argmax(share))] if max(share) > 0.35 else ""


def lying_out(frames: np.ndarray, bare: np.ndarray, house: House, colour: str, known: list[Stone],
              hog: float | None = None, near: float | None = None) -> tuple[float, float] | None:
    """Where a stone of this colour that's out of play lay before the players took
    it off, if the picture shows it: at the hog line without having cleared it,
    or, if `hog` isn't given, behind the back line at about x = `near`. The
    picture ends about there, so the stone may be cut off. frames: ten a second,
    from when it may have got there. known: the stones in play."""
    r, flip = house.stone, -1 if hog is not None else 1
    k, low = int(np.ceil(3 * r)), (len(bare) - 1 - house.y if flip < 0 else house.y)
    frames, bare = frames[:, ::flip][:, :k], bare[::flip][:k]          # the hog line upside down, as if at the top
    edge = (hog - STONE_FT if flip < 0 else HOUSE_FT + STONE_FT) * house.r / HOUSE_FT
    rows, turned = (3 - r, low - edge + 0.25), House(house.x, low, house.r)
    known = [Stone(s.x, s.y * flip, s.colour) for s in known]
    if rows[0] >= rows[1]:
        return None                                # the picture ends before that
    last = lay = None
    for n in range(0, len(frames) - 8, 5):
        look, at = frames[n:n + 8], None
        middle = np.median(look, axis=0).astype(np.uint8)
        new = np.abs(middle.astype(int) - bare).max(axis=2) > 45
        if (_colours(middle)[COLOURS.index(colour)] * new).sum() > 0.3 * r * r or near is not None and new.sum() > r:
            fit, x, y, c = _sliver(look, bare, turned, known, rows)
            if (fit > 0.55 and c == colour or near is not None and fit > 0.9 and not c) and (near is None or abs(x - near) < 1.2):
                at = x, y * flip
        if at and last and np.hypot(at[0] - last[0], at[1] - last[1]) < 0.3:      # it may still creep on
            lay = at
        elif lay:
            break
        last = at
    return lay


def _covered(frames: np.ndarray, bare: np.ndarray, house: House, x: float, y: float) -> bool:
    """Whether something hides the sheet all through these frames where a stone was cut off."""
    k = int(np.ceil(3 * house.stone))
    yy, xx = np.mgrid[:k, :bare.shape[1]]
    disc = np.hypot(xx - x * house.r / HOUSE_FT - house.x, yy - y * house.r / HOUSE_FT - house.y) < house.stone * 0.9
    return all((np.abs(f[:k].astype(int) - bare[:k]).max(axis=2)[disc] > 25).mean() > 0.8 for f in frames)


def on_back_line(earlier: np.ndarray, later: np.ndarray, bare: np.ndarray, house: House,
                 known: list[Stone]) -> tuple[float, float, str] | None:
    """Where a stone lies that's partly out of the picture, and its colour if that
    shows, or None. It has to be in the same place in both sets of frames, and
    without a handle fit perfectly: a player's shoe can stay put too. Someone may
    also stand over it in one set, if it's perfectly clear throughout the other."""
    a, b = (_sliver(f, bare, house, known) for f in (earlier, later))
    for seen, f, other in ((a, earlier, later), (b, later, earlier)):
        if seen[0] >= 0.95 and _covered(other, bare, house, *seen[1:3]):
            halves = [_sliver(h, bare, house, known) for h in (f[:len(f) // 2], f[len(f) // 2:])]
            if all(h[0] >= 0.95 and np.hypot(h[1] - seen[1], h[2] - seen[2]) < 0.3 for h in halves):
                return seen[1], seen[2], seen[3]
    colour = a[3] or b[3]
    if max(a[0], b[0]) < (0.75 if colour else 0.95) or min(a[0], b[0]) < 0.55 or np.hypot(a[1] - b[1], a[2] - b[2]) > 0.3:
        return None
    return (*max(a, b)[1:3], colour)


_seen: dict = {}                                 # what _brought found out about clips


def _brought(at, sheet: Path, throws, i: int, name: str, bare: np.ndarray, house: House) -> str | None:
    """The colour of a stone on the back line, whose handle is out of the
    picture: that of the one last seen going there, in the throw that brought it."""
    from . import shot_paths
    known = lambda j: (str(sheet), throws[j].clip, throws[j].t, name, round(at[0]))
    j = i - 1
    while _neighbours(throws, j + 1)[0]:         # back to a throw that starts without it
        if (k := (*known(j), "there")) not in _seen:
            s = _sliver(overhead(sheet / "clips" / throws[j].clip, name, 0, 4), bare, house, [])
            _seen[k] = s[0] > 0.55 and np.hypot(s[1] - at[0], s[2] - at[1]) < 0.4
        if not _seen[k]:
            break
        j -= 1
    if j < 0 or not _neighbours(throws, j + 1)[0]:
        return None
    if (k := (*known(j), "colour")) not in _seen:
        frames = overhead(sheet / "clips" / throws[j].clip, name, 0, 99, shot_paths.FPS)
        _seen[k] = shot_paths.arrived(shot_paths.tracks(frames, bare, house, 8 * shot_paths.FPS), at) or throws[j].colour
    return _seen[k]


def _neighbours(throws, i):
    """The throws before and after throw i in its end, or None. None after it
    too if a throw is missing there: its stone lies there by the next one."""
    def ok(j):
        return 0 <= j < len(throws) and (throws[j].end, throws[j].toward) == (throws[i].end, throws[i].toward)
    after = throws[i + 1] if ok(i + 1) else None
    if after and after.stone and throws[i].stone and after.stone > throws[i].stone + 1:
        after = None
    return (throws[i - 1] if ok(i - 1) else None), after


def key(throws, i) -> str:
    """Identifies a throw and the clips its result came from."""
    p, n = _neighbours(throws, i)
    t = throws[i]
    return f"{t.t:.1f} {t.colour} {p.t if p else 0:.1f} {n.t if n else 0:.1f}"


RULES = {"four": 4, "five": 5, "doubles": 3, "off": 0}      # through which stone of an end others are protected
CLOSE_FT = 0.15                                  # how far off a position can be


def protected(shot: dict, stone: int | None, rule: str) -> dict:
    """Which of the stones a throw took out it wasn't allowed to: their indices in
    `before`, and whether one lay so close to the house that it may have been in it.
    Four and five rock protect the other team's guards, between the tee line and the
    hog line and not touching the house; doubles every stone, also the team's own."""
    if not stone or stone > RULES[rule]:
        return {"protected": [], "protected_close": False}
    out, close = [], False
    for i in shot["gone"]:
        s = shot["before"][i]
        gap = float(np.hypot(s["x"], s["y"])) - HOUSE_FT - STONE_FT
        if rule == "doubles":
            out.append(i)
        elif s["colour"] != shot["colour"] and s["y"] > 0 and gap > 0:
            out.append(i)
            close |= gap < CLOSE_FT
    return {"protected": out, "protected_close": close}


def placed(throws) -> int:
    """Stones put in place before each end: two in doubles, where a team throws five."""
    return 2 if max((t.stone or 0 for t in throws), default=0) <= 10 else 0


def most_before(throws, i) -> int | None:
    """How many stones can be in play before throw i: those thrown before it in its end.
    More than that usually means the throw list misses a throw."""
    return throws[i].stone - 1 + placed(throws) if throws[i].stone else None


def _sheet_picture(sheet: Path, throws, house_name: str) -> np.ndarray:
    """The bare sheet, kept in <sheet>/shots/ and made again if the game's clips change."""
    import cv2
    names = hashlib.sha1(" ".join(f"{t.clip}{t.t:.0f}{t.toward}" for t in throws).encode()).hexdigest()[:8]
    path = sheet / "shots" / f"{house_name}_v{VERSION}_{names}.png"
    img = cv2.imread(str(path)) if path.exists() else None
    if img is None:
        firsts = [sheet / "clips" / t.clip for i, t in enumerate(throws)
                  if TARGET_HOUSE[t.toward] == house_name and most_before(throws, i) == 0]
        img = bare_sheet([(sheet / "clips" / t.clip, t.toward) for t in throws], house_name, firsts)
        path.parent.mkdir(exist_ok=True)
        for old in path.parent.glob(f"{house_name}_v*.png"):
            old.unlink()
        cv2.imwrite(str(path), img)
    return img


def analyse(sheet: str | Path, throws, i: int) -> dict:
    """The stones before and after throw i, and where those that went out left play. throws: the game's throws that have clips."""
    from . import shot_paths
    sheet, t = Path(sheet), throws[i]
    if t.colour not in COLOURS:
        raise ValueError("this throw's colour isn't known: set it under Manual corrections")
    name = TARGET_HOUSE[t.toward]
    bare = _sheet_picture(sheet, throws, name)
    house = find_house(bare)
    hog = house.feet(0, find_hog(bare))[1]
    p, n = _neighbours(throws, i)

    def clip(x, start=0.0, length=99.0, fps=1):
        return overhead(sheet / "clips" / x.clip, name, start, length, fps) if x else None

    def rests(before):
        stop = shot_paths.came_to_rest(ts, t.colour, hog, before)
        return stop and (round(stop[0] / shot_paths.FPS), stop[1], t.colour)
    with ThreadPoolExecutor(3) as pool:
        own = pool.submit(clip, t, 0.0, 99.0, shot_paths.FPS)
        prev = pool.submit(lambda: clip(p, duration(sheet / "clips" / p.clip) - AFTER_S) if p else None)
        nxt = pool.submit(clip, n, 0.0, float(BEFORE_S))
        most, frames = most_before(throws, i), own.result()
        ts = shot_paths.not_clothes(shot_paths.tracks(frames, bare, house, 8 * shot_paths.FPS), frames, bare, house)
        before, after = before_after(frames[::shot_paths.FPS], bare, house, hog, prev.result(), nxt.result(), most == 0, rests)
    slow, none = frames[::shot_paths.FPS], most == 0
    head, tail = slow[:BEFORE_S - 5], slow[-6:]

    def cut_off(earlier, later, known: list[Stone]):
        """The stones partly out of the picture at the back line, one after the other."""
        known = list(known)
        while len(known) < 16 and (at := on_back_line(earlier, later, bare, house, known)):
            known.append(Stone(*at))
            yield at
    if not none:
        for x, y, c in cut_off(prev.result()[-6:] if p else slow[BEFORE_S - 5:BEFORE_S], head, before):
            if c := c or _brought((x, y), sheet, throws, i, name, bare, house):
                before.append(Stone(x, y, c))
    if n:
        found = list(cut_off(tail, nxt.result()[:6], after))
    else:                                        # players clear the house after an end's last throw
        looks = [slow[k:k + 6] for k in range(BEFORE_S + 5, len(slow) - 6, 3)]
        found = next((x for f, g in zip(looks, looks[1:]) if (x := list(cut_off(f, g, after)))), [])
    for x, y, c in found:
        stayed = [s.colour for s in before if np.hypot(s.x - x, s.y - y) < SAME_FT]
        after.append(Stone(x, y, c or (stayed[0] if stayed else shot_paths.arrived(ts, (x, y)) or t.colour)))
    result = explain(before, after, t.colour)
    result = retrace(result, before, after, {i: shot_paths.went(ts, before, i, result["colour"], hog) for i in [None, *range(len(before))]})
    rest = None if result["thrown"] is None else after[result["thrown"]]
    moved = {w: a for a, w in zip(after, result["was"])
             if w is not None and np.hypot(a.x - before[w].x, a.y - before[w].y) >= SAME_FT}
    moves = shot_paths.follow(frames, bare, house, hog, before, result["gone"], result["colour"], rest, moved, ts)
    late = frames[BEFORE_S * shot_paths.FPS:]
    lies = lambda to, at: {**(to or {"dx": 0.0, "dy": 0.0}), "x": round(at[0], 2), "y": round(at[1], 2), "lies": True}
    to = moves["thrown_to"]
    if rest is None and (to is None or to.get("short")) and (at := lying_out(late, bare, house, result["colour"], after, hog)):
        moves["thrown_to"] = {**lies(None, at), "short": True}
    elif rest is None and to and to.get("over") == "back" and (at := lying_out(late, bare, house, result["colour"], after, near=to["x"])):
        moves["thrown_to"] = lies(to, at)
    for k, (w, to) in enumerate(zip(result["gone"], moves["gone_to"])):
        if to and to.get("over") == "back" and (at := lying_out(late, bare, house, before[w].colour, after, near=to["x"])):
            moves["gone_to"][k] = lies(to, at)
    too_many = most is not None and (len(before) > most or len(after) > most + 1)
    return {"hog": hog, "too_many": too_many, "before": [asdict(s) for s in before],
            "after": [asdict(s) for s in after], **moves, **result}
