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
BREAK = 15 * 60       # s without a throw that a game doesn't have: ends follow within a few minutes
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
    found = []
    for g in groups:
        labelled = label_end(g, stones_per_end, video, out) if len(g) >= half else []
        found.append(labelled if len(labelled) >= half else [])
        out += found[-1] or partial(g)
    real = of_the_game(found, stones_per_end)
    out, number = [], 0
    for i, g in enumerate(groups):
        if i in real:
            number += 1
            for t in found[i]:
                t.end = number
        out += found[i] if i in real else partial(g)
    return out


def of_the_game(found: list[list[Throw]], n: int) -> list[int]:
    """Which stretches of play are the game's ends. One long before or after
    the rest and well short of an end is practice or another game, even with
    enough throws for an end. found: the labelled throws, [] for a short stretch."""
    real = [i for i, throws in enumerate(found) if throws]

    def apart(i, before, after):
        return len(found[i]) < 0.75 * n and found[after][0].t - found[before][-1].t > BREAK

    while len(real) > 1 and apart(real[-1], real[-2], real[-1]):
        real.pop()
    while len(real) > 1 and apart(real[0], real[0], real[1]):
        real.pop(0)
    return real


def label_end(g, n: int, video, before: list[Throw]) -> list[Throw]:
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
        out.append(Throw(t=g[i].t, toward=g[i].toward, stone=stone, colour=lab.colour(i),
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


def partial(g) -> list[Throw]:
    """Practice, a partial end or the next draw: throws at least MIN_GAP apart,
    without an end or a stone number."""
    out: list[Throw] = []
    for c in g:
        if not out or c.t - out[-1].t >= MIN_GAP:
            out.append(Throw(t=c.t, toward=c.toward, flag=PARTIAL, evidence=c.evidence))
    return out
