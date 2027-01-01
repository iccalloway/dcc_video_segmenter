"""How far long work is, for whoever wants to show it, such as the web app.

The work says which stage it's at with `stage(name)`, and how far that is with
`at(0..1)`. `with part(a, b):` makes what's inside count for only that stretch of
the stage. Nothing happens unless the work runs inside `with reporting(report):`,
on the same thread; then report(stage, how far) is called each time.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Callable

# the stages of processing a game, in order
REPLAY, DOWNLOAD, THROWS, CLIPS, STORE = STAGES = ("replay", "download", "throws", "clips", "store")
_here = threading.local()


@contextmanager
def reporting(report: Callable[[str, float], None]):
    before = vars(_here).copy()
    _here.report, _here.stage, _here.span = report, "", (0.0, 1.0)
    try:
        yield
    finally:
        vars(_here).clear()
        vars(_here).update(before)


def wanted() -> bool:
    return getattr(_here, "report", None) is not None


def stage(name: str):
    if wanted():
        _here.stage, _here.span = name, (0.0, 1.0)
        _here.report(name, 0.0)


def at(x: float):
    if wanted() and _here.stage:
        a, b = _here.span
        _here.report(_here.stage, a + (b - a) * min(1.0, max(0.0, x)))


@contextmanager
def part(a: float, b: float):
    if not wanted():
        yield
        return
    before = lo, hi = _here.span
    _here.span = lo + (hi - lo) * a, lo + (hi - lo) * b
    try:
        at(0)
        yield
        at(1)
    finally:
        _here.span = before


def each(items):
    """Go through a list, saying how far it is."""
    items = list(items)
    for i, x in enumerate(items):
        at(i / len(items))
        yield x
