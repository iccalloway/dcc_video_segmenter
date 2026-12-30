"""Scores read from the scoreboard against labels/scores.csv."""
from __future__ import annotations

import csv
from pathlib import Path

from ..features.scoreboard import Scoreboard
from ..infer.scores import cards, end_scores
from ..io.video import GameVideo
from ..pipeline import read_csv
from . import labels as L


def evaluate(labels_dir: Path, games_dir: Path, only: str = "") -> list[str]:
    """One line per sheet: scores like Y2 (yellow two) or - (blank), in order of ends."""
    out, right, of = [], 0, 0
    with open(Path(labels_dir) / "scores.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        sheet = L.sheet_dir(games_dir, r["sheet"])
        if (only and only not in r["sheet"]) or not (sheet / "game.mp4").exists():
            continue
        real = [t for t in read_csv(sheet / "throws.csv") if not t.suspect]
        with GameVideo(sheet / "game.mp4") as video:
            track = Scoreboard().compute(video, None, {"last_throw": real[-1].t})
        got = [f"{s.colour[0].upper()}{s.points}" if s.colour else "-"
               for s in end_scores(cards(track), len({t.end for t in real}))]
        want = r["scores"].split()
        ok = sum(a == b for a, b in zip(got, want))
        right, of = right + ok, of + len(want)
        out.append(f"{r['sheet']}: {ok}/{len(want)} ends right"
                   + ("" if got == want else f"; read {' '.join(got) or 'nothing'}, labelled {' '.join(want)}"))
    return out + [f"all: {right}/{of} ends right"]
