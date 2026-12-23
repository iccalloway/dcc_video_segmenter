"""Layer 5: evidence -> throws, ends, stone numbers and colours.

    ends.py        direction of play over time, and where ends start and stop
    candidates.py  possible throws, each with the evidence for it
    terms.py       what makes a labelling more or less likely, as costs
    solver.py      the cheapest labelling of one end (exact, top-K)
    game.py        puts them together for a whole game

See docs/architecture.md.
"""
from .game import infer

__all__ = ["infer"]
