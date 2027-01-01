"""What the app is doing besides processing streams (State in app.py): the queue
of throws to analyse, and the downloads being sent. Both can be cancelled, and
are listed by GET /api/activity. Neither outlives a restart, except a game
that's analysed by itself after processing (`want` in shots_api.py)."""
from __future__ import annotations

import itertools
import logging
import threading
import time
from bisect import bisect_right
from dataclasses import dataclass, field
from itertools import accumulate
from typing import Callable, Iterator

from fastapi import HTTPException

log = logging.getLogger(__name__)
HELD_S = 2                                   # how often held work looks whether it can go on
KEEP = 20                                    # finished ones that stay listed


@dataclass
class Task:
    id: int
    game_id: str
    name: str
    sheet: int
    label: str                               # which throws: "game", "end 3", or "" for a selection
    status: str = "queued"                   # queued | running | done | failed | cancelled
    message: str = ""
    created: float = field(default_factory=time.time)
    started: float = 0.0
    finished: float = 0.0
    cancelling: bool = False

    @property
    def active(self) -> bool:
        return self.status in ("queued", "running")

    def end(self, status: str, message: str = ""):
        self.status, self.message, self.finished = status, message, time.time()

    def view(self) -> dict:
        shown = {k: v for k, v in vars(self).items() if not k.startswith("_")}
        return {**shown, "can_cancel": self.active and not self.cancelling}


class Tasks:
    def __init__(self):
        self.lock = threading.Lock()
        self.ids = itertools.count(1)
        self.tasks: dict[int, Task] = {}

    def view(self) -> list[dict]:
        with self.lock:
            return [t.view() for t in sorted(self.tasks.values(), key=lambda t: -t.id)]

    def _add(self, task: Task):
        self.tasks[task.id] = task
        for old in sorted((t for t in self.tasks.values() if not t.active), key=lambda t: -t.id)[KEEP:]:
            del self.tasks[old.id]

    def cancel(self, id_: int):
        with self.lock:
            task = self.tasks.get(id_)
            if task is None:
                raise HTTPException(404, "that isn't listed any more")
            if task.status == "queued":
                task.end("cancelled")
            elif task.active:
                task.cancelling = True


# ------------------------------------------------------------------ analyses
@dataclass
class Batch(Task):
    clips: list[str] = field(default_factory=list)       # still waiting
    running: str = ""                                    # the clip being analysed
    total: int = 0
    done: int = 0                                        # with those that failed
    failed: dict[str, str] = field(default_factory=dict)          # clip -> why
    background: bool = False                             # a game analysed by itself, which everything else goes before
    held: bool = False                                   # it's waiting for streams being processed
    _times: dict[str, float] = field(default_factory=dict)        # clip -> its throw's time, which a correction keeps
    _failed_at: set[float] = field(default_factory=set)           # the times of those that failed


class Analyses(Tasks):
    """Analyses throws one at a time, in the order asked for, except that a
    single throw doesn't wait for a whole end or game.

    analyse: (game_id, time of the throw) -> None; raises HTTPException if it can't.
    left: (game_id) -> {clip: time of the throw} of those without a result. A game in the
    background is asked about again at its end, as corrections may have changed its throws.
    busy: whether background work has to wait. ended: (game_id) once a game in the background is over."""

    def __init__(self, analyse: Callable[[str, float], object], left: Callable[[str], dict[str, float]] = lambda g: {},
                 busy: Callable[[], bool] = lambda: False, ended: Callable[[str], None] = lambda g: None):
        super().__init__()
        self.analyse, self.left, self.busy, self.ended = analyse, left, busy, ended
        self.wake = threading.Condition(self.lock)
        threading.Thread(target=self._work, name="dcc-analyses", daemon=True).start()

    def add(self, game_id: str, name: str, sheet: int, label: str, throws: dict[str, float]) -> dict:
        """throws: {clip: time of the throw}. Those already waiting aren't added again."""
        with self.wake:
            waiting = {(b.game_id, c) for b in self.tasks.values() if b.active and not b.cancelling
                       for c in [*([] if b.background else b.clips), b.running]}
            throws = {c: t for c, t in throws.items() if (game_id, c) not in waiting}
            if not throws:
                raise HTTPException(409, "These throws are already waiting to be analyzed.")
            b = Batch(next(self.ids), game_id, name, sheet, label, clips=list(throws), total=len(throws), _times=throws)
            self._add(b)
            self.wake.notify()
            return b.view()

    def add_background(self, game_id: str, name: str, sheet: int) -> None:
        """Analyse what's left of a game when there's nothing else to do."""
        throws = self.left(game_id)
        with self.wake:
            if any(b.background and b.active and b.game_id == game_id for b in self.tasks.values()):
                return
            if throws:
                self._add(Batch(next(self.ids), game_id, name, sheet, "game", clips=list(throws), total=len(throws),
                                background=True, held=self.busy(), _times=throws))
                self.wake.notify()
                return
        self.ended(game_id)

    def cancel(self, id_: int):
        super().cancel(id_)
        with self.lock:
            b = self.tasks[id_]
            if b.cancelling and b.active and not b.running:        # between two throws
                b.clips = []
                b.end("cancelled")
            over = b.background and b.status == "cancelled"
        if over:
            self.ended(b.game_id)

    def _next(self) -> Batch | None:
        waiting = [b for b in self.tasks.values() if b.active and b.clips]
        if any(b.background for b in waiting):
            busy = self.busy()
            for b in waiting:
                b.held = b.background and busy
        return min((b for b in waiting if not b.held), key=lambda b: (b.background, b.total > 1, b.id), default=None)

    def _more(self, b: Batch) -> dict[str, float]:
        """Throws of a background game that are still without a result, and didn't fail."""
        try:
            return {c: t for c, t in self.left(b.game_id).items() if t not in b._failed_at}
        except Exception:  # noqa: BLE001  (the game is gone)
            return {}

    def _work(self):
        while True:
            with self.wake:
                while (b := self._next()) is None:
                    self.wake.wait(HELD_S if any(b.held and b.active for b in self.tasks.values()) else None)
                b.running = clip = b.clips.pop(0)
                b.status, b.started = "running", b.started or time.time()
            error = ""
            try:
                # one in the background may have been done by itself meanwhile, or corrected: then it's found again at the end
                if not b.background or b._times[clip] in self.left(b.game_id).values():
                    self.analyse(b.game_id, b._times[clip])
            except HTTPException as e:
                error = str(e.detail)
            except Exception as e:  # noqa: BLE001  (shown in the UI)
                log.exception("analysing %s of %s failed", clip, b.game_id)
                error = str(e)
            if error:
                b._failed_at.add(b._times[clip])
            more = self._more(b) if b.background and not b.clips and not b.cancelling else {}
            with self.wake:
                b.running, b.done = "", b.done + 1
                if more and not b.cancelling:
                    b.clips, b._times, b.total = list(more), more, b.done + len(more)
                if error:
                    b.failed = {**b.failed, clip: error}
                if b.cancelling and b.clips:
                    b.clips = []
                    b.end("cancelled")
                elif not b.clips:
                    n = len(b.failed)
                    b.end("failed" if n else "done", "" if not n else error if b.total == 1 else f"{n} of {b.total} couldn't be analyzed")
            if b.background and not b.active:
                self.ended(b.game_id)


# ------------------------------------------------------------------ downloads
class Cancelled(Exception):
    """Ends a download that was cancelled. Only an error tells the browser that
    the file isn't complete."""


class _Quiet(logging.Filter):
    """Keeps cancelled downloads out of the server's error log."""

    def filter(self, record):
        e = record.exc_info[1] if record.exc_info else None
        while isinstance(e, BaseExceptionGroup) and len(e.exceptions) == 1:
            e = e.exceptions[0]
        return not isinstance(e, Cancelled)


@dataclass
class Download(Task):
    total: int = 0                                       # files
    done: int = 0
    size: int = 0                                        # bytes
    sent: int = 0


class Downloads(Tasks):
    def __init__(self):
        super().__init__()
        logging.getLogger("uvicorn.error").addFilter(_Quiet())

    def send(self, game_id: str, name: str, sheet: int, label: str, sizes: list[int], data: Iterator[bytes]) -> Iterator[bytes]:
        """data, listed while it's being sent. sizes: of each file, more or less."""
        with self.lock:
            upto = list(accumulate(sizes))                             # how much is sent when each file is
            d = Download(next(self.ids), game_id, name, sheet, label, total=len(sizes), size=upto[-1])
            self._add(d)

        def chunks():
            with self.lock:
                if d.status == "queued":
                    d.status, d.started = "running", time.time()
            try:
                for chunk in data:
                    if d.cancelling or not d.active:
                        raise Cancelled
                    yield chunk
                    d.sent = min(d.size, d.sent + len(chunk))
                    d.done = bisect_right(upto, d.sent)
                with self.lock:
                    d.sent, d.done = d.size, d.total
                    d.end("done")
            finally:                                     # also when the browser went away
                with self.lock:
                    if d.active:
                        d.end("cancelled")
        return chunks()
