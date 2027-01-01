"""A game video: random access to frames, and fast sequential passes.

Random access (`frame_at`) uses OpenCV seeking and keeps a small cache, since
detectors often look at the same moments more than once. Sequential passes
(`frames`) decode with ffmpeg, multithreaded, resampled to a fixed rate and
size: much faster than seeking for whole-video features.
"""
from __future__ import annotations

import subprocess
from collections import OrderedDict
from fractions import Fraction
from pathlib import Path

import numpy as np

from .. import stopping


class GameVideo:
    def __init__(self, path: str | Path, cache_size: int = 64):
        self.path = Path(path)
        self._cap = None
        self._cache: OrderedDict[float, np.ndarray | None] = OrderedDict()
        self._cache_size = cache_size
        self._info = None

    # -- metadata ---------------------------------------------------------
    def _probe(self):
        if self._info is None:
            import cv2
            cap = cv2.VideoCapture(str(self.path))
            fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
            n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
            self._info = dict(fps=fps, width=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                              height=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
                              duration=n / fps if fps else 0.0)
            cap.release()
        return self._info

    @property
    def fps(self) -> float:
        return self._probe()["fps"]

    @property
    def duration(self) -> float:
        return self._probe()["duration"]

    @property
    def size(self) -> tuple[int, int]:
        """(width, height) in pixels."""
        i = self._probe()
        return i["width"], i["height"]

    # -- random access ------------------------------------------------------
    def frame_at(self, t: float) -> np.ndarray | None:
        """BGR frame at t seconds (clamped at 0), or None past the end."""
        import cv2
        stopping.check()
        ms = max(0.0, t) * 1000
        key = round(ms, 3)
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        if self._cap is None:
            self._cap = cv2.VideoCapture(str(self.path))
        self._cap.set(cv2.CAP_PROP_POS_MSEC, ms)
        ok, f = self._cap.read()
        f = f if ok else None
        if f is not None:
            f.flags.writeable = False    # shared through the cache: callers must copy to draw
        self._cache[key] = f
        if len(self._cache) > self._cache_size:
            self._cache.popitem(last=False)
        return f

    def frames_at(self, times) -> list[np.ndarray | None]:
        """The frames `frame_at` gives for closely spaced, increasing times, read
        with one seek and then forwards: much cheaper than a seek per frame."""
        import cv2
        stopping.check()
        times, fps = list(times), self.fps
        if not times or not fps:
            return [self.frame_at(t) for t in times]
        self._cap = self._cap or cv2.VideoCapture(str(self.path))
        index = [int(max(0.0, t) * fps + 0.5) for t in times]     # OpenCV's own rounding
        self._cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, times[0]) * 1000)
        ok, at, out = self._cap.grab(), index[0], []
        for i in index:
            while at < i and ok:
                ok = self._cap.grab()
                at += 1
            ok, f = self._cap.retrieve() if ok else (False, None)
            out.append(f if ok else None)
        return out

    def close(self):
        if self._cap is not None:
            self._cap.release()
            self._cap = None
        self._cache.clear()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # -- sequential passes ---------------------------------------------------
    def frames(self, fps, size: tuple[int, int], gray: bool = False, keyframes: bool = False,
               between: tuple[float, float] | None = None):
        """Yield (t, frame) for the whole video at `fps`, scaled to size=(w, h).
        Frames are uint8, (h, w) when gray else (h, w, 3) BGR. fps may be a
        Fraction (e.g. Fraction(1, 5) for one frame every 5 s): times are then
        exact multiples of 1/fps. keyframes: only decode those (every few
        seconds) and repeat them as needed: many times faster.
        between: only this stretch, (start, stop) in seconds."""
        w, h = size
        rate = Fraction(fps).limit_denominator(1000)
        ch = 1 if gray else 3
        start = max(0.0, between[0]) if between else 0.0
        cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", *(["-skip_frame", "nokey"] if keyframes else []),
               *(["-ss", f"{start:.3f}", "-t", f"{between[1] - start:.3f}"] if between else []),
               "-i", str(self.path), "-vf", f"fps={rate.numerator}/{rate.denominator},scale={w}:{h}", "-f", "rawvideo",
               "-pix_fmt", "gray" if gray else "bgr24", "-"]
        n_bytes = w * h * ch
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=n_bytes * 8)
        shape = (h, w) if gray else (h, w, 3)
        n, done = 0, False
        try:
            while True:
                stopping.check()
                buf = p.stdout.read(n_bytes)
                if len(buf) < n_bytes:
                    done = True
                    break
                yield start + float(Fraction(n) / rate), np.frombuffer(buf, np.uint8).reshape(shape)
                n += 1
        finally:
            if not done:          # caller stopped early: stop ffmpeg quietly
                p.kill()
            p.stdout.close()
            p.wait()
