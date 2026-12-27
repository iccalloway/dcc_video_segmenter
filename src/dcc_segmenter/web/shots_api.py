"""API behind the game page's Stones (proof of concept): stones before and after a throw (shots.py).

Results are kept in <sheet>/shots/shots.json, so each throw is analysed once.
A result is dropped when its throw, or a neighbouring one, is corrected.
A game goes by its league's free guard zone rule (leagues.py), unless it has its own in rule.json.
"""
from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .. import pipeline, shots
from . import leagues

log = logging.getLogger(__name__)


def _throws(d: Path):
    return [t for t in pipeline.read_csv(d / "throws.csv") if t.clip and (d / "clips" / t.clip).exists()]


def _load(d: Path) -> dict:
    try:
        saved = json.loads((d / "shots" / "shots.json").read_text())
        return saved["shots"] if saved["version"] == shots.VERSION else {}
    except (OSError, ValueError, KeyError):
        return {}


class Rule(BaseModel):
    rule: leagues.Rule


LeagueRule = Callable[[Path], str | None]


def game_rule(d: Path, league_rule: LeagueRule, throws=None) -> str:
    try:
        rule = json.loads((d / "shots" / "rule.json").read_text())["rule"]
        if rule in shots.RULES:
            return rule
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if rule := league_rule(d):
        return rule
    return "doubles" if shots.placed(_throws(d) if throws is None else throws) else "four"


def keep_rule(d: Path, rule: str) -> None:
    _write(d / "shots" / "rule.json", {"rule": rule})


def _write(f: Path, data) -> None:
    f.parent.mkdir(exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(f)


def add_shot_routes(app: FastAPI, sheet_dir: Callable[[str, str], Path], league_rule: LeagueRule) -> None:
    busy = threading.Lock()                       # one analysis at a time

    @app.get("/api/shots/{folder}/{sheet}")
    def done(folder: str, sheet: str):
        """The game's rule, and {clip name: result} for the throws analysed so far."""
        d = sheet_dir(folder, sheet)
        throws, saved = _throws(d), _load(d)
        rule = game_rule(d, league_rule, throws)
        return {"rule": rule, "shots": {
            t.clip: {**saved[k], **shots.protected(saved[k], t.stone, rule)}
            for i, t in enumerate(throws) if (k := shots.key(throws, i)) in saved}}

    @app.put("/api/shots/{folder}/{sheet}/rule")
    def set_rule(folder: str, sheet: str, body: Rule):
        keep_rule(sheet_dir(folder, sheet), body.rule)
        return done(folder, sheet)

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
            _write(d / "shots" / "shots.json", {"version": shots.VERSION, "shots": saved})
        return {**result, **shots.protected(result, throws[i].stone, game_rule(d, league_rule, throws))}
