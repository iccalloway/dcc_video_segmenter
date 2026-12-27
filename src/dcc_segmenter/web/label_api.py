"""API behind the Manual corrections page: read and save hand-checked throws (eval/labels.py).

A sheet with no labels file yet is served a draft made from what was detected;
the file is only created on the first save. Each save calls `changed`, which
applies the corrections to the sheet's throws.csv and clips. Each reply carries a `version`,
which a save must send back: if the file changed in between (another tab, or
an editor), the save is refused instead of overwriting it.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable, Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .. import pipeline
from ..corrections import LOCK, version as _version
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


def add_label_routes(app: FastAPI, labels_dir: Path, games_dir: Path,
                     sheet_dir: Callable[[str, str], Path], changed: Callable[[Path], None]) -> None:
    def path_for(d: Path) -> Path:
        return L.file_for(labels_dir, d)

    def load(d: Path) -> dict:
        f = path_for(d)
        try:
            version = _version(f)
            rows = L.load(f) if version else L.draft(pipeline.detected(d))
        except (ValueError, KeyError) as e:
            raise HTTPException(500, f"can't read {f.name if f.exists() else 'the detected throws'}: {e}")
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
        d = sheet_dir(folder, sheet)
        f = path_for(d)
        with LOCK:
            if _version(f) != body.version:
                raise HTTPException(409, "These labels were changed somewhere else. Reload to get the latest.")
            try:
                L.save(f, [r.label() for r in body.rows])
            except OSError as e:
                raise HTTPException(500, f"can't save to {labels_dir}: {e.strerror}")
            saved = _version(f)
        changed(d)
        return {"version": saved}
