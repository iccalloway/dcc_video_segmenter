"""The cheapest way to label one end's candidates.

A labelling picks some candidates as throws and gives each a stone number.
Colours follow from the number: they alternate, so the end's first colour
decides them all. Its cost adds up, over the terms (terms.py):

  accept   for each candidate taken as a stone
  skip     for each candidate left out, unless it's too close to an accepted
           throw to be a throw itself
  missing  for each stone of the end nobody was seen throwing (a little less
           after the last throw seen: ends are cut short, not started late)
  first    for the choice of first colour

The dynamic programme runs over (last accepted candidate, its stone number)
once per first colour, so it's exact. Keeping the last accepted candidate in
the state, rather than just the count, is what lets it enforce MIN_GAP. It
returns the K best labellings, for later terms that need to see a whole one.
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass, field

from .candidates import Candidate

OTHER = {"yellow": "red", "red": "yellow"}
MIN_GAP = 30.0        # s between two throws; the closest checked pair is 32.6 s apart


@dataclass
class Labelling:
    first: str                                # colour of stone 1
    stones: dict[int, int]                    # candidate index -> stone number
    cost: float
    costs: dict[int, dict[str, float]] = field(default_factory=dict)  # accepted: {term: cost}

    def colour(self, i: int) -> str:
        return self.first if self.stones[i] % 2 else OTHER[self.first]


def solve(cands: list[Candidate], n: int, terms, first_costs: dict[str, float] | None = None,
          k: int = 10) -> list[Labelling]:
    """The k cheapest labellings of an end of n stones, cheapest first.
    `cands` must be in time order. first_costs: {colour: cost of it going first}."""
    first_costs = first_costs or {}
    m = len(cands)
    skip = [sum(t.weight * t.skip(c) for t in terms) for c in cands]
    missing = sum(t.weight * t.missing() for t in terms)
    unthrown = sum(t.weight * t.missing(last=True) for t in terms)

    def skipped(i: int, j: int) -> float:
        """Cost of leaving out everything between accepted i and j (-1 / m: the ends)."""
        lo = cands[i].t + MIN_GAP if i >= 0 else float("-inf")
        hi = cands[j].t - MIN_GAP if j < m else float("inf")
        return sum(skip[x] for x in range(i + 1, j) if lo <= cands[x].t <= hi)

    between = {(i, j): skipped(i, j) for i in range(-1, m) for j in range(i + 1, m + 1)
               if i < 0 or j == m or cands[j].t - cands[i].t >= MIN_GAP}
    found: list[Labelling] = []
    for first in ("yellow", "red"):
        accept = {(i, s): {t.name: t.weight * t.accept(cands[i], s, first if s % 2 else OTHER[first])
                           for t in terms}
                  for i in range(m) for s in range(1, n + 1)}
        total = {key: sum(v.values()) for key, v in accept.items()}
        # best[i][s]: up to k (cost, path) with candidate i as stone s, the path a linked list
        best: list[dict[int, list]] = [{} for _ in range(m)]
        for i in range(m):
            for s in range(1, n + 1):
                opts = [(between[-1, i] + missing * (s - 1), None)]
                for p in range(i):
                    if (p, i) not in between:
                        continue
                    for sp, paths in best[p].items():
                        if sp < s:
                            step = between[p, i] + missing * (s - sp - 1)
                            opts += [(c + step, path) for c, path in paths]
                best[i][s] = [(c + total[i, s], (i, s, path))
                              for c, path in heapq.nsmallest(k, opts, key=lambda o: o[0])]
        start = first_costs.get(first, 0.0)
        ends = [(start + between[-1, m] + unthrown * n, None)]
        for i in range(m):
            for s, paths in best[i].items():
                ends += [(start + c + between[i, m] + unthrown * (n - s), path) for c, path in paths]
        for c, path in heapq.nsmallest(k, ends, key=lambda o: o[0]):
            stones = {}
            while path:
                i, s, path = path
                stones[i] = s
            stones = dict(sorted(stones.items()))
            found.append(Labelling(first, stones, c, {i: accept[i, s] for i, s in stones.items()}))
    found.sort(key=lambda x: x.cost)
    # keep the best of each first colour, so their costs can always be compared
    dearer = next(x for x in found if x.first != found[0].first)
    return found[:k] if dearer in found[:k] else found[:k - 1] + [dearer]


def rival(labellings: list[Labelling]) -> Labelling:
    """The best labelling with the other first colour."""
    return next(x for x in labellings if x.first != labellings[0].first)


def margin(labellings: list[Labelling]) -> float:
    """How much dearer the rival is: the certainty of who threw first."""
    return rival(labellings).cost - labellings[0].cost
