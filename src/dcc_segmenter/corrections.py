"""Manual corrections (the labels files) applied to a sheet's results.

Two lists of throws are kept per sheet: detected.csv, what the pipeline found,
and throws.csv, the result people see, which is the detection with the manual
corrections applied. Clips, downloads and uploads follow throws.csv; accuracy
is always measured on detected.csv.
"""
from __future__ import annotations

import hashlib
import threading
from pathlib import Path

from .eval import labels as L
from .eval.pipeline import match
from .infer.game import OFF_BY_ONE, WHICH_COLOUR, end_check
from .model import SUSPECT, Throw

# held while a labels file is read, changed and written back
LOCK = threading.Lock()

# s: a new detection can time the same throw differently; two throws are 30 s apart
SAME_THROW = 15.0

NOT_A_THROW = f"{SUSPECT}: not a throw (corrected by hand)"
INCOMPLETE = "end, stone or colour not filled in"


def version(path: str | Path | None) -> str:
    """Hash of a labels file; "" when there is none."""
    path = Path(path) if path else None
    return hashlib.sha1(path.read_bytes()).hexdigest()[:16] if path and path.exists() else ""


def merge(rows: list[L.Label], before: list[L.Label], now: list[L.Label]) -> list[L.Label]:
    """Bring a labels file up to date with a new detection.
    before, now: drafts of the old and the new detection. Rows a person
    checked, changed or added stay, and what they deleted stays away; the
    rest are replaced by the new detection. A fully checked file is final."""
    if not rows or all(x.checked for x in rows):
        return rows
    same = match(rows, before)                      # index in before -> index in rows
    origin = {i: before[j] for j, i in same.items()}

    def untouched(i, x):
        o = origin.get(i)
        return o is not None and not x.checked and (x.kind, x.end, x.stone, x.colour, x.toward, x.note) == (
            o.kind, o.end, o.stone, o.colour, o.toward, o.note) and abs(x.t - o.t) < 0.06

    mine = [x for i, x in enumerate(rows) if not untouched(i, x)]
    deleted = [x for j, x in enumerate(before) if j not in same]
    taken = set(match(now, mine + deleted, SAME_THROW).values())
    return sorted(mine + [x for i, x in enumerate(now) if i not in taken], key=lambda x: x.t)


def result(rows: list[L.Label], detected: list[Throw], n: int) -> list[Throw]:
    """The throws a labels file describes, with doubts only where nobody has
    checked. n: stones per end."""
    found = {i: detected[j] for i, j in match(detected, rows, SAME_THROW).items()}
    out = []
    for i, x in enumerate(rows):
        d = found.get(i)
        if x.kind != "throw":
            flag = NOT_A_THROW if x.checked or d is None or not d.suspect else d.flag
            out.append(Throw(t=x.t, toward=x.toward, flag=flag))
            continue
        flag = INCOMPLETE if None in (x.end, x.stone, x.colour) else ""
        if not flag and not x.checked and d and not d.suspect and (d.stone, d.colour) == (x.stone, x.colour):
            flag = d.flag
        out.append(Throw(t=x.t, toward=x.toward, end=x.end, stone=x.stone, colour=x.colour, flag=flag))
    for e in {t.end for t in out if t.end is not None}:
        idx = [i for i, t in enumerate(out) if t.end == e and not t.suspect]
        stones = [out[i].stone for i in idx if out[i].stone is not None]
        twice = sorted({s for s in stones if stones.count(s) > 1})
        why = [f"stone {', '.join(map(str, twice))} used twice"] if twice else []
        if not all(rows[i].checked for i in idx):
            old = " ".join(found[i].check for i in idx if i in found and not rows[i].checked)
            why.insert(0, end_check(sorted(stones), n, next((d for d in (OFF_BY_ONE, WHICH_COLOUR) if d in old), "")))
        for i in idx:
            out[i].check = "; ".join(w for w in why if w)
    return out


def bring_up_to_date(path: Path | None, before: list[Throw], now: list[Throw]) -> tuple[list[L.Label] | None, str]:
    """After a new detection: (the corrections to apply or None, their version)."""
    if path is None or not Path(path).exists():
        return None, ""
    with LOCK:
        rows = L.load(path)
        new = merge(rows, L.draft(before), L.draft(now))
        if new != rows:
            L.save(path, new)
        return new, version(path)

