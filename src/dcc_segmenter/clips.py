"""The clip of a throw, made when it's needed.

Analysing a game cuts all its clips, but the clean-up (tidy.py) removes them
after a while, as they can be cut again in about a second from the full video,
also when only the video store has that. Whatever reads a clip asks for it with
`at_hand(path)`, which gives the same path back once the file is there.
"""
from __future__ import annotations

import os
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from . import videostore
from .output import clip_windows, cut_clip

_guard = threading.Lock()
_locks: dict[str, threading.RLock] = {}


def _lock(path: Path) -> threading.RLock:
    with _guard:
        return _locks.setdefault(str(path), threading.RLock())


@contextmanager
def changing(sheet: str | Path):
    """While a sheet's clips and throws.csv are replaced, which belong together."""
    with _lock(Path(sheet)):
        yield


def windows(sheet: str | Path) -> dict[str, tuple[float, float]]:
    """{clip name: (start, stop) in the game video} of the throws in throws.csv."""
    from . import pipeline
    throws = [t for t in pipeline.read_csv(Path(sheet) / "throws.csv") if not t.suspect]
    return {t.clip: w for t, w in zip(throws, clip_windows(throws)) if t.clip}


def available(sheet: str | Path, name: str) -> bool:
    """A throw's clip is there, or can be made."""
    return bool(name) and ((Path(sheet) / "clips" / name).exists() or videostore.available(sheet))


def at_hand(path: str | Path) -> Path:
    """Make <sheet>/clips/<name> if it isn't there."""
    path = Path(path)
    if path.parent.name != "clips":
        return path
    with _lock(path):
        try:
            if time.time() - path.stat().st_mtime > 3600:
                os.utime(path)                           # in use: the clean-up goes by this
            return path
        except FileNotFoundError:
            pass
        except OSError:                                  # not ours to change, but it's there
            return path
        sheet = path.parent.parent
        try:
            window = windows(sheet).get(path.name)
        except OSError:
            window = None
        if window is None:
            raise FileNotFoundError(f"there's no throw with the clip {path.name}")
        tmp = sheet / f".clip-{uuid.uuid4().hex}.mp4"
        try:
            _cut(sheet, window, tmp)
            with changing(sheet):
                if windows(sheet).get(path.name) != window:
                    raise videostore.StoreError("this throw was corrected just now, so try again")
                path.parent.mkdir(exist_ok=True)
                tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    return path


def all_at_hand(sheet: str | Path):
    for name in windows(sheet):
        at_hand(Path(sheet) / "clips" / name)


def _cut(sheet: Path, window: tuple[float, float], dest: Path):
    start, stop = window
    for again in (True, False):                          # the video on disk can be removed just then
        local = (sheet / videostore.VIDEO).exists()
        source = sheet / videostore.VIDEO if local else videostore.link(sheet)
        try:
            cut_clip(source, start, stop, dest)
            if local:
                return
            end = (videostore.stored(sheet) or {}).get("seconds") or stop
            if videostore.seconds(dest) >= min(stop, end) - start - 1:
                return
        except (subprocess.SubprocessError, ValueError):  # its text has the private address in it
            pass
        if not again:
            raise videostore.StoreError("couldn't cut this throw's clip from the full video")
