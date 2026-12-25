"""Train and check the stone classifier of the shot diagrams (shots.py).

No hand labels: within an end, a disc found both after one throw and before the
next is a stone, and one that is gone by then is a person or a shadow.

  python -m dcc_segmenter.eval.shots GAME_SHEET_DIR ...            check
  python -m dcc_segmenter.eval.shots --train GAME_SHEET_DIR ...    train, then check
"""
from __future__ import annotations

import csv
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from .. import shots as S
from ..io.layout import TARGET_HOUSE
from ..model import Throw


def load(sheet: Path):
    """(rows, bare sheets, frames of each clip) of a processed game."""
    with open(sheet / "throws.csv") as f:
        rows = [r for r in csv.DictReader(f) if r["clip"]]
    clips = [(sheet / "clips" / r["clip"], r["direction"]) for r in rows]
    bare = {h: S.bare_sheet(clips, h) for h in S.HACK_AT_TOP}
    with ThreadPoolExecutor(4) as pool:
        return rows, bare, list(pool.map(lambda c: S.overhead(c[0], TARGET_HOUSE[c[1]], 0, 99), clips))


def _pairs(rows):
    """Throws followed by another throw of the same end."""
    return [i for i in range(len(rows) - 1) if rows[i]["end"] == rows[i + 1]["end"]]


def examples(rows, bare, frames):
    """(features, is a stone) from pairs of throws."""
    houses = {h: S.find_house(b) for h, b in bare.items()}
    x, y = [], []
    for i in _pairs(rows):
        h = TARGET_HOUSE[rows[i]["direction"]]
        house = houses[h]
        spots = [S.find_spots(f, bare[h], house) for f in (frames[i][-10:], frames[i + 1][:S.BEFORE_S])]
        for here, there in (spots, spots[::-1]):
            for s in here:
                same = [len(o.frames) for o in there if o.colour == s.colour and np.hypot(o.x - s.x, o.y - s.y) < house.stone * 0.6]
                if len(s.frames) >= 5 and same and max(same) >= 5:
                    x.append(s.features), y.append(1)
                elif not same:
                    x.append(s.features), y.append(0)
    return np.array(x), np.array(y)


def fit(x, y, l2=0.01) -> dict:
    """Logistic regression, both classes weighted alike."""
    mean, scale = x.mean(0), x.std(0) + 1e-6
    z, w = np.c_[(x - mean) / scale, np.ones(len(x))], np.zeros(x.shape[1] + 1)
    c = np.where(y == 1, 0.5 / y.mean(), 0.5 / (1 - y.mean()))
    for _ in range(50):
        p = 1 / (1 + np.exp(-np.clip(z @ w, -30, 30)))
        step = np.linalg.solve((z.T * (c * p * (1 - p))) @ z / len(y) + l2 * np.eye(len(w)),
                               z.T @ (c * (p - y)) / len(y) + l2 * np.r_[w[:-1], 0])
        w -= step
        if abs(step).max() < 1e-6:
            break
    return {"mean": mean, "scale": scale, "weights": w}


def save(model: dict):
    S.MODEL.write_text(json.dumps({k: [round(float(v), 5) for v in m] for k, m in model.items()}) + "\n")
    S._model.cache_clear()


def results(rows, bare, frames, alone=False):
    """(before, after) of every throw. alone: without the neighbouring clips,
    which would make neighbouring throws agree by construction."""
    houses = {h: (S.find_house(b), S.find_hog(b)) for h, b in bare.items()}
    throws = [Throw(0, r["direction"], stone=int(r["stone"]) if r["stone"] else None) for r in rows]
    follows = set() if alone else set(_pairs(rows))
    out = []
    for i, r in enumerate(rows):
        h = TARGET_HOUSE[r["direction"]]
        house, hog = houses[h]
        if alone:
            seen = [S._stones([s for s in S.find_spots(f, bare[h], house) if S.is_stone(s)], house, house.feet(0, hog)[1])
                    for f in (frames[i][:S.BEFORE_S], frames[i][-S.AFTER_S:])]
        else:
            seen = S.before_after(frames[i], bare[h], house, house.feet(0, hog)[1],
                                  frames[i - 1] if i - 1 in follows else None, frames[i + 1] if i in follows else None,
                                  S.most_before(throws, i) == 0)
        out.append(tuple(seen))
    return out


def agreement(rows, res) -> dict:
    """Does each throw's 'after' match the next throw's 'before'?"""
    n = same = stones = wrong = 0
    bad = []
    for i in _pairs(rows):
        a, b = list(res[i][1]), list(res[i + 1][0])
        stones += max(len(a), len(b))
        for s in list(a):
            m = next((o for o in b if o.colour == s.colour and np.hypot(o.x - s.x, o.y - s.y) < 0.6), None)
            if m:
                a.remove(s), b.remove(m)
        n, same, wrong = n + 1, same + (not a and not b), wrong + len(a) + len(b)
        bad += [(i, "after", s) for s in a] + [(i + 1, "before", s) for s in b]
    return {"pairs": n, "same": same, "stones": stones, "differences": wrong, "where": bad}


def main(args: list[str]):
    train, games = "--train" in args, [load(Path(a)) for a in args if not a.startswith("--")]
    if train:
        xs, ys = zip(*(examples(*g) for g in games))
        save(fit(np.concatenate(xs), np.concatenate(ys)))
    for a, g in zip([a for a in args if not a.startswith("--")], games):
        r = agreement(g[0], results(*g, alone=True))
        print(f"{a}: {r['same']} of {r['pairs']} pairs match, {r['differences']} differences in {r['stones']} stones")


if __name__ == "__main__":
    main(sys.argv[1:])
