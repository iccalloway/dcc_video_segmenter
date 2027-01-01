"""Stopping long work from outside, such as the web app's Cancel.

The work runs inside `with stoppable(stop):`. Until another thread calls
`stop.request()` nothing is different. After that, the next `check()`, or the
program that `run()` is waiting for, ends the work with Stopped. Results are
written inside `with protected():`, which is never interrupted.
"""
from __future__ import annotations

import atexit
import os
import signal
import subprocess
import threading
import time
from contextlib import contextmanager

POLL_S = 0.2
_here = threading.local()                    # the thread's Stop, if it has one
_running: set[subprocess.Popen] = set()


class Stopped(Exception):
    """The work was cancelled."""


class Stop:
    def __init__(self):
        self._lock = threading.Lock()
        self._protected = False
        self.requested = False
        self.kept = False                    # the protected part is done: what's cancelled now came after it

    @property
    def possible(self) -> bool:
        return not (self._protected or self.requested)

    def request(self) -> bool:
        """Ask the work to stop. False if it can't any more, or not just now."""
        with self._lock:
            if self._protected:
                return False
            self.requested = True
            return True

    def protect(self, on: bool):
        with self._lock:
            if on and self.requested:
                raise Stopped
            self._protected = on


@contextmanager
def stoppable(stop: Stop):
    before = getattr(_here, "stop", None)
    _here.stop = stop
    try:
        yield stop
    finally:
        _here.stop = before


def check():
    """Raises Stopped if this thread's work was cancelled."""
    stop = getattr(_here, "stop", None)
    if stop is not None and stop.requested:
        raise Stopped


@contextmanager
def protected():
    """Work that has to be finished once begun."""
    stop = getattr(_here, "stop", None)
    if stop is None or stop._protected:
        yield
        return
    stop.protect(True)
    try:
        yield
        stop.kept = True
    finally:
        stop.protect(False)


def _kill(p: subprocess.Popen):
    """With the programs it started: yt-dlp leaves the download to ffmpeg."""
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except (OSError, AttributeError):
        p.kill()


@atexit.register
def _kill_all():
    for p in list(_running):
        _kill(p)


def run(cmd, *, timeout: float | None = None, capture_output=False, check=False, text=False, meanwhile=None):
    """subprocess.run, except that it also ends when this thread's work is cancelled.
    meanwhile: called several times a second then, to follow how far it is."""
    stop = getattr(_here, "stop", None)
    if stop is None:
        return subprocess.run(cmd, timeout=timeout, capture_output=capture_output, check=check, text=text)
    if stop.requested:
        raise Stopped
    pipe = subprocess.PIPE if capture_output else None
    p = subprocess.Popen(cmd, stdout=pipe, stderr=pipe, text=text, start_new_session=True)
    _running.add(p)
    until = time.monotonic() + timeout if timeout else float("inf")
    try:
        while True:
            try:
                out, err = p.communicate(timeout=POLL_S)
                break
            except subprocess.TimeoutExpired:
                if stop.requested:
                    raise Stopped from None
                if meanwhile:
                    meanwhile()
                if time.monotonic() > until:
                    raise subprocess.TimeoutExpired(cmd, timeout) from None
    except BaseException:
        _kill(p)
        p.communicate()
        raise
    finally:
        _running.discard(p)
    if check and p.returncode:
        raise subprocess.CalledProcessError(p.returncode, cmd, out, err)
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)
