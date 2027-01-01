"""Feature protocols, the track container, and the runner with its cache.

Two kinds of feature, so that the runner (not the feature) owns decoding:

- FrameFeature: fed frames one at a time. Features with the same decode spec
  (rate, size, grey or colour) share one pass over the video.
- SeekFeature: needs random access, e.g. a few frames around given times.

Tracks are cached in <out_dir>/features/<name>.v<version>.<calib>.npz, where
<calib> hashes only the calibration fields the feature reads: editing one
field recomputes just the features that use it.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import numpy as np

from .. import progress
from ..io.calibration import Calibration
from ..io.video import GameVideo

log = logging.getLogger(__name__)

CACHE_DIR = "features"


@dataclass
class FeatureTrack:
    t: np.ndarray                      # (N,) seconds
    values: np.ndarray                 # (N, K)
    columns: list[str]
    meta: dict = field(default_factory=dict)

    def as_array(self) -> np.ndarray:
        """(N, 1+K): time in column 0, as the pre-phase-2 .npy files were."""
        return np.column_stack([self.t, self.values]) if len(self.t) else np.zeros((0, 1 + len(self.columns)))

    @classmethod
    def from_array(cls, arr: np.ndarray, columns: list[str], **meta) -> "FeatureTrack":
        arr = np.asarray(arr, dtype=float)
        if arr.ndim != 2 or arr.shape[1] != 1 + len(columns):
            raise ValueError(f"expected (N, {1 + len(columns)}) array, got {arr.shape}")
        return cls(arr[:, 0].copy(), arr[:, 1:].copy(), list(columns), dict(meta))

    def col(self, name: str) -> np.ndarray:
        return self.values[:, self.columns.index(name)]

    def save(self, path: Path):
        np.savez(path, t=self.t, values=self.values, columns=np.array(self.columns),
                 meta=np.array(repr(self.meta)))

    @classmethod
    def load(cls, path: Path) -> "FeatureTrack":
        with np.load(path, allow_pickle=False) as z:
            import ast
            return cls(z["t"], z["values"], [str(c) for c in z["columns"]], ast.literal_eval(str(z["meta"])))


class _Feature:
    name: str = ""
    version: int = 1
    reads: tuple[str, ...] = ()        # calibration fields used (part of the cache key)
    legacy: str | None = None          # pre-phase-2 cache file to adopt, if any
    cache: bool = True                 # False for features of per-run inputs (e.g. throw times)
    columns: list[str] = []

    def from_legacy(self, arr: np.ndarray) -> FeatureTrack:
        return FeatureTrack.from_array(arr, self.columns)


class FrameFeature(_Feature):
    """Fed frames by the runner, one at a time."""

    def decode(self, video: GameVideo) -> tuple[Fraction, tuple[int, int], bool]:
        """(rate, (width, height), grey): how this feature wants its frames.
        Features returning the same spec share one decode pass."""
        raise NotImplementedError

    def init(self, video: GameVideo, calib: Calibration) -> None:
        raise NotImplementedError

    def update(self, t: float, frame: np.ndarray) -> None:
        raise NotImplementedError

    def finalize(self) -> FeatureTrack:
        raise NotImplementedError


class SeekFeature(_Feature):
    """Reads the frames it needs itself (random access)."""

    def compute(self, video: GameVideo, calib: Calibration, inputs: dict) -> FeatureTrack:
        raise NotImplementedError


def cache_path(out_dir: Path, feat, calib: Calibration) -> Path:
    key = calib.hash(feat.reads) if feat.reads else "nocalib"
    return Path(out_dir) / CACHE_DIR / f"{feat.name}.v{feat.version}.{key}.npz"


def _from_cache(out_dir: Path, feat, calib: Calibration) -> FeatureTrack | None:
    p = cache_path(out_dir, feat, calib)
    if p.exists():
        return FeatureTrack.load(p)
    if feat.legacy and (Path(out_dir) / feat.legacy).exists():
        # adopt a pre-phase-2 cache file (computed by the same code, version 1)
        tr = feat.from_legacy(np.load(Path(out_dir) / feat.legacy))
        p.parent.mkdir(parents=True, exist_ok=True)
        tr.save(p)
        log.info("adopted %s as %s", feat.legacy, p.name)
        return tr
    return None


def load_cached(out_dir: str | Path, feat, calib: Calibration | None = None) -> FeatureTrack | None:
    """A feature's cached track in out_dir (new cache or adopted legacy file), or None."""
    return _from_cache(Path(out_dir), feat, calib or Calibration.load(out_dir))


def compute(video: GameVideo, calib: Calibration, feats: list, out_dir: str | Path | None = None,
            inputs: dict | None = None) -> dict[str, FeatureTrack]:
    """Tracks for `feats`, from the cache where possible. Uncached frame
    features with the same decode spec share one pass over the video; seek
    features run after them and receive the frame-feature tracks (and any
    extra `inputs`)."""
    out: dict[str, FeatureTrack] = {}
    todo = []
    for f in feats:
        tr = _from_cache(out_dir, f, calib) if out_dir is not None and f.cache else None
        if tr is not None:
            out[f.name] = tr
        else:
            todo.append(f)

    groups: dict[tuple, list] = {}
    for f in todo:
        if isinstance(f, FrameFeature):
            groups.setdefault(f.decode(video), []).append(f)
    weigh = lambda rate: 2 if rate >= 1 else 1            # decoding often takes about twice as long
    total, done = sum(weigh(rate) for rate, _, _ in groups) or 1, 0
    for (rate, size, grey), group in groups.items():
        log.info("decoding %s at %s fps for %s", video.path.name, rate, ", ".join(f.name for f in group))
        for f in group:
            f.init(video, calib)
        long, said = video.duration or 1, 0.0
        with progress.part(done / total, (done + weigh(rate)) / total):
            for t, frame in video.frames(rate, size, gray=grey):
                for f in group:
                    f.update(t, frame)
                if t - said >= 10:
                    said = t
                    progress.at(t / long)
        done += weigh(rate)
        for f in group:
            out[f.name] = f.finalize()

    for f in todo:
        if isinstance(f, SeekFeature):
            out[f.name] = f.compute(video, calib, {**out, **(inputs or {})})

    if out_dir is not None:
        for f in todo:
            if not f.cache:
                continue
            p = cache_path(out_dir, f, calib)
            p.parent.mkdir(parents=True, exist_ok=True)
            out[f.name].save(p)
    return out
