import numpy as np
import pytest

from dcc_segmenter import shots as S
from dcc_segmenter.model import Throw

cv2 = pytest.importorskip("cv2")
TO = "to_scoreboard_end"


def stone(x, y, colour="red"):
    return S.Stone(x, y, colour)


def test_draw_adds_the_thrown_stone():
    r = S.compare([stone(1, 1), stone(0, 5, "yellow")], [stone(0, 5.1, "yellow"), stone(1, 1), stone(-2, 3)], "red")
    assert r == {"was": [1, 0, None], "gone": [], "thrown": 2, "sure": True, "extra": 0}


def test_takeout_of_the_other_team():
    r = S.compare([stone(0, 0, "yellow")], [stone(0.2, 0.3)], "red")
    assert r["gone"] == [0] and r["thrown"] == 0 and r["sure"]


def test_moved_stone_is_followed():
    r = S.compare([stone(0, 0, "yellow"), stone(3, 3, "yellow")], [stone(3, 3, "yellow"), stone(-4, -4, "yellow")], "red")
    assert r["was"] == [1, 0] and r["thrown"] is None and r["sure"]        # the thrown stone went through


def test_same_colour_moves_are_not_certain():
    # nudged own stone, thrown stone stays too: the count says one is new
    r = S.compare([stone(0, 0)], [stone(0, -2), stone(0, 1.5)], "red")
    assert sorted(x is None for x in r["was"]) == [False, True] and r["thrown"] is not None and not r["sure"]
    # one before, one after, far apart: more likely replaced than moved
    r = S.compare([stone(0, 0)], [stone(5, 5)], "red")
    assert r["thrown"] == 0 and r["gone"] == [0] and not r["sure"]


def test_stone_nobody_threw_is_not_certain():
    r = S.compare([], [stone(0, 0, "yellow")], "red")
    assert r["thrown"] is None and not r["sure"]


def test_wrong_colour_in_the_throw_list_is_noticed():
    r = S.explain([stone(2, 2)], [stone(2, 2), stone(0, 0, "yellow")], "red")
    assert (r["colour"], r["listed"], r["thrown"], r["sure"]) == ("yellow", "red", 1, True)
    r = S.explain([], [stone(0, 0), stone(3, 3, "yellow")], "red")          # one of each: keep the list's
    assert r["colour"] == "red" and r["extra"] == 1 and not r["sure"]


def test_only_stones_between_the_lines_are_in_play():
    assert S.in_play(0, -6.3, 19) and not S.in_play(0, -6.6, 19)
    assert not S.in_play(0, 18.8, 19) and not S.in_play(7.3, 0, 19)


def picture(stones=()):
    """A 192x356 overhead with a house, a hog line and stones (px)."""
    rng = np.random.default_rng(len(stones))
    img = np.full((356, 192, 3), 205, np.uint8)
    cv2.circle(img, (96, 90), 86, (170, 60, 50), -1)
    cv2.circle(img, (96, 90), 57, (215, 215, 215), -1)
    img[348:354] = (70, 60, 200)
    for x, y, bgr in stones:
        cv2.circle(img, (x, y), 7, (75, 75, 75), -1)
        cv2.circle(img, (x, y), 4, bgr, -1)
    return np.clip(img.astype(int) + rng.integers(-2, 3, img.shape), 0, 255).astype(np.uint8)


RED, YELLOW = (45, 45, 190), (30, 200, 225)


def test_house_hog_line_and_stones_are_found():
    bare = picture()
    house = S.find_house(bare)
    assert abs(house.x - 96) < 3 and abs(house.y - 90) < 3 and abs(house.r - 86) < 3
    assert abs(S.find_hog(bare) - 348) <= 1
    frames = np.stack([picture([(100, 220, RED), (60, 100, YELLOW)])] * 11)
    spots = S.find_spots(frames, bare, house)
    assert sorted((round(s.x), round(s.y), s.colour) for s in spots) == [(60, 100, "yellow"), (100, 220, "red")]
    assert all(S.is_stone(s) for s in spots)


def test_result_is_tied_to_the_neighbouring_throws():
    t = [Throw(t=10.0 * i, toward=TO, end=1 + i // 3, stone=i % 3 + 1, colour="red") for i in range(6)]
    k = S.key(t, 1)
    t[4].t = 41.0                                 # another end: no effect
    assert S.key(t, 1) == k
    t[2].t = 21.0
    assert S.key(t, 1) != k
