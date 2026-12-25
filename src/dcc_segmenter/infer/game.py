"""From a sheet's features to its labelled throws."""
from __future__ import annotations

import logging

from .. import features
from ..detect import placed_stones
from ..detect.bursts import NEAR_BAND, MotionBursts, smooth
from ..detect.colour import DeliveryColours
from ..detect.slides import Slides
from ..features.delivery_colour import DeliveryColour
from ..model import Throw
from . import candidates, ends
from .solver import MIN_GAP, OTHER, margin, rival, solve
from .terms import PLACED_STONES, TERMS

log = logging.getLogger(__name__)

PARTIAL = "suspect: short group at start/end (practice, partial end, next draw)"
OFF_BY_ONE = "stone numbers may be off by one"
WHICH_COLOUR = "team colour uncertain"
UNSURE = 0.5          # an end's labels are uncertain below this cost margin


def find_groups(tracks) -> list[list[candidates.Candidate]]:
    """Possible throws from the cached features, one group per stretch of play
    in one direction."""
    motion, occ = tracks["motion"], tracks.get("occupancy")
    blue = smooth(motion.col(NEAR_BAND["to_scoreboard_end"]))
    red = smooth(motion.col(NEAR_BAND["to_window_end"]))
    bursts = MotionBursts().detect(tracks, None)
    slides = Slides().detect(tracks, None)
    play = ends.Play(blue, red, occ.as_array() if occ is not None else None, slides)
    return ends.group(candidates.find(motion.as_array(), bursts, slides, play, blue, red), play)


def read_colours(cands: list[candidates.Candidate], video, calib):
    """Look for the delivered stone in each candidate's video."""
    tracks = features.compute(video, calib, [DeliveryColour()],
                              inputs={"deliveries": [(c.t, c.toward) for c in cands]})
    for c, ev in zip(cands, DeliveryColours().detect(tracks, calib)):
        c.votes_yellow, c.votes_red = ev.votes_yellow, ev.votes_red


def infer(video, tracks, calib, stones_per_end: int = 16) -> list[Throw]:
    """Every throw, in time order, with its end, stone number and colour."""
    groups = find_groups(tracks)
    half = stones_per_end // 2          # with fewer throws it's never a real end
    maybe = [g for g in groups if len(g) >= half]
    log.info("reading stone colours (%d possible throws)", sum(map(len, maybe)))
    read_colours([c for g in maybe for c in g], video, calib)

    out: list[Throw] = []
    number = 0
    for g in groups:
        number += 1
        labelled = label_end(g, number, stones_per_end, video, out) if len(g) >= half else []
        out += labelled if len(labelled) >= half else partial(g, number)
    return out


def label_end(g, number: int, n: int, video, before: list[Throw]) -> list[Throw]:
    best = solve(g, n, TERMS)
    if n == 10 and best[0].stones:
        i = min(best[0].stones)
        first = placed_stones.first_colour(video, g[i].toward, g[i].t, before[-1].t if before else None)
        if first:
            best = solve(g, n, TERMS, {OTHER[first]: PLACED_STONES})
    lab = best[0]
    doubt = ""
    if margin(best) < UNSURE:
        # the rival may only shift the numbers: with a throw missing, the same
        # colours fit one stone later or earlier
        other = rival(best)
        shared = [i for i in lab.stones if i in other.stones]
        same = shared and all(lab.colour(i) == other.colour(i) for i in shared)
        doubt = OFF_BY_ONE if same else WHICH_COLOUR
    check = end_check(sorted(lab.stones.values()), n, doubt)
    out = []
    for i, stone in lab.stones.items():
        flags = [t.flag(g[i]) for t in TERMS if lab.costs[i][t.name] >= t.flag_at]
        out.append(Throw(t=g[i].t, toward=g[i].toward, end=number, stone=stone, colour=lab.colour(i),
                         flag="; ".join(flags), check=check, evidence=g[i].evidence, extra=lab.costs[i]))
    return out


def end_check(stones: list[int], n: int, doubt: str = "") -> str:
    """Why an end's labels need a human look ("" if they don't)."""
    why = []
    last = max(stones, default=0)
    gaps = [k for k in range(1, last + 1) if k not in stones]
    if gaps:
        why.append("stone " + ", ".join(map(str, gaps)) + " not detected (no clip)")
    if last < n:
        why.append(f"last {n - last} stone(s) of the end not found")
    if doubt:
        why.append(doubt)
    return "; ".join(why)


def partial(g, number: int) -> list[Throw]:
    """Practice, a partial end or the next draw: throws at least MIN_GAP apart,
    counted but not labelled."""
    out: list[Throw] = []
    for c in g:
        if not out or c.t - out[-1].t >= MIN_GAP:
            out.append(Throw(t=c.t, toward=c.toward, end=number, stone=len(out) + 1, flag=PARTIAL,
                             evidence=c.evidence))
    return out
