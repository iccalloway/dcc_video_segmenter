"""Per-sheet calibration: where things are in this sheet's picture.

Pure data: the schema, JSON load/save and a content hash. Nothing here
computes calibration (that is the calibrate/ bootstrap, phase 5), so this
module depends on nothing above layer 1.

Every field is optional; a field left as None means "not known yet". A field
set by hand is never overwritten by the bootstrap (it records which fields it
filled in `auto`).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

FILE = "calibration.json"


@dataclass
class Calibration:
    # (x, y) of the hack in each end camera, as fractions of that panel
    hack: dict[str, tuple[float, float]] | None = None          # {"end_blue": (x, y), ...}
    # house centre (x, y) and radius, fractions of each overhead panel
    house: dict[str, tuple[float, float, float]] | None = None   # {"over_blue": (x, y, r), ...}
    stone_radius: float | None = None                            # fraction of overhead panel width
    # True where an overhead must be flipped so "away from the hack" is +y
    flip: dict[str, bool] | None = None
    auto: list[str] = field(default_factory=list)                # fields filled by the bootstrap

    def hash(self, names: list[str] | tuple[str, ...] = ()) -> str:
        """Short hash of the named fields (all data fields when empty). Feature
        caches are keyed on the fields each feature reads, so editing one field
        only recomputes the features that use it."""
        names = sorted(names) or sorted(f.name for f in fields(self) if f.name != "auto")
        blob = json.dumps({n: getattr(self, n) for n in names}, sort_keys=True, default=list)
        return hashlib.sha1(blob.encode()).hexdigest()[:10]

    @classmethod
    def load(cls, path: str | Path) -> "Calibration":
        path = Path(path)
        if path.is_dir():
            path = path / FILE
        if not path.exists():
            return cls()
        data = json.loads(path.read_text())
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        if path.is_dir():
            path = path / FILE
        path.write_text(json.dumps(asdict(self), indent=2, sort_keys=True) + "\n")
        return path
