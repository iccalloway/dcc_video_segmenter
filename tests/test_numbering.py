import numpy as np

from dcc_segmenter.segment import occ_segments
from dcc_segmenter.teams import number_end


def reads(colours, w=1.0):
    return [{"lit": c, "lit_w": w if c else 0.0} for c in colours]


def test_full_end_alternates():
    first, stones, margin = number_end(reads(["yellow", "red"] * 5), 10)
    assert first == "yellow" and stones == list(range(1, 11)) and margin > 0


def test_missed_throw_is_skipped():
    # red, (missed yellow), red, yellow, ... : the second throw is stone 3
    first, stones, _ = number_end(reads(["red", "red", "yellow", "red", "yellow", "red", "yellow", "red"]), 10)
    assert first == "red"
    assert stones == [1, 3, 4, 5, 6, 7, 8, 9]


def test_single_misread_does_not_shift_numbering():
    cols = ["yellow", "red"] * 8
    cols[5] = "yellow"                      # one wrong reading
    first, stones, _ = number_end(reads(cols), 16)
    assert first == "yellow" and stones == list(range(1, 17))


def test_prior_decides_unseen_first_stone():
    # doubles: first detected throw is red, guard says yellow threw first
    cols = ["red", "yellow", "red", "yellow", "red", "yellow", "red", "yellow", "red"]
    first, stones, _ = number_end(reads(cols, w=0.3), 10, prior="yellow")
    assert first == "yellow" and stones[0] == 2


def test_house_clears_make_ends():
    # scoreboard house fills then clears at 600 s; window house fills then clears at 1200 s
    t = np.arange(0, 1500, 5.0)
    blue = np.where((t > 100) & (t < 600), np.minimum((t - 100) // 100 + 1, 4), 0)
    red = np.where((t > 700) & (t < 1200), np.minimum((t - 700) // 100 + 1, 4), 0)
    segs = occ_segments(np.column_stack([t, blue, red]))
    assert [s[0] for s in segs] == [1, -1]
    assert abs(segs[0][2] - 600) <= 10 and abs(segs[1][2] - 1200) <= 10
