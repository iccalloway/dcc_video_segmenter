import cv2
import numpy as np

from dcc_segmenter.features import scoreboard as B
from dcc_segmenter.features.base import FeatureTrack
from dcc_segmenter.infer.scores import cards, end_scores, from_stones

RED, YELLOW, GREY, WHITE = (45, 40, 175), (10, 190, 200), (150, 150, 150), (215, 215, 215)
X0, X1, CELL = 200, 440, 20


def number(img, n, x, y):
    cv2.putText(img, str(n), (x + (4 if n < 10 else 0), y + 19), cv2.FONT_HERSHEY_SIMPLEX, 0.55 if n < 10 else 0.4, (30, 30, 30), 2)


def picture(cards, person=None):
    """The board as the camera sees it. cards: {(colour, total): end}."""
    img = np.full((360, 557, 3), GREY, np.uint8)
    cv2.rectangle(img, (X0, 60), (X1 - 1, 83), RED, -1)
    cv2.rectangle(img, (X0, 84), (X1 - 1, 107), WHITE, -1)
    cv2.rectangle(img, (X0, 108), (X1 - 1, 131), YELLOW, -1)
    for k in range(12):
        number(img, k + 1, X0 + CELL * k, 84)
    for (colour, total), end in cards.items():
        x, y = X0 + CELL * (total - 1), 60 if colour == "red" else 108
        cv2.rectangle(img, (x + 1, y + 1), (x + CELL - 2, y + 22), WHITE, -1)
        number(img, end, x, y)
    if person:
        cv2.rectangle(img, (person, 40), (person + 70, 359), (60, 40, 35), -1)
    return img


def test_board_is_found_and_its_cards_read():
    last = {("yellow", 1): 1, ("red", 1): 2, ("yellow", 4): 3}      # cards on the edges of both bars
    seen = [picture({})] * 5 + [picture(last, person=220)] * 5 + [picture(last)] * 5
    board = B.find_board(seen)
    assert np.allclose([*board[:2], *board[2], *board[3]], [X0, X1, 60, 84, 108, 132], atol=2)
    examples = B.printed(np.median(seen, axis=0).astype(np.uint8), board)
    read = {(c, k): B.read_place(picture(last), board, c, k - 1, examples) for c, k in B.PLACE}
    assert {p: n for p, n in read.items() if n} == last
    assert B.read_place(picture(last, person=250), board, "yellow", 3, examples) == -1     # someone in front of it


def test_no_board():
    assert B.find_board([np.full((360, 557, 3), GREY, np.uint8)] * 3) is None


def track(cards, n=20):
    """cards: {(colour, total): (end, samples it was read in)}."""
    values = np.zeros((n, len(B.PLACE)))
    for p, (end, seen) in cards.items():
        values[:, B.PLACE.index(p)] = [end] * seen + [-1] * (n - seen)
    return FeatureTrack(np.arange(n) * 5.0, values, B.COLUMNS)


def scores(up, ends):
    return [(s.end, s.colour, s.points) for s in end_scores(cards(track(up)), ends)]


def test_scores_from_the_cards():
    # end 3 was blank; end 5 was the last and isn't up
    up = {("yellow", 1): (1, 20), ("red", 2): (2, 9), ("yellow", 4): (4, 15)}
    assert scores(up, 5) == [(1, "yellow", 1), (2, "red", 2), (3, None, 0), (4, "yellow", 3)]
    assert scores({}, 5) == []


def test_doubtful_cards_are_left_out():
    good = {("yellow", 1): (1, 20), ("yellow", 3): (2, 20)}
    want = [(1, "yellow", 1), (2, "yellow", 2)]
    assert scores({**good, ("red", 6): (2, 3)}, 4) == want           # glimpsed only
    assert scores({**good, ("red", 6): (8, 20)}, 4) == want          # there was no end 8
    assert scores({**good, ("yellow", 2): (3, 8)}, 4) == want        # a total can't go down


def test_score_from_the_stones():
    def at(*stones):
        s = from_stones([{"x": x, "y": 0.0, "colour": c} for x, c in stones], 7)
        return s and (s.colour, s.points)
    assert at((1.0, "red"), (-2.0, "red"), (3.0, "yellow"), (4.0, "red")) == ("red", 2)
    assert at((6.4, "yellow"), (7.0, "yellow")) == ("yellow", 1)     # the second doesn't touch the house
    assert at((9.0, "red")) == (None, 0)
    assert at() is None                                              # cleared before we looked
