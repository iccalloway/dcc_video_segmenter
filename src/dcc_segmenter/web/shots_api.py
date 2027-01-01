"""API behind the game page's Stones (proof of concept): stones before and after a throw (shots.py).

Results are kept in <sheet>/shots/shots.json, so each throw is analysed once.
A result is dropped when its throw, or a neighbouring one, is corrected.
A game goes by its league's free guard zone rule (leagues.py), unless it has its own in rule.json.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import threading
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .. import clips, pipeline, shots
from ..infer.scores import end_scores, from_stones
from . import leagues
from .activity import Analyses

log = logging.getLogger(__name__)
WANTED = "wanted.json"


def _throws(d: Path):
    return [t for t in pipeline.read_csv(d / "throws.csv") if clips.available(d, t.clip)]


def _load(d: Path) -> dict:
    try:
        saved = json.loads((d / "shots" / "shots.json").read_text())
        return saved["shots"] if saved["version"] == shots.VERSION else {}
    except (OSError, ValueError, KeyError):
        return {}


class Rule(BaseModel):
    rule: leagues.Rule


class Flag(BaseModel):
    wrong: bool


class Note(BaseModel):
    key: str = Field(max_length=100)
    note: str = Field(max_length=500)


class Wanted(BaseModel):
    clips: list[str] = Field(min_length=1, max_length=400)
    label: str = Field(default="", max_length=40)          # which throws they are, for the activity list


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


def _flags(d: Path) -> dict:
    """Drawings someone said look wrong: {shots.key: the result as it was, when, and what's wrong with it}."""
    try:
        return json.loads((d / "shots" / "flags.json").read_text())
    except (OSError, ValueError):
        return {}


def flagged(d: Path) -> set[str]:
    """The keys of the results that look wrong, as long as they haven't changed since."""
    flags = _flags(d)
    saved = _load(d) if flags else {}
    return {k for k, f in flags.items() if k in saved and f.get("shot") == saved[k]}


def marked(d: Path) -> int:
    """How many drawings are marked wrong, also those that have changed since."""
    return len(_flags(d))


def add_shot_routes(app: FastAPI, root: Path, sheet_dir: Callable[[str, str], Path], league_rule: LeagueRule,
                    stones_per_end: Callable[[Path], int], summary: Callable[[Path], dict],
                    hold: Callable[[], bool] = lambda: False) -> Analyses:
    """root: where the games are. hold: whether games analysed by themselves have to wait."""
    busy = threading.Lock()                       # one analysis at a time
    flagging = threading.Lock()

    @app.get("/api/shots/{folder}/{sheet}")
    def done(folder: str, sheet: str):
        """The game's rule, and {clip name: result} for the throws analysed so far."""
        d = sheet_dir(folder, sheet)
        throws, saved = _throws(d), _load(d)
        rule, wrong = game_rule(d, league_rule, throws), flagged(d)
        return {"rule": rule, "flagged": [t.clip for i, t in enumerate(throws) if shots.key(throws, i) in wrong], "shots": {
            t.clip: {**saved[k], **shots.protected(saved[k], t.stone, rule)}
            for i, t in enumerate(throws) if (k := shots.key(throws, i)) in saved}}

    @app.put("/api/shots/{folder}/{sheet}/rule")
    def set_rule(folder: str, sheet: str, body: Rule):
        keep_rule(sheet_dir(folder, sheet), body.rule)
        return done(folder, sheet)

    @app.put("/api/shots/{folder}/{sheet}/{clip}/flag")
    def flag(folder: str, sheet: str, clip: str, body: Flag):
        """Say that a throw's drawing looks wrong, or doesn't after all. What it showed is
        kept with it, so it can be looked into also after the analysis has changed."""
        d = sheet_dir(folder, sheet)
        throws = _throws(d)
        k = next((shots.key(throws, i) for i, t in enumerate(throws) if t.clip == clip), None)
        shot = _load(d).get(k)
        if shot is None:
            raise HTTPException(404, "this throw isn't analyzed")
        with flagging:
            flags = _flags(d)
            note = flags.pop(k, {}).get("note", "")
            if body.wrong:
                flags[k] = {"clip": clip, "note": note, "at": dt.datetime.now().isoformat(timespec="seconds"),
                            "version": shots.VERSION, "shot": shot}
            _write(d / "shots" / "flags.json", flags)
        return done(folder, sheet)

    def marks_of(d: Path) -> list[dict]:
        """Each drawing that's marked wrong as it was then (`marked`), and what the analysis says now.
        state: same | changed | none (not analysed since the analysis was improved) | gone (the throw was corrected)."""
        flags = _flags(d)
        if not flags:
            return []
        g, throws, saved = summary(d), _throws(d), _load(d)
        rule = game_rule(d, league_rule, throws)
        by_key = {shots.key(throws, i): t for i, t in enumerate(throws)}
        out = []
        for k, f in flags.items():
            t, now = by_key.get(k), saved.get(k)
            show = lambda shot: {**shot, **shots.protected(shot, t and t.stone, rule)}
            out.append({
                "game_id": g["id"], "name": g["name"], "draw": g["draw"], "sheet": g["sheet"], "key": k,
                "clip": t.clip if t else f["clip"], "time": float(k.split()[0]), "at": f["at"], "version": f["version"],
                "note": f.get("note", ""), "marked": show(f["shot"]), "now": show(now) if t and now else None,
                "state": "gone" if t is None else "none" if now is None else "same" if now == f["shot"] else "changed"})
        return sorted(out, key=lambda x: x["time"])

    @app.get("/api/marked")
    def marks() -> list[dict]:
        """Every drawing that's marked wrong, the latest games first."""
        found = []
        for f in root.glob("*/sheet*/shots/flags.json"):
            try:
                found.append(marks_of(f.parent.parent))
            except (OSError, ValueError, KeyError) as e:
                log.warning("%s can't be read: %s", f, e)
        return [m for ms in sorted((ms for ms in found if ms), key=lambda ms: (ms[0]["draw"], ms[0]["game_id"]), reverse=True) for m in ms]

    def change(d: Path, key: str, how: Callable[[dict], None]) -> list[dict]:
        with flagging:
            flags = _flags(d)
            if key not in flags:
                raise HTTPException(404, "this drawing isn't marked any more")
            how(flags)
            _write(d / "shots" / "flags.json", flags)
        return marks()

    @app.put("/api/marked/{folder}/{sheet}")
    def note(folder: str, sheet: str, body: Note):
        """Say what's wrong with a marked drawing."""
        return change(sheet_dir(folder, sheet), body.key, lambda flags: flags[body.key].update(note=body.note.strip()))

    @app.delete("/api/marked/{folder}/{sheet}")
    def unmark(folder: str, sheet: str, key: str):
        return change(sheet_dir(folder, sheet), key, lambda flags: flags.pop(key))

    def result(d: Path, clip: str) -> dict:
        """What a throw did, analysed now."""
        with busy:
            throws = _throws(d)
            i = next((i for i, t in enumerate(throws) if t.clip == clip), None)
            if i is None:
                raise HTTPException(404, "clip not found")
            try:
                r = shots.analyse(d, throws, i)
            except ValueError as e:
                raise HTTPException(422, str(e))
            except Exception as e:  # noqa: BLE001
                log.exception("analysing %s failed", clip)
                raise HTTPException(500, f"couldn't analyse this clip: {e}")
            keys = {shots.key(throws, j) for j in range(len(throws))}
            saved = {k: v for k, v in _load(d).items() if k in keys}
            saved[shots.key(throws, i)] = r
            _write(d / "shots" / "shots.json", {"version": shots.VERSION, "shots": saved})
        return {**r, **shots.protected(r, throws[i].stone, game_rule(d, league_rule, throws))}

    def analyse_at(game_id: str, t: float):
        d = sheet_dir(*game_id.split("/"))
        clip = next((x.clip for x in _throws(d) if x.t == t), None)
        if clip is None:
            raise HTTPException(404, "this throw was corrected or removed")
        result(d, clip)

    def left(game_id: str) -> dict[str, float]:
        d = sheet_dir(*game_id.split("/"))
        throws, saved = _throws(d), _load(d)
        return {t.clip: t.t for i, t in enumerate(throws) if shots.key(throws, i) not in saved}

    def ended(game_id: str):
        (sheet_dir(*game_id.split("/")) / "shots" / WANTED).unlink(missing_ok=True)
    analyses = Analyses(analyse_at, left, hold, ended)

    def want(d: Path):
        """Analyse all of a game in the background. A file says so until that's done, so it goes on after a restart."""
        _write(d / "shots" / WANTED, {})
        g = summary(d)
        analyses.add_background(g["id"], g["name"], g["sheet"])
    analyses.want = want

    @app.post("/api/shots/{folder}/{sheet}", status_code=202)
    def queue(folder: str, sheet: str, body: Wanted):
        """Have throws analysed one after the other, also after the page is left."""
        d = sheet_dir(folder, sheet)
        times, g = {t.clip: t.t for t in _throws(d)}, summary(d)
        if missing := [c for c in body.clips if c not in times]:
            raise HTTPException(404, f"clip not found: {missing[0]}")
        return analyses.add(g["id"], g["name"], g["sheet"], body.label, {c: times[c] for c in body.clips})

    @app.post("/api/shots/{folder}/{sheet}/{clip}")
    def analyse(folder: str, sheet: str, clip: str):
        return result(sheet_dir(folder, sheet), clip)

    reading = threading.Lock()

    @app.get("/api/scores/{folder}/{sheet}")
    def scores(folder: str, sheet: str):
        """Each end's score: from the scoreboard, or, for ends that aren't on it (usually
        the last), estimated from the stones. The first time this takes several seconds."""
        d = sheet_dir(folder, sheet)
        with reading:
            up = pipeline.board_cards(d)
            throws = _throws(d)
            ends = list(dict.fromkeys(t.end for t in throws))       # games made with an older method don't start at 1
            found = {s.end: ("board", s) for s in end_scores(up, len(ends))}
            missing = [n for n in range(1, len(ends) + 1) if n not in found]
            for n in missing:
                i = max(i for i, t in enumerate(throws) if t.end == ends[n - 1])
                if (throws[i].stone or 0) < stones_per_end(d) - 1:
                    continue                                         # not played out, so the stones don't tell
                shot = _load(d).get(shots.key(throws, i))
                if not shot and len(missing) <= 2:                   # a whole game would take too long
                    try:
                        shot = result(d, throws[i].clip)
                    except HTTPException:
                        continue
                if shot and (s := from_stones(shot["after"], n)):
                    found[n] = "stones", s
        return [{"end": str(e), "source": source, "colour": s.colour, "points": s.points}
                for n, e in enumerate(ends, 1) if n in found for source, s in [found[n]]]
    return analyses
