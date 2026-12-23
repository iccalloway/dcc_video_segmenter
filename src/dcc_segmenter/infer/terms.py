"""What makes a labelling of an end more or less likely, as costs.

A term prices three things (0 = says nothing): taking a candidate as a given
stone and colour, leaving a candidate out, and a stone nobody was seen
throwing. The unit is one clear-cut colour reading contradicted.

Rules that can't be broken aren't terms: colours alternating, stones counting
up to at most 16 or 10, and the least time between throws are built into the
solver's search.
"""
from __future__ import annotations

from .candidates import Candidate


class Term:
    name: str = ""
    weight: float = 1.0
    flag_at: float = float("inf")      # weighted cost from which a throw is flagged

    def accept(self, c: Candidate, stone: int, colour: str) -> float:
        return 0.0

    def skip(self, c: Candidate) -> float:
        return 0.0

    def missing(self, last: bool = False) -> float:
        """last: after the end's last throw that was seen."""
        return 0.0

    def flag(self, c: Candidate) -> str:
        return ""


class ColourReading(Term):
    """The colour read from the delivered stone disagrees."""
    name = "colour_reading"
    flag_at = 0.5

    def accept(self, c, stone, colour):
        return c.certainty if c.seen and c.seen != colour else 0.0

    def flag(self, c):
        return f"stone looked {c.seen}"


class ThrowSupport(Term):
    """Was it a throw at all? The best sign is the delivered stone itself,
    seen sliding away from the thrower: on the checked games, in 147 of 149
    detected throws and in none of the 5 other candidates that could have
    been one. Without it, a burst as strong as an ordinary delivery's, with
    ordinary arrival at the far house, can still fill a gap in the end; a
    weaker one can't. A glimpse counts for less than a stone followed over
    several frames: it can be a stray blob, or a stone arriving from the
    other end."""
    name = "throw_support"
    flag_at = 0.25
    UNSEEN_STRONG, UNSEEN_WEAK, SEEN_SKIPPED = 0.3, 1.0, 1.0
    POWER, ARRIVAL = 0.08, 0.55        # 10th percentile of checked throws
    CLEAR = 5                          # frames showing the stone that settle it

    def sight(self, c):
        return min(1.0, (c.votes_yellow + c.votes_red) / self.CLEAR)

    def accept(self, c, stone, colour):
        strong = c.power >= self.POWER and c.arrival >= self.ARRIVAL
        return (1 - self.sight(c)) * (self.UNSEEN_STRONG if strong else self.UNSEEN_WEAK)

    def skip(self, c):
        return self.SEEN_SKIPPED * self.sight(c)

    def flag(self, c):
        return "stone barely seen in the delivery" if c.votes_yellow + c.votes_red else "no stone seen in the delivery"


class SlideSeen(Term):
    """The thrower slides out from the hack, seen from above. Every labelled
    throw has a slide, so one without is most likely people moving stones."""
    name = "slide"
    NONE = 1.0
    flag_at = 0.5

    def accept(self, c, stone, colour):
        return 0.0 if c.slide else self.NONE

    def flag(self, c):
        return "no slide seen from above"


class StoneCount(Term):
    """An end has 16 throws (10 in doubles). Fewer were seen: some were
    missed, or the end was conceded."""
    name = "stone_count"
    MISSING, MISSING_LAST = 0.6, 0.5

    def missing(self, last=False):
        return self.MISSING_LAST if last else self.MISSING


TERMS = (ColourReading(), ThrowSupport(), SlideSeen(), StoneCount())

# cost of the colour the placed stones say shouldn't go first (doubles)
PLACED_STONES = 1.5
