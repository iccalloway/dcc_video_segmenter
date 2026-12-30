import numpy as np

from dcc_segmenter.infer.candidates import Candidate
from dcc_segmenter.infer.ends import occ_segments
from dcc_segmenter.infer.game import end_check, of_the_game
from dcc_segmenter.infer.solver import MIN_GAP, OTHER, margin, solve
from dcc_segmenter.infer.terms import TERMS
from dcc_segmenter.model import Slide, Throw


def end(colours, votes=6, gap=45.0, **kw):
    """Candidates `gap` seconds apart; colour None: no stone seen."""
    return [cand(100 + gap * i, c, votes, **kw) for i, c in enumerate(colours)]


def cand(t, colour, votes=6, arrival=1.0, power=0.12, slide=True):
    return Candidate(t=t, toward="to_window_end", arrival=arrival, lag=5.0, agrees=True, power=power,
                     votes_yellow=votes if colour == "yellow" else 0, votes_red=votes if colour == "red" else 0,
                     slide=Slide(t - 2.5, t, "to_window_end", "slide") if slide else None)


def test_full_end_alternates():
    labs = solve(end(["yellow", "red"] * 5), 10, TERMS)
    assert labs[0].first == "yellow" and list(labs[0].stones.values()) == list(range(1, 11))
    assert labs[0].cost == 0 and margin(labs) > 0.5


def test_missed_throw_is_skipped():
    # red, (missed yellow), red, yellow, ...: the second throw is stone 3
    lab = solve(end(["red", "red", "yellow", "red", "yellow", "red", "yellow", "red"]), 10, TERMS)[0]
    assert lab.first == "red" and list(lab.stones.values()) == [1, 3, 4, 5, 6, 7, 8, 9]


def test_single_misread_does_not_shift_numbering():
    cols = ["yellow", "red"] * 8
    cols[5] = "yellow"                      # one wrong reading
    lab = solve(end(cols), 16, TERMS)[0]
    assert lab.first == "yellow" and list(lab.stones.values()) == list(range(1, 17))
    assert lab.costs[5]["colour_reading"] == 1.0


def test_placed_stones_decide_unseen_first_throw():
    # doubles: the first throw found is red, the placed stones say yellow went first
    cands = end([OTHER["yellow"], "yellow"] * 4 + ["red"])
    assert solve(cands, 10, TERMS)[0].stones[0] == 1
    lab = solve(cands, 10, TERMS, {"red": 1.5})[0]
    assert lab.first == "yellow" and list(lab.stones.values()) == list(range(2, 11))


def test_walk_past_is_left_out_and_the_real_throw_kept():
    # a walk before the end, then 16 throws, one with a shaky colour reading
    cols = ["red", "yellow"] * 8
    lab = solve([cand(40, None, arrival=0.48, power=0.06)] + end(cols), 16, TERMS)[0]
    assert 0 not in lab.stones and list(lab.stones.values()) == list(range(1, 17))
    assert lab.first == "red"


def test_glimpse_of_a_stone_loses_to_a_clear_one():
    # a stone arriving from the other end shows in 3 frames before the real first throw
    cands = [cand(40, "yellow", votes=3, arrival=0.36)] + end(["yellow", "red"] * 5)
    lab = solve(cands, 10, TERMS)[0]
    assert 0 not in lab.stones and len(lab.stones) == 10


def test_strong_throw_with_no_stone_seen_is_kept():
    cols = ["yellow", "red"] * 5
    cols[4] = None
    lab = solve(end(cols), 10, TERMS)[0]
    assert len(lab.stones) == 10 and lab.costs[4]["throw_support"] > 0


def test_throws_are_not_closer_than_min_gap():
    # sweepers set off a second burst shortly after each throw
    cands = sorted(end(["yellow", "red"] * 5) + [cand(100 + 45 * i + 12, None) for i in range(10)],
                   key=lambda c: c.t)
    lab = solve(cands, 10, TERMS)[0]
    ts = [cands[i].t for i in lab.stones]
    assert len(ts) == 10 and min(np.diff(ts)) >= MIN_GAP and all(cands[i].seen for i in lab.stones)
    assert lab.cost == 0


def test_top_labellings_are_sorted_distinct_and_hold_both_first_colours():
    labs = solve(end(["yellow", "red"] * 5), 10, TERMS, k=4)
    assert len(labs) == 4 and [x.cost for x in labs] == sorted(x.cost for x in labs)
    assert len({(x.first, tuple(x.stones.items())) for x in labs}) == 4
    assert {x.first for x in labs} == {"yellow", "red"}


def test_dp_matches_brute_force():
    from itertools import combinations
    rng = np.random.default_rng(0)
    for _ in range(20):
        cands = [cand(t, rng.choice(["yellow", "red", None]), int(rng.integers(1, 6)),
                      float(rng.uniform(.2, 1.2)), float(rng.uniform(.03, .15)))
                 for t in np.cumsum(rng.uniform(10, 60, 5))]
        n, best = 4, float("inf")
        miss, short = (sum(t.missing(last=x) for t in TERMS) for x in (False, True))
        for k in range(n + 1):
            for idx in combinations(range(5), k):
                ts = [cands[i].t for i in idx]
                if any(b - a < MIN_GAP for a, b in zip(ts, ts[1:])):
                    continue
                skip = sum(t.skip(c) for t in TERMS for i, c in enumerate(cands)
                           if i not in idx and all(abs(c.t - x) >= MIN_GAP for x in ts))
                for stones in combinations(range(1, n + 1), k):
                    last = stones[-1] if stones else 0
                    base = skip + miss * (last - k) + short * (n - last)
                    for first in OTHER:
                        best = min(best, base + sum(
                            t.accept(cands[i], s, first if s % 2 else OTHER[first])
                            for t in TERMS for i, s in zip(idx, stones)))
        assert abs(solve(cands, n, TERMS)[0].cost - best) < 1e-9


def test_end_check_text():
    assert end_check(list(range(1, 17)), 16) == ""
    assert end_check([1, 3], 4, "team colour uncertain") == ("stone 2 not detected (no clip); last 1 stone(s) of the end not found; "
                                         "team colour uncertain")


def test_house_clears_make_ends():
    # scoreboard house fills then clears at 600 s; window house fills then clears at 1200 s
    t = np.arange(0, 1500, 5.0)
    blue = np.where((t > 100) & (t < 600), np.minimum((t - 100) // 100 + 1, 4), 0)
    red = np.where((t > 700) & (t < 1200), np.minimum((t - 700) // 100 + 1, 4), 0)
    segs = occ_segments(np.column_stack([t, blue, red]))
    assert [s[0] for s in segs] == [1, -1]
    assert abs(segs[0][2] - 600) <= 10 and abs(segs[1][2] - 1200) <= 10


def test_stone_moved_without_a_slide_is_not_a_throw():
    """Stones cleared off the ice before the first end look like a throw."""
    walk = cand(0, "red", votes=7, slide=False)
    lab = solve([walk] + end(["red", "yellow"] * 8), 16, TERMS)[0]
    assert 0 not in lab.stones and len(lab.stones) == 16


def test_practice_long_after_the_game_is_not_an_end():
    def stretch(minute, n):
        return [Throw(t=60 * minute + 50 * i, toward="to_window_end") for i in range(n)]
    game = [stretch(12, 14), stretch(29, 15), stretch(45, 16)]
    assert of_the_game([[], *game, [], stretch(85, 9)], 16) == [1, 2, 3]    # someone practising
    assert of_the_game([stretch(-30, 9), *game], 16) == [1, 2, 3]           # the end of the draw before
    assert of_the_game([*game, stretch(60, 9)], 16) == [0, 1, 2, 3]         # a last end that wasn't played out
    assert of_the_game([*game, stretch(85, 16)], 16) == [0, 1, 2, 3]        # an end in between wasn't found
