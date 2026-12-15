"""Developer check: per-end throw counts on recorded test games.

Needs the cached features of those games locally (not in git): the
features/ folder the pipeline writes, or older motion.npy / occupancy.npy. Expected 16 (fours) or 10 (doubles) throws per completed end.

    python scripts/evaluate.py
"""
import sys
from pathlib import Path
import numpy as np
from dcc_segmenter import segment as S
from dcc_segmenter.features import load_cached
from dcc_segmenter.features.motion import Motion
from dcc_segmenter.features.occupancy import Occupancy


def load(path, feat):
    """A cached feature as an array: the given .npy, else the sheet's features/ cache."""
    if path.exists():
        return np.load(path)
    tr = load_cached(path.parent, feat)
    return tr.as_array() if tr is not None else None

ROOT = Path(__file__).resolve().parents[1]
# (name, motion file, occupancy file, stones per end, number of completed
#  ends to score -- later ends are post-game or an unfinished end)
G2 = ROOT / "games/2026-12-03_1900_Thursday-Competitive-2026-12-03/sheet2"
G1 = ROOT / "data/replay_2026-12-03_1900_sheet1/sheet1"
GD = ROOT / "games/2026-12-02_0700_Wednesday-Doubles-2026-12-02/sheet4"
GAMES = [
    ("buffer 12-04 sheet1", ROOT / "data/buffer_motion.npy", ROOT / "data/buffer_occupancy.npy", 16, 2),
    ("12-03 19:00 sheet1", G1 / "motion.npy", G1 / "occupancy.npy", 16, 7),
    ("12-03 19:00 sheet2", G2 / "motion.npy", G2 / "occupancy.npy", 16, 6),
    ("12-02 07:00 doubles", GD / "motion.npy", GD / "occupancy.npy", 10, 6),
]

total_err = 0
for name, path, occ, n, n_ends in GAMES:
    mot, occ = load(path, Motion()), load(occ, Occupancy())
    if mot is None:
        print(f"{name:<22} no cached motion; run the pipeline on it first")
        continue
    th = [t for t in S.detect(mot, n, occ) if not t["flag"].startswith("suspect")]
    ends = sorted({t["end"] for t in th})
    for t in th:
        t["end"] = ends.index(t["end"]) + 1
    counts = [sum(1 for t in th if t["end"] == e) for e in range(1, max([t["end"] for t in th] + [0]) + 1)]
    scored = counts[:n_ends]
    err = sum(abs(c - n) for c in scored) + n * max(0, n_ends - len(scored))
    total_err += err
    print(f"{name:<22} ends={counts}  error={err}")
print("total error (sum |count-n| over completed ends):", total_err)
