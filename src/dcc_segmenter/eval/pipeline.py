"""The pipeline's throws against hand-checked labels.

Detected throws are matched to labelled ones one-to-one: same direction,
delivery times within WINDOW seconds, nearest pairs first. Then:

  detected   labelled game throws matched to a detected game throw
  missed     labelled game throws with no match (or matched only to a
             throw the pipeline marked suspect)
  extra      detected game throws with no labelled throw, or matched to
             a labelled practice slide
  stone_ok   matched throws with the right stone number
  colour_ok  matched throws with the right colour
  ends_ok    labelled ends whose throws were all found, in one detected end
             holding nothing else
"""
from __future__ import annotations

import json
import shutil
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..model import Throw
from . import labels as L

WINDOW = 6.0
SCORES = ("detected", "missed", "extra", "stone_ok", "colour_ok", "ends_ok")
HIGHER_IS_BETTER = {"detected": True, "missed": False, "extra": False,
                    "stone_ok": True, "colour_ok": True, "ends_ok": True}


@dataclass
class Report:
    game: str
    throws: int = 0                  # labelled game throws
    ends: int = 0                    # labelled ends
    detected: int = 0
    missed: int = 0
    extra: int = 0
    stone_ok: int = 0
    colour_ok: int = 0
    ends_ok: int = 0
    unchecked: int = 0               # label rows not yet confirmed by a person
    problems: list[str] = field(default_factory=list)

    def scores(self) -> dict:
        return {k: getattr(self, k) for k in SCORES}

    def lines(self, verbose=False) -> list[str]:
        out = [f"{self.game}: {self.detected}/{self.throws} throws found, {self.missed} missed, "
               f"{self.extra} extra; stone number right {self.stone_ok}/{self.detected}, "
               f"colour right {self.colour_ok}/{self.detected}; ends right {self.ends_ok}/{self.ends}"
               + (f"  [{self.unchecked} label rows unchecked]" if self.unchecked else "")]
        if verbose:
            out += ["    " + p for p in self.problems]
        return out


def match(pred: list[Throw], labels: list[L.Label], window=WINDOW) -> dict[int, int]:
    """{label index: pred index}, one-to-one."""
    pairs = sorted((abs(p.t - x.t), i, j) for i, x in enumerate(labels) for j, p in enumerate(pred)
                   if p.toward == x.toward and abs(p.t - x.t) <= window)
    out, used = {}, set()
    for _, i, j in pairs:
        if i not in out and j not in used:
            out[i] = j
            used.add(j)
    return out


def compare(game: str, pred: list[Throw], labels: list[L.Label]) -> Report:
    r = Report(game, unchecked=sum(1 for x in labels if not x.checked))
    m = match(pred, labels)
    matched_pred = set(m.values())
    game_labels = [i for i, x in enumerate(labels) if x.kind == "throw"]
    r.throws = len(game_labels)
    found = {}
    for i in game_labels:
        x = labels[i]
        j = m.get(i)
        if j is None or pred[j].suspect:
            r.missed += 1
            r.problems.append(f"{x.timestamp} missed E{x.end}S{x.stone} {x.colour}"
                              + (" (detected but marked suspect)" if j is not None else ""))
            continue
        p = pred[j]
        found[i] = j
        r.detected += 1
        if p.stone == x.stone:
            r.stone_ok += 1
        if p.colour == x.colour:
            r.colour_ok += 1
        if p.stone != x.stone or p.colour != x.colour:
            r.problems.append(f"{x.timestamp} E{x.end}S{x.stone} {x.colour} labelled, "
                              f"detected as E{p.end}S{p.stone} {p.colour}")
    for j, p in enumerate(pred):
        if p.suspect:
            continue
        i = next((i for i, jj in m.items() if jj == j), None)
        if i is None or labels[i].kind != "throw":
            r.extra += 1
            r.problems.append(f"{p.timestamp} extra: detected E{p.end}S{p.stone} {p.colour}"
                              + (" (a practice slide)" if i is not None else ""))
    # ends: all throws found, in one detected end, which holds nothing else
    ends = sorted({labels[i].end for i in game_labels if labels[i].end is not None})
    r.ends = len(ends)
    for e in ends:
        idx = [i for i in game_labels if labels[i].end == e]
        pe = {pred[found[i]].end for i in idx if i in found}
        if len(pe) == 1 and all(i in found for i in idx):
            members = [j for j, p in enumerate(pred) if p.end in pe and not p.suspect]
            if set(members) == {found[i] for i in idx}:
                r.ends_ok += 1
                continue
        r.problems.append(f"end {e} ({labels[idx[0]].timestamp}): detected as end(s) "
                          f"{sorted(x for x in pe if x is not None)}, not exactly")
    r.problems.sort()
    return r


def stones_per_end(labels: list[L.Label]) -> int:
    top = max((x.stone or 0 for x in labels if x.kind == "throw"), default=16)
    return 10 if top <= 10 else 16


def run_pipeline(sheet: Path, n: int) -> list[Throw]:
    """Run the current pipeline on a sheet (no clips or review sheet) without touching its
    folder: results go to a temporary folder that borrows the feature cache."""
    from .. import pipeline
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for name in ("features", "calibration.json"):
            if (sheet / name).exists():
                (tmp / name).symlink_to((sheet / name).resolve())
        for name in ("motion.npy", "occupancy.npy"):
            if (sheet / name).exists() and not (sheet / "features").exists():
                shutil.copy(sheet / name, tmp / name)
        pipeline.analyse(sheet / "game.mp4", tmp, n, clips=False, review=False)
        return pipeline.read_csv(tmp / "throws.csv")


def evaluate(labels_dir: Path, games_dir: Path, rerun: bool = True, only: str | None = None) -> list[Report]:
    from .. import pipeline
    out = []
    for f in sorted(Path(labels_dir).glob("*__*.csv")):
        k = f.stem
        if only and only not in k:
            continue
        sheet = L.sheet_dir(games_dir, k)
        labels = L.load(f)
        if rerun:
            if not (sheet / "game.mp4").exists():
                out.append(Report(k, problems=[f"no video at {sheet / 'game.mp4'}"]))
                continue
            pred = run_pipeline(sheet, stones_per_end(labels))
        else:
            if not (sheet / "throws.csv").exists():
                out.append(Report(k, problems=[f"no throws.csv in {sheet}"]))
                continue
            pred = pipeline.read_csv(sheet / "throws.csv")
        out.append(compare(k, pred, labels))
    return out


def save_baseline(reports: list[Report], path: Path):
    path.write_text(json.dumps({r.game: r.scores() for r in reports}, indent=2, sort_keys=True) + "\n")


def against_baseline(reports: list[Report], path: Path) -> list[str]:
    """Lines saying where results got worse than the saved baseline (empty: none)."""
    if not path.exists():
        return []
    base = json.loads(path.read_text())
    worse = []
    for r in reports:
        b = base.get(r.game)
        if not b:
            continue
        for k, v in r.scores().items():
            if k in b and (v < b[k] if HIGHER_IS_BETTER[k] else v > b[k]):
                worse.append(f"{r.game}: {k} {b[k]} -> {v}")
    return worse


def as_json(reports: list[Report]) -> str:
    return json.dumps([asdict(r) for r in reports], indent=2)
