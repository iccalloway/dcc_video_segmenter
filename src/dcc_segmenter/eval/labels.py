"""Hand-checked labels: labels/<game folder>__<sheet>.csv, one row per throw.

Columns
  end, stone    end number (1, 2, ...) and stone number in the end (1..16, 1..10)
  colour        red | yellow
  time_s        delivery time in seconds into game.mp4 (as in throws.csv)
  direction     to_scoreboard_end | to_window_end
  kind          throw     a throw of the game
                practice  anything else: a warm-up slide, a slide that isn't a
                          delivery, someone walking past
  checked       yes | no  yes once a person has confirmed the row
  note          free text

Rows are kept in time order. A labels file is about one sheet of one game;
its file name matches the folder the pipeline writes for that sheet.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

FIELDS = ["end", "stone", "colour", "time_s", "timestamp", "direction", "kind", "checked", "note"]
KINDS = ("throw", "practice")


@dataclass
class Label:
    t: float
    toward: str
    kind: str = "throw"
    end: int | None = None
    stone: int | None = None
    colour: str | None = None
    checked: bool = False
    note: str = ""

    @property
    def timestamp(self) -> str:
        return f"{int(self.t // 60)}:{self.t % 60:04.1f}"


def key(sheet_dir: str | Path) -> str:
    """'2026-12-03_1900_Thursday-Competitive-2026-12-03__sheet2' for games/<game>/sheet2."""
    p = Path(sheet_dir)
    return f"{p.parent.name}__{p.name}"


def file_for(labels_dir: str | Path, sheet_dir: str | Path) -> Path:
    """The labels file of a sheet's results folder (it may not exist)."""
    return Path(labels_dir) / f"{key(Path(sheet_dir).resolve())}.csv"


def sheet_dir(games_dir: str | Path, label_key: str) -> Path:
    game, sheet = label_key.split("__", 1)
    return Path(games_dir) / game / sheet


def load(path: str | Path) -> list[Label]:
    out = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            kind = r.get("kind") or "throw"
            if kind not in KINDS:
                raise ValueError(f"{path}: unknown kind {kind!r}")
            out.append(Label(t=float(r["time_s"]), toward=r["direction"], kind=kind,
                             end=int(r["end"]) if r.get("end") else None,
                             stone=int(r["stone"]) if r.get("stone") else None,
                             colour=r.get("colour") or None,
                             checked=(r.get("checked", "").strip().lower() == "yes"),
                             note=r.get("note", "")))
    return sorted(out, key=lambda x: x.t)


def draft(throws) -> list[Label]:
    """Unchecked labels from the pipeline's throws: a starting point to correct.
    Ends are renumbered from 1, skipping groups the pipeline marked suspect."""
    ends = sorted({x.end for x in throws if not x.suspect and x.end is not None})
    out = []
    for x in throws:
        if x.suspect:
            out.append(Label(t=x.t, toward=x.toward, kind="practice", note=x.flag))
        else:
            out.append(Label(t=x.t, toward=x.toward, end=ends.index(x.end) + 1 if x.end else None,
                             stone=x.stone, colour=x.colour,
                             note="; ".join(n for n in (x.flag, x.check) if n)))
    return out


def save(path: str | Path, labels: list[Label]):
    """Write in one step (temp file, then rename), so a crash can't leave half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        for x in sorted(labels, key=lambda x: x.t):
            w.writerow([x.end or "", x.stone or "", x.colour or "", f"{x.t:.1f}", x.timestamp, x.toward,
                        x.kind, "yes" if x.checked else "no", x.note])
    tmp.replace(path)
