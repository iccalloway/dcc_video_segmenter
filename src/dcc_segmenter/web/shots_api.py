"""API behind the Shots tab (proof of concept): stones before and after a throw (shots.py).

Results are kept in <sheet>/shots/shots.json, so each throw is analysed once.
A result is dropped when its throw, or a neighbouring one, is corrected.
"""
from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException

from .. import pipeline, shots

log = logging.getLogger(__name__)


def _throws(d: Path):
    return [t for t in pipeline.read_csv(d / "throws.csv") if t.clip and (d / "clips" / t.clip).exists()]


def _load(d: Path) -> dict:
    try:
        saved = json.loads((d / "shots" / "shots.json").read_text())
        return saved["shots"] if saved["version"] == shots.VERSION else {}
    except (OSError, ValueError, KeyError):
        return {}


def add_shot_routes(app: FastAPI, sheet_dir: Callable[[str, str], Path]) -> None:
    busy = threading.Lock()                       # one analysis at a time

    @app.get("/api/shots/{folder}/{sheet}")
    def done(folder: str, sheet: str):
        """{clip name: result} for the throws analysed so far."""
        d = sheet_dir(folder, sheet)
        throws, saved = _throws(d), _load(d)
        return {t.clip: saved[k] for i, t in enumerate(throws) if (k := shots.key(throws, i)) in saved}

    @app.post("/api/shots/{folder}/{sheet}/{clip}")
    def analyse(folder: str, sheet: str, clip: str):
        d = sheet_dir(folder, sheet)
        with busy:
            throws = _throws(d)
            i = next((i for i, t in enumerate(throws) if t.clip == clip), None)
            if i is None:
                raise HTTPException(404, "clip not found")
            try:
                result = shots.analyse(d, throws, i)
            except ValueError as e:
                raise HTTPException(422, str(e))
            except Exception as e:  # noqa: BLE001
                log.exception("analysing %s failed", clip)
                raise HTTPException(500, f"couldn't analyse this clip: {e}")
            keys = {shots.key(throws, j) for j in range(len(throws))}
            saved = {k: v for k, v in _load(d).items() if k in keys}
            saved[shots.key(throws, i)] = result
            f = d / "shots" / "shots.json"
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps({"version": shots.VERSION, "shots": saved}))
            tmp.replace(f)
        return result
