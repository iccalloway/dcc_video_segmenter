"""Single detectors against hand-checked labels, and per-end throw counts on
any analysed sheet (no labels needed)."""
from __future__ import annotations

from pathlib import Path

from ..features import compute, load_cached
from ..features.delivery_colour import DeliveryColour
from ..features.motion import Motion
from ..features.overhead_flow import OverheadFlow
from ..io.calibration import Calibration
from ..io.video import GameVideo
from . import labels as L

# a throw's time is its motion burst's start, so bursts should start close to it
BURST_WINDOW = (-3.0, 3.0)
SLIDE_WINDOW = (-8.0, 4.0)         # slides start earlier: at the hack


def _match(events, labels, window):
    """(events used, labelled throws without one): each throw takes the
    nearest unused event in the same direction."""
    used, missed = set(), []
    for x in labels:
        hit = [i for i, e in enumerate(events) if e.toward == x.toward and i not in used
               and window[0] <= e.t_start - x.t <= window[1]]
        if hit:
            used.add(min(hit, key=lambda i: abs((events[i].t_release or events[i].t_start) - x.t)))
        else:
            missed.append(x)
    return used, missed


def motion_bursts(sheet: Path, labels: list[L.Label]) -> list[str]:
    from ..detect.bursts import MotionBursts
    tr = load_cached(sheet, Motion())
    if tr is None:
        return ["no cached motion: run the pipeline on this sheet first"]
    ev = MotionBursts().detect({"motion": tr}, Calibration.load(sheet))
    game = [x for x in labels if x.kind == "throw"]
    used, missed = _match(ev, game, BURST_WINDOW)
    lines = [f"motion bursts: {len(game) - len(missed)}/{len(game)} labelled throws start a burst; "
             f"{len(ev) - len(used)} other bursts (walks, sweeping, practice)"]
    lines += [f"    no burst for {x.timestamp} E{x.end}S{x.stone}" for x in missed]
    return lines


def slides(sheet: Path, labels: list[L.Label]) -> list[str]:
    from ..detect.slides import Slides
    tr = load_cached(sheet, OverheadFlow())
    if tr is None:
        return ["no cached overhead_flow: run the pipeline on this sheet first"]
    ev = Slides().detect({"overhead_flow": tr}, None)
    game = [x for x in labels if x.kind == "throw"]
    used, missed = _match(ev, game, SLIDE_WINDOW)
    lines = [f"slides: {len(game) - len(missed)}/{len(game)} labelled throws have a slide; "
             f"{len(ev) - len(used)} other slides (walks, practice, stones arriving)"]
    lines += [f"    no slide for {x.timestamp} E{x.end}S{x.stone}" for x in missed]
    return lines


def delivery_colour(sheet: Path, labels: list[L.Label]) -> list[str]:
    from ..detect.colour import DeliveryColours
    game = [x for x in labels if x.kind == "throw" and x.colour]
    tr = compute(GameVideo(sheet / "game.mp4"), Calibration.load(sheet), [DeliveryColour()],
                 inputs={"deliveries": [(x.t, x.toward) for x in game]})
    ev = DeliveryColours().detect(tr, None)
    right = sum(1 for x, e in zip(game, ev) if e.colour == x.colour)
    unseen = sum(1 for e in ev if e.colour is None)
    lines = [f"delivery colour: {right}/{len(game)} right, {len(game) - right - unseen} wrong, {unseen} unread"]
    lines += [f"    {x.timestamp} E{x.end}S{x.stone} is {x.colour}, read {e.colour} "
              f"(yellow {e.votes_yellow}, red {e.votes_red})"
              for x, e in zip(game, ev) if e.colour not in (None, x.colour)]
    return lines


DETECTORS = {"motion_bursts": motion_bursts, "slides": slides, "delivery_colour": delivery_colour}


def evaluate(labels_dir: Path, games_dir: Path, which: list[str], only: str | None = None) -> list[str]:
    out = []
    for f in sorted(Path(labels_dir).glob("*__*.csv")):
        if only and only not in f.stem:
            continue
        out.append(f.stem)
        sheet = L.sheet_dir(games_dir, f.stem)
        labels = L.load(f)
        for name in which:
            out += ["  " + line for line in DETECTORS[name](sheet, labels)]
    return out


def end_counts(games_dir: Path, only: str | None = None) -> list[str]:
    """Throws per end as detected on every sheet (no labels needed): a quick
    check that every complete end has 16 (fours) or 10 (doubles) throws."""
    from ..pipeline import detected
    out = []
    for f in sorted(Path(games_dir).glob("*/*/throws.csv")):
        name = f"{f.parent.parent.name}/{f.parent.name}"
        if only and only not in name:
            continue
        n = 10 if "oubles" in name else 16
        th = [t for t in detected(f.parent) if not t.suspect]
        counts = [sum(1 for t in th if t.end == e) for e in sorted({t.end for t in th})]
        out.append(f"{name:<62} {n} per end: {counts}  ({sum(c != n for c in counts)} ends off)")
    return out
