"""The score of each end, from the cards on the scoreboard at the end of the game.

A card's place is the team's new total and its number is the end. Ends that
aren't on it can be estimated from where the stones lie after the last throw."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..features.scoreboard import PLACE

SEEN = 6            # samples a card must be read in
HOUSE = 6.48        # ft from the middle at which a stone still touches the house


@dataclass
class Score:
    end: int
    colour: str | None               # the team that scored; None: a blank end
    points: int


@dataclass
class Card:
    colour: str
    total: int
    end: int
    seen: int                        # samples it was read in


def cards(track) -> list[Card]:
    out = []
    for (colour, total), read in zip(PLACE, track.values.T):
        number, count = np.unique(read[read > 0], return_counts=True)
        if len(number) and count.max() >= SEEN:
            out.append(Card(colour, total, int(number[count.argmax()]), int(count.max())))
    return out


def end_scores(up: list[Card], ends: int) -> list[Score]:
    """Scores of the ends that are on the board, from end 1. ends: how many were
    played; the last one is often never put up, so it may be missing."""
    best: dict[int, Card] = {}
    for c in up:
        if c.end <= ends and (c.end not in best or c.seen > best[c.end].seen):
            best[c.end] = c
    # a team's total only goes up: of two cards that contradict that, the one seen less was misread
    while clash := [min(a, b, key=lambda c: c.seen) for a in best.values() for b in best.values()
                    if a.colour == b.colour and a.end < b.end and a.total >= b.total]:
        del best[min(clash, key=lambda c: c.seen).end]
    out, total = [], {"red": 0, "yellow": 0}
    for end in range(1, max(best, default=0) + 1):
        c = best.get(end)
        out.append(Score(end, c.colour, c.total - total[c.colour]) if c else Score(end, None, 0))
        if c:
            total[c.colour] = c.total
    return out


def from_stones(stones: list[dict], end: int) -> Score | None:
    """The score by the stones (x, y in feet from the middle, colour) left after the
    last throw. None if there are none at all: then they were likely cleared already."""
    if not stones:
        return None
    near = sorted((float(np.hypot(s["x"], s["y"])), s["colour"]) for s in stones)
    near = [colour for d, colour in near if d <= HOUSE]
    if not near:
        return Score(end, None, 0)
    return Score(end, near[0], next((i for i, c in enumerate(near) if c != near[0]), len(near)))
