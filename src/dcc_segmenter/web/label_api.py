"""API behind the Manual corrections tab: read and save hand-checked throws (eval/labels.py).

A sheet with no labels file yet is served a draft made from its throws.csv;
the file is only created on the first save. Each reply carries a `version`,
which a save must send back: if the file changed in between (another tab, or
an editor), the save is refused instead of overwriting it.
"""
from __future__ import annotations

import hashlib
import logging
import threading
from pathlib import Path
from typing import Callable, Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .. import pipeline
from ..eval import labels as L

log = logging.getLogger(__name__)


class Row(BaseModel):
    time_s: float = Field(ge=0, allow_inf_nan=False)
    direction: Literal["to_scoreboard_end", "to_window_end"]
    kind: Literal["throw", "practice"] = "throw"
    end: int | None = Field(default=None, ge=1, le=30)
    stone: int | None = Field(default=None, ge=1, le=16)
    colour: Literal["red", "yellow"] | None = None
    checked: bool = False
    note: str = Field(default="", max_length=1000)

    def label(self) -> L.Label:
        game = self.kind == "throw"       # practice rows have no end, stone or colour
        return L.Label(t=self.time_s, toward=self.direction, kind=self.kind,
                       end=self.end if game else None, stone=self.stone if game else None,
                       colour=self.colour if game else None, checked=self.checked, note=self.note)


class Save(BaseModel):
    version: str
    rows: list[Row] = Field(max_length=2000)


def _row(x: L.Label) -> dict:
    return {"time_s": round(x.t, 1), "direction": x.toward, "kind": x.kind, "end": x.end,
            "stone": x.stone, "colour": x.colour, "checked": x.checked, "note": x.note}


def _version(path: Path) -> str:
    """Hash of the labels file; "" when there is none yet."""
    return hashlib.sha1(path.read_bytes()).hexdigest()[:16] if path.exists() else ""


def add_label_routes(app: FastAPI, labels_dir: Path, games_dir: Path,
                     sheet_dir: Callable[[str, str], Path]) -> None:
    lock = threading.Lock()

    def path_for(d: Path) -> Path:
        return Path(labels_dir) / f"{L.key(d)}.csv"

    def load(d: Path) -> dict:
        f = path_for(d)
        try:
            version = _version(f)
            rows = L.load(f) if version else L.draft(pipeline.read_csv(d / "throws.csv"))
        except (ValueError, KeyError) as e:
            raise HTTPException(500, f"can't read {f.name if f.exists() else 'throws.csv'}: {e}")
        return {"version": version, "saved": bool(version), "rows": [_row(x) for x in rows]}

    @app.get("/api/labels")
    def progress():
        """{game id: {rows, checked}} for every sheet that has a labels file."""
        out = {}
        for f in sorted(Path(labels_dir).glob("*__*.csv")):
            d = L.sheet_dir(games_dir, f.stem)
            try:
                rows = L.load(f)
            except (OSError, ValueError, KeyError):
                log.warning("unreadable labels file %s", f)
                continue
            out[f"{d.parent.name}/{d.name}"] = {"rows": len(rows), "checked": sum(x.checked for x in rows)}
        return out

    @app.get("/api/labels/{folder}/{sheet}")
    def read(folder: str, sheet: str):
        return load(sheet_dir(folder, sheet))

    @app.put("/api/labels/{folder}/{sheet}")
    def write(folder: str, sheet: str, body: Save):
        f = path_for(sheet_dir(folder, sheet))
        with lock:
            if _version(f) != body.version:
                raise HTTPException(409, "These labels were changed somewhere else. Reload to get the latest.")
            try:
                L.save(f, [r.label() for r in body.rows])
            except OSError as e:
                raise HTTPException(500, f"can't save to {labels_dir}: {e.strerror}")
            return {"version": _version(f)}
