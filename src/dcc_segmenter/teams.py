"""Which colour (yellow/red) threw first in each end.

Yellow handles are distinct on every sheet (house colours vary: Sheet 2's
houses are red/black, so red stones are unreliable to see). For each throw,
count yellow stone handles in the target-house overhead just before the
throw and once the stone has settled; the change votes for the thrower:
  +  yellow added a stone   -> vote odd/even group of this throw = yellow
  -  a yellow was removed   -> vote this throw = red
Stones alternate within an end, so one majority vote per end decides which
colour threw the odd-numbered stones.
"""
import cv2
import numpy as np
from .layout import crop

# stone handles: hue 27-31, sat 150+. Sheet 4's lime four-foot paint is hue
# ~36, sat ~125, so the range stops short of it.
YELLOW_LO, YELLOW_HI = (18, 140, 120), (33, 255, 255)


def yellow_count(frame, house):
    c = crop(frame, house)
    hsv = cv2.cvtColor(c, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, YELLOW_LO, YELLOW_HI)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(m)
    h = c.shape[0]  # scale area limits with resolution (calibrated at 355 px tall)
    k = (h / 355) ** 2
    return int(sum(1 for i in range(1, n) if 12 * k <= stats[i, cv2.CC_STAT_AREA] <= 220 * k))


def yellow_blobs_y(frame, house):
    """Normalised vertical positions (0 top, 1 bottom) of yellow handles."""
    c = crop(frame, house)
    hsv = cv2.cvtColor(c, cv2.COLOR_BGR2HSV)
    m = cv2.morphologyEx(cv2.inRange(hsv, YELLOW_LO, YELLOW_HI), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    n, _, stats, cent = cv2.connectedComponentsWithStats(m)
    h = c.shape[0]
    k = (h / 355) ** 2
    return [cent[i][1] / h for i in range(1, n) if 12 * k <= stats[i, cv2.CC_STAT_AREA] <= 220 * k]


def doubles_first(frame, house):
    """Mixed doubles: before an end one stone per team is pre-placed, one in
    the house and one as a centre guard; the guard's team throws first.
    The overhead shows the rings in one half (top half for the scoreboard
    house, bottom half for the window house) and the guard area in the other.
    Returns 'yellow', 'red' or None (no single yellow stone to judge by)."""
    ys = yellow_blobs_y(frame, house)
    if len(ys) != 1:
        return None
    guard_side = ys[0] > 0.5 if house == "over_blue" else ys[0] < 0.5
    return "yellow" if guard_side else "red"


def doubles_start(frame_at, throws, ts):
    """(first-throwing colour or None, True if a yellow stone was thrown
    before the end's first detected throw). Looks from just after the
    previous end (pre-placement) up to the first detected throw."""
    house = "over_blue" if ts[0]["dir"] == "to_scoreboard_end" else "over_red"
    t1 = ts[0]["t"]
    prev = [t["t"] for t in throws if t["t"] < t1]
    t0 = max(prev[-1] + 40 if prev else t1 - 150, t1 - 240)
    run = []   # the placed stones must sit still for 3 samples (15 s)
    for sec in np.arange(t0, t1 - 1, 5):
        f = frame_at(sec)
        if f is None:
            continue
        ys = yellow_blobs_y(f, house)
        first = doubles_first(f, house)
        if first and run and run[-1][0] == first and abs(run[-1][1] - ys[0]) < 0.02:
            run.append((first, ys[0]))
        else:
            run = [(first, ys[0])] if first else []
        if len(run) >= 3:
            n0 = len(ys)
            later = [len(yellow_blobs_y(g, house)) for g in (frame_at(t1 - d) for d in (4, 2)) if g is not None]
            return first, bool(later) and min(later) > n0
    return None, False


SKIP_COST = 0.6   # cost of assuming one undetected throw inside an end


def _weight(y, r):
    """Confidence of a literal colour reading from its frame votes."""
    if y + r == 0:
        return 0.0
    return abs(y - r) / (y + r) * min(1.0, (y + r) / 3)


def number_end(group, n, prior=None):
    """Stone numbers and colours for one end's throws (time order) from each
    stone's own colour (th['lit'], th['lit_w']). Colours alternate within an
    end, so two same-colour throws in a row mean a throw went undetected
    between them: numbering skips one. Dynamic programme over (first colour,
    stone number per throw); prior is the expected first colour, if any.
    Returns (first_colour, [stone numbers], cost margin)."""
    other = {"yellow": "red", "red": "yellow"}
    k = len(group)
    results = {}
    for first in ("yellow", "red"):
        def miss(i, stone):
            col = first if stone % 2 else other[first]
            lit = group[i].get("lit")
            return group[i].get("lit_w", 0) if lit and lit != col else 0.0
        INF = float("inf")
        # dp[i][s]: best cost with throw i as stone s
        dp = [[INF] * (n + 1) for _ in range(k)]
        back = [[0] * (n + 1) for _ in range(k)]
        for st in range(1, n - k + 2):
            dp[0][st] = SKIP_COST * (st - 1) + miss(0, st)
        for i in range(1, k):
            for st in range(i + 1, n - (k - 1 - i) + 1):
                best, arg = INF, 0
                for sp in range(i, st):
                    c = dp[i - 1][sp] + SKIP_COST * (st - sp - 1)
                    if c < best:
                        best, arg = c, sp
                dp[i][st] = best + miss(i, st)
                back[i][st] = arg
        last = min(range(1, n + 1), key=lambda st: dp[k - 1][st])
        cost = dp[k - 1][last] + (1.5 if prior and prior != first else 0)
        stones = [last]
        for i in range(k - 1, 0, -1):
            stones.append(back[i][stones[-1]])
        results[first] = (cost, stones[::-1])
    best = min(results, key=lambda f: results[f][0])
    margin = results[other[best]][0] - results[best][0]
    return best, results[best][1], margin


def assign_teams(video, throws, stones_per_end=16):
    """Sets th['team'], th['stone'] (renumbered around undetected throws),
    th['lit'] (the colour seen on the delivered stone itself) and
    th['team_vote'] (confidence: cost margin x10) in place."""
    from .handle import throw_colour
    cap = cv2.VideoCapture(video)

    def frame_at(sec):
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0, sec) * 1000)
        ok, f = cap.read()
        return f if ok else None

    for th in throws:
        if th["flag"].startswith("suspect"):
            th["lit"], th["lit_w"] = None, 0.0
            continue
        th["lit"], y, r = throw_colour(frame_at, th["t"], th["dir"])
        th["lit_w"] = _weight(y, r)

    for e in sorted({t["end"] for t in throws}):
        grp = [t for t in throws if t["end"] == e]
        if grp[0]["flag"].startswith("suspect"):
            for t in grp:
                t["team"], t["team_vote"] = None, 0
            continue
        prior = None
        if stones_per_end == 10:   # doubles: the pre-placed guard's team throws first
            prior, _ = doubles_start(frame_at, throws, grp)
        first, stones, margin = number_end(grp, stones_per_end, prior)
        other = {"yellow": "red", "red": "yellow"}
        for t, st in zip(grp, stones):
            t["stone"] = st
            t["team"] = first if st % 2 else other[first]
            t["team_vote"] = int(round(margin * 10))
            if t["lit"] and t["lit_w"] >= 0.5 and t["lit"] != t["team"] and not t["flag"]:
                t["flag"] = f"stone looked {t['lit']}"
    return throws


def occupancy(video, step=5, width=960):
    """Yellow stones in each house overhead every `step` s, as an array of
    rows (t, n_scoreboard_house, n_window_house). Pixels yellow in most
    samples (e.g. Sheet 4's lime four-foot ring) are static paint, not
    stones, and are masked out."""
    import subprocess
    cap = cv2.VideoCapture(video)
    W0, H0 = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    cap.release()
    W, H = width, int(round(width * H0 / W0 / 2) * 2)
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", video, "-vf",
                          f"fps=1/{step},scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         stdout=subprocess.PIPE)
    masks = {"over_blue": [], "over_red": []}
    while True:
        buf = p.stdout.read(W * H * 3)
        if len(buf) < W * H * 3:
            break
        f = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
        for house in masks:
            hsv = cv2.cvtColor(crop(f, house), cv2.COLOR_BGR2HSV)
            masks[house].append(cv2.inRange(hsv, YELLOW_LO, YELLOW_HI) > 0)
    p.wait()
    cols = []
    for house, ms in masks.items():
        if not ms:
            return np.zeros((0, 3))
        static = np.mean(ms, axis=0) > 0.5
        k = (ms[0].shape[0] / 355) ** 2
        n = []
        for m in ms:
            m = cv2.morphologyEx((m & ~static).astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
            cnt, _, stats, _ = cv2.connectedComponentsWithStats(m)
            n.append(sum(1 for i in range(1, cnt) if 12 * k <= stats[i, cv2.CC_STAT_AREA] <= 220 * k))
        cols.append(n)
    t = np.arange(len(cols[0])) * step
    return np.column_stack([t, cols[0], cols[1]])
