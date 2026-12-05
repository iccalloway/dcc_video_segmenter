"""Segment a Detroit Curling Club multi-view stream into (end, stone) throws.

Usage:
    python segment.py VIDEO_OR_MOTION.npy OUT_DIR [--video VIDEO]

Pipeline
  1. Motion energy per panel band at 5 fps (extract_motion.py).
  2. Direction of play: the two end-view cameras face each other, so for a
     throw toward the blue house the blue-facing camera's near zone fires
     first (delivery passes under it) and the red-facing camera's near zone
     fires ~5-10 s later (stone + sweepers arrive). A sliding-window
     cross-correlation of those two signals gives the direction.
  3. Throws: a near-zone burst followed 3-16 s later by a far-zone burst,
     with a 25 s refractory period (sweepers re-trigger the near zone).
  4. Ends: consecutive throws with opposite direction start a new end.
     Stone numbers count 1..N within an end (16 fours, 10 doubles); >N is flagged.
"""
import argparse, csv, os, subprocess, sys
import numpy as np

FPS = 5
COL_NEAR_BLUE = 3    # end_blue panel, bottom band (camera at red end)
COL_NEAR_RED = 12    # end_red panel, bottom band (camera at blue end)

LAG_MIN, LAG_MAX = 3.0, 16.0   # s between near and far onsets for a throw
REFRACTORY = 30.0              # s after a throw during which onsets are ignored
MIN_RUN = 3                    # a trailing end with fewer throws is flagged
MIN_SEG = 180.0                # s; shorter direction flips are treated as noise
MIN_ARRIVAL = 0.2              # min target-house motion after a throw (see detect)
STRONG_ARRIVAL = 0.4           # enough on its own when the far camera saw nothing
BURST_TH, BURST_MIN, BURST_GAP = 0.03, 1.0, 1.5


def smooth(x, n=FPS):
    return np.convolve(x, np.ones(n) / n, "same")


def bursts(x):
    """Return [(start_s, end_s)] of contiguous runs above threshold."""
    on = x > BURST_TH
    edges = np.flatnonzero(np.diff(np.r_[0, on.astype(int), 0]))
    runs = [[s / FPS, e / FPS] for s, e in zip(edges[::2], edges[1::2])]
    merged = []
    for r in runs:
        if merged and r[0] - merged[-1][1] < BURST_GAP:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    return [r for r in merged if r[1] - r[0] >= BURST_MIN]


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
    W, Lf = len(bb), L * FPS
    cc = [np.dot(bb[max(0, -l):W - max(0, l)], rr[max(0, l):W - max(0, -l)])
          for l in range(-Lf, Lf + 1)]
    return (int(np.argmax(cc)) - Lf) / FPS


WEAK = 0.6   # arrival below this marks a throw as doubtful enough to move


def repair_ends(throws, n):
    """Use the fixed number of stones per end to repair boundary errors.
    throws: list sorted by time with 'end', 'dir', 'arrival', 'agree'."""
    flip = {"to_blue": "to_red", "to_red": "to_blue"}

    def ends():
        return [[t for t in throws if t["end"] == e] for e in sorted({t["end"] for t in throws})]

    # 1. drop clearly weak extras (walks): weak arrival AND local direction disagrees
    for grp in ends():
        extra = len(grp) - n
        for t in sorted(grp, key=lambda t: t["arrival"]):
            if extra <= 0:
                break
            if t["arrival"] < 0.3 and not t["agree"]:
                throws.remove(t)
                extra -= 1
    # 2. shift throws across a boundary when one side is short and the other long
    changed = True
    while changed:
        changed = False
        g = ends()
        for a, b in zip(g, g[1:]):
            if len(a) < n and len(b) > n and b[0]["arrival"] < WEAK:  # b's first throw belongs to a
                b[0]["end"], b[0]["dir"] = a[0]["end"], a[0]["dir"]
                b[0]["flag"] = "moved to previous end (boundary repair)"
                changed = True
                break
            if len(a) > n and len(b) < n and a[-1]["arrival"] < WEAK:  # a's last throw belongs to b
                a[-1]["end"], a[-1]["dir"] = b[0]["end"], b[0]["dir"]
                a[-1]["flag"] = "moved to next end (boundary repair)"
                changed = True
                break
    # 3. still too many: drop least convincing (direction disagrees, then weakest arrival)
    for grp in ends():
        for t in sorted(grp, key=lambda t: (t["agree"], t["arrival"]))[:max(0, len(grp) - n)]:
            throws.remove(t)
    return throws


def occ_segments(occ, step=5):
    """Ends from the house overhead stone counts (teams.occupancy).
    When an end is over, its house is cleared: the yellow count drops from
    several stones to none. Each interval between two clears is one end,
    played toward the house cleared at its close. Returns [label, t0, t1]
    (+1 toward the scoreboard/blue house, -1 toward the window/red house)."""
    if occ is None or len(occ) < 30:
        return []
    t = occ[:, 0]
    clears = []
    for col, lab in ((1, 1), (2, -1)):
        x = occ[:, col]
        m = np.array([np.median(x[max(0, i - 2):i + 3]) for i in range(len(x))])
        base = np.percentile(m, 10)
        last = -1e9
        for i in range(12, len(m) - 6):
            if (m[i - 1] > base + 1.5 and np.all(m[i:i + 6] <= base + 1)
                    and np.median(m[i - 12:i]) >= base + 2 and t[i] - last > 240):
                clears.append((t[i], lab, col, base))
                last = t[i]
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


def detect(motion, stones_per_end=16, occ=None):
    b, r = smooth(motion[:, COL_NEAR_BLUE]), smooth(motion[:, COL_NEAR_RED])
    bb, rb = bursts(b), bursts(r)
    segs = direction_segments(*direction_track(b, r))
    osegs = occ_segments(occ)

    def dir_at(s):
        # stone counts settle it when available (house cleared at end of end)
        for l, t0, t1 in osegs:
            if t0 <= s < t1:
                return "to_blue" if l > 0 else "to_red"
        # the segment containing s, else the nearest one within 45 s
        # (window centres don't reach the very start/end of play)
        live = [(l, t0, t1) for l, t0, t1 in segs if l != 0]
        if not live:
            return None
        dist = [0 if t0 <= s <= t1 else min(abs(s - t0), abs(s - t1)) for _, t0, t1 in live]
        j = int(np.argmin(dist))
        if dist[j] > 45:
            return None
        return "to_blue" if live[j][0] > 0 else "to_red"

    # target-house overhead motion: a real throw's stone and sweepers reach
    # the far house 8-30 s after delivery; a player walking back up the
    # sheet doesn't. (cols 4-6 over_blue, 7-9 over_red)
    over = {"to_blue": motion[:, 4:7].sum(1), "to_red": motion[:, 7:10].sum(1)}

    def arrival(s, d):
        i, j = int((s + 8) * FPS), int((s + 30) * FPS)
        return over[d][i:j].sum() / FPS

    throws, last = [], -1e9
    cands = [(s, "to_blue") for s, _ in bb] + [(s, "to_red") for s, _ in rb]
    for s, d in sorted(cands):
        if s - last < REFRACTORY or dir_at(s) != d:
            continue
        far = rb if d == "to_blue" else bb
        # far camera active 3-16 s later: a burst starting then, or one
        # already running (doubles: the skip stands in the far house)
        lagv = [max(fs - s, LAG_MIN) for fs, fe in far if fs <= s + LAG_MAX and fe >= s + LAG_MIN]
        arr = arrival(s, d)
        if arr < MIN_ARRIVAL or (not lagv and arr < STRONG_ARRIVAL):
            continue
        lagv = lagv or [float("nan")]
        throws.append({"t": s, "dir": d, "lag": lagv[0], "flag": "",
                       "arrival": arrival(s, d),
                       "agree": (local_lag(b, r, s) > 0) == (d == "to_blue")})
        last = s

    # Output labels that hold on every sheet (house colours differ):
    # the left panel looks at the house with the scoreboard behind it.
    for th in throws:
        th["dir"] = {"to_blue": "to_scoreboard_end", "to_red": "to_window_end"}[th["dir"]]

    def in_occ(s):   # inside an end bounded by house clears (vs before/after)
        return any(t0 <= s < t1 for _, t0, t1 in osegs)

    def number():
        end, n, prev, prev_in = 0, 0, None, None
        for th in throws:
            inside = in_occ(th["t"])
            if th["dir"] != prev or (osegs and inside != prev_in):
                end, n, prev = end + 1, 0, th["dir"]
            prev_in = inside
            n += 1
            th["end"], th["stone"] = end, n
        return end

    number()
    repair_ends(throws, stones_per_end)
    end = number()
    # short groups at the very start/end are practice throws, a partial
    # end, or the next draw warming up
    for e in range(1, end + 1):   # anywhere: fewer than half an end is never a real end
        grp = [th for th in throws if th["end"] == e]
        if len(grp) < stones_per_end // 2:
            for th in grp:
                th["flag"] = "suspect: short group at start/end (practice, partial end, next draw)"
    return throws


def review_sheet(video, throws, out_png):
    """One row per throw: delivery frame + target house just before next throw."""
    import cv2
    from layout import crop
    cap = cv2.VideoCapture(video)

    def grab(sec):
        cap.set(cv2.CAP_PROP_POS_MSEC, sec * 1000)
        ok, f = cap.read()
        return f if ok else None

    rows = []
    for i, th in enumerate(throws):
        nxt = throws[i + 1]["t"] if i + 1 < len(throws) else th["t"] + 40
        settle = min(nxt - 3, th["t"] + 45)
        f0, f1 = grab(th["t"] + 1), grab(settle)
        while f1 is None and settle > th["t"] + 5:  # past end of video
            settle -= 5
            f1 = grab(settle)
        if f0 is None or f1 is None:
            continue
        near = "end_blue" if th["dir"] == "to_scoreboard_end" else "end_red"
        house = "over_blue" if th["dir"] == "to_scoreboard_end" else "over_red"
        a = cv2.resize(crop(f0, near), (320, 414))
        h = crop(f1, house)
        h = cv2.resize(h, (int(h.shape[1] * 414 / h.shape[0]), 414))
        row = np.hstack([a, h])
        label = f"E{th['end']} S{th['stone']} {th.get('team') or ''}  {int(th['t'] // 60)}:{th['t'] % 60:04.1f}"
        cv2.rectangle(row, (0, 0), (row.shape[1], 30), (0, 0, 0), -1)
        cv2.putText(row, label, (6, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
        rows.append(row)
    if not rows:
        return
    w = max(r.shape[1] for r in rows)
    rows = [np.pad(r, ((0, 0), (0, w - r.shape[1]), (0, 0))) for r in rows]
    cols = 8
    while len(rows) % cols:
        rows.append(np.zeros_like(rows[0]))
    grid = np.vstack([np.hstack(rows[i:i + cols]) for i in range(0, len(rows), cols)])
    cv2.imwrite(out_png, grid)


CLIP_PRE, CLIP_MAX, CLIP_MIN = 5.0, 40.0, 20.0   # s before delivery / max / min length


def export_clips(video, throws, clip_dir, n):
    """One clip per throw: E<end>_S<stone>_<team>.mp4 (stream copy, so the
    start snaps to the previous keyframe: a second or two early at most)."""
    os.makedirs(clip_dir, exist_ok=True)
    real = [t for t in throws if not t["flag"].startswith("suspect")]
    for i, th in enumerate(real):
        nxt = real[i + 1]["t"] if i + 1 < len(real) else th["t"] + CLIP_MAX
        start = max(0.0, th["t"] - CLIP_PRE)
        stop = th["t"] + max(CLIP_MIN, min(CLIP_MAX, nxt - CLIP_PRE - th["t"]))
        name = f"E{th['end']:02d}_S{th['stone']:02d}_{th.get('team') or 'unknown'}.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{start:.2f}",
                        "-i", video, "-t", f"{stop - start:.2f}", "-c", "copy", "-an",
                        os.path.join(clip_dir, name)], check=True)
        th["clip"] = name
    return throws


def label_checks(throws, n):
    """Mark ends whose labels need a human look."""
    for e in sorted({t["end"] for t in throws}):
        grp = [t for t in throws if t["end"] == e]
        if grp[0]["flag"].startswith("suspect"):
            continue
        why = []
        have = {t["stone"] for t in grp}
        missing = [k for k in range(1, max(have) + 1) if k not in have]
        if missing:
            why.append("stone " + ", ".join(map(str, missing)) + " not detected (no clip)")
        if max(have) < n:
            why.append(f"last {n - max(have)} stone(s) of the end not found")
        if abs(grp[0].get("team_vote", 99)) < 5:
            why.append("team colour uncertain")
        for t in grp:
            t["check"] = "; ".join(why)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help="video file/URL, or a precomputed motion .npy")
    ap.add_argument("out_dir")
    ap.add_argument("--video", help="video for review sheet, teams and clips (if source is .npy)")
    ap.add_argument("--stones-per-end", type=int, default=16, help="16 for fours, 10 for doubles")
    ap.add_argument("--no-clips", action="store_true", help="skip cutting per-throw clips")
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    if a.source.endswith(".npy"):
        motion_path, video = a.source, a.video
    else:
        motion_path, video = os.path.join(a.out_dir, "motion.npy"), a.source
        subprocess.run([sys.executable, "extract_motion.py", video, motion_path], check=True)
    occ = None
    if video:
        from teams import occupancy
        occ_path = os.path.join(a.out_dir, "occupancy.npy")
        if not os.path.exists(occ_path):
            np.save(occ_path, occupancy(video))
        occ = np.load(occ_path)
    throws = detect(np.load(motion_path), a.stones_per_end, occ)
    if video:
        from teams import assign_teams
        assign_teams(video, throws, a.stones_per_end)
        label_checks(throws, a.stones_per_end)
        if not a.no_clips:
            export_clips(video, throws, os.path.join(a.out_dir, "clips"), a.stones_per_end)

    with open(os.path.join(a.out_dir, "throws.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["end", "stone", "team", "time_s", "timestamp", "direction", "clip", "check", "flag"])
        for th in throws:
            ts = f"{int(th['t'] // 60)}:{th['t'] % 60:04.1f}"
            w.writerow([th["end"], th["stone"], th.get("team") or "", f"{th['t']:.1f}", ts, th["dir"],
                        th.get("clip", ""), th.get("check", ""), th["flag"]])
    for e in sorted({th["end"] for th in throws}):
        ts = [th for th in throws if th["end"] == e]
        first = ts[0].get("team") if ts[0]["stone"] % 2 else {"red": "yellow", "yellow": "red"}.get(ts[0].get("team"))
        print(f"end {e}: {len(ts)} stones, {ts[0]['dir']}, first stone={first}, "
              f"{ts[0]['t'] / 60:.1f}-{ts[-1]['t'] / 60:.1f} min")
    if video:
        review_sheet(video, throws, os.path.join(a.out_dir, "review.jpg"))


if __name__ == "__main__":
    main()
