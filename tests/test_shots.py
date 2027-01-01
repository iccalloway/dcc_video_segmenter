import numpy as np
import pytest

from dcc_segmenter import shot_paths as P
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


def test_stone_left_touching_the_hog_line_is_in_play():
    house, spot = S.House(96, 90, 87), S.Spot(96, 90 + 18.7 * 87 / 6, [0], "red", [])
    assert S._stones([spot], house, 19) == [] and len(S._stones([spot], house, 19, [spot])) == 1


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


def test_nothing_is_in_play_before_the_first_throw():
    bare = picture()
    house = S.find_house(bare)
    two = np.stack([picture([(100, 220, RED), (60, 100, YELLOW)])] * 30)
    assert [len(x) for x in S.before_after(two, bare, house, 18, first=True)] == [0, 2]
    assert [len(x) for x in S.before_after(two, bare, house, 18)] == [2, 2]


def test_more_stones_than_thrown_are_kept_and_reported(monkeypatch, tmp_path):
    monkeypatch.setattr(S, "_sheet_picture", lambda *a: picture())
    monkeypatch.setattr(S, "duration", lambda clip: 30.0)
    monkeypatch.setattr(S, "overhead", lambda clip, house, start, length, fps=1:
                        np.stack([picture([(100, 220, RED), (60, 100, YELLOW)])] * 30 * fps))
    t = [Throw(t=60.0 * n, toward=TO, end=1, stone=n, colour="red", clip=f"{n}.mp4") for n in range(1, 17)]
    r = S.analyse(tmp_path, t, 1)                 # stone 2: one was thrown, two are there
    assert len(r["before"]) == 2 and r["too_many"]
    r = S.analyse(tmp_path, t, 5)
    assert not r["too_many"] and r["thrown_to"]["short"] and r["gone_to"] == []


def test_most_stones_before_a_throw():
    fours = [Throw(t=0, toward=TO, stone=n) for n in range(1, 17)]
    assert [S.most_before(fours, i) for i in (0, 1, 15)] == [0, 1, 15]
    doubles = [Throw(t=0, toward=TO, stone=n) for n in range(1, 11)] + [Throw(t=0, toward=TO)]
    assert [S.most_before(doubles, i) for i in (0, 9, 10)] == [2, 11, None]         # two are placed first


def test_empty_sheet_needs_clips_of_an_empty_house(monkeypatch):
    seen = []

    def overhead(clip, house, start, length, fps=1):
        seen.append((clip, start))
        return np.stack([picture()])
    monkeypatch.setattr(S, "overhead", overhead)
    monkeypatch.setattr(S, "duration", lambda clip: 30.0)
    house, other = S.TARGET_HOUSE[TO], "to_window_end"
    with pytest.raises(ValueError, match="both directions"):
        S.bare_sheet([(f"a{i}", TO) for i in range(16)], house, ["a0"])           # this house is never empty
    S.bare_sheet([(f"a{i}", TO) for i in range(16)] + [(f"b{i}", other) for i in range(8)], house, ["a0"])
    assert ("a0", 0) in seen and ("b3", 26.0) in seen and not any(c == "a5" for c, _ in seen)


def test_person_who_walks_off_is_not_a_stone():
    bare = picture()
    house = S.find_house(bare)
    stays, leaves = (100, 220, RED), (60, 100, RED)
    head = np.stack([picture([stays, leaves])] * 6 + [picture([stays])] * 5)
    before = S.before_after(np.concatenate([head, np.stack([picture([stays])] * 20)]), bare, house, 18)[0]
    assert len(before) == 1 and before[0].y > 6           # the ice is empty where the other one was


def clip(paths, n=200):
    """A clip at 10 frames a second. paths: functions from the frame to (x, y, bgr) or None."""
    return np.stack([picture([(int(round(p[0])), int(round(p[1])), p[2]) for f in paths if (p := f(i))]) for i in range(n)])


def test_exits_are_followed():
    bare = picture()
    house = S.find_house(bare)
    hog = house.feet(0, 348)[1]
    through = clip([lambda i: (110, 340 - 5 * (i - 100), YELLOW) if 100 <= i < 166 else None])
    r = P.follow(through, bare, house, hog, [], [], "yellow", None, {})
    out = r["thrown_to"]
    seen = r["moves"][0]["points"]
    assert r["moves"][0]["stone"] is None and seen[0]["y"] > 14 and np.ptp([p["x"] for p in seen]) < 0.2       # straight from the hog line
    assert {round(b["t"] - a["t"], 1) for a, b in zip(seen, seen[1:])} <= {0.4, 0.5, 0.6}
    assert out["y"] < -5 and abs(out["x"] - house.feet(110, 0)[0]) < 0.5 and out["dy"] < -0.9 and not out.get("short")
    assert out["over"] == "back"
    # a red stone at (100, 220) is hit and leaves to the right; the yellow one stays where it hit
    hit = clip([lambda i: (100, 340 - 5 * min(i - 100, 21), YELLOW) if i >= 100 else None,
                lambda i: (100, 220, RED) if i < 121 else (100 + 4 * (i - 121), 220 - 2 * (i - 121), RED) if i < 141 else None])
    lay = S.Stone(*house.feet(100, 220), "red")
    stop = S.Stone(*house.feet(100, 235), "yellow")
    r = P.follow(hit, bare, house, hog, [lay], [0], "yellow", stop, {})
    gone = r["gone_to"][0]
    assert r["thrown_to"] is None and gone["x"] > 5.5 and gone["dx"] > 0.7 and gone["dy"] < -0.2
    touch = [(m["stone"], p) for m in r["moves"] for p in m["points"] if "hit" in p]
    assert len(touch) == 1 and touch[0][0] is None and touch[0][1]["hit"] == 0 and abs(touch[0][1]["t"] - 12.1) < 0.4
    assert abs(np.hypot(touch[0][1]["x"] - lay.x, touch[0][1]["y"] - lay.y) - 2 * S.STONE_FT) < 0.05


def test_line_a_stone_goes_out_over():
    assert P._over((7.2, 1), (0.9, -0.4), 18) == "side" and P._over((-6.8, 1), (-0.9, -0.4), 18) == "side"
    assert P._over((-2, -6.6), (-0.3, -0.95), 18) == "back" and P._over((1, 17.8), (0, 1), 18) == "hog"
    assert P._over((7.1, -6.5), (0.1, -1), 18) == "side"           # past both: it was past the side line long before
    assert P._over((5, -5.8), (0.1, -1), 18) == "back"             # lost just before it got there


@pytest.mark.parametrize("y", [350, 354])         # whole, or cut off by the picture's edge
def test_stone_out_of_play_is_found_where_it_lies(y):
    bare = picture()
    house = S.find_house(bare)
    hog = house.feet(0, S.find_hog(bare))[1]
    frames = clip([lambda i: (100, y, YELLOW) if 20 <= i < 50 else (100, y - 6 * (i - 49), YELLOW) if 50 <= i < 70 else None], 80)
    x, lay = S.lying_out(frames, bare, house, "yellow", [], hog)
    assert np.hypot(x - house.feet(100, y)[0], lay - house.feet(100, y)[1]) < 0.3
    assert S.lying_out(frames, bare, house, "red", [], hog) is None
    assert S.lying_out(clip([lambda i: (100, y - 4 * i, YELLOW)], 80), bare, house, "yellow", [], hog) is None      # it didn't stop
    assert S.lying_out(clip([lambda i: (100, y - 20, YELLOW)], 80), bare, house, "yellow", [], hog) is None         # in play


def test_burned_stone_ends_where_it_was_touched():
    bare = picture()
    house = S.find_house(bare)
    hog = house.feet(0, 348)[1]
    def swept(slows, reach):
        """A stone slides out with a broom beside it from frame 153 on, and may slow down there."""
        y = lambda i: 340 - 5 * min(i - 100, 53) - slows * max(0, i - 153)
        out = clip([lambda i: (110, y(i), YELLOW) if 100 <= i and y(i) > 8 else None])
        for i in range(153, 200):
            if y(i) > 8:
                cv2.line(out[i], (110 + reach, int(y(i)) - 8), (165, int(y(i)) - 20), (40, 40, 40), 3)
        return P.follow(out, bare, house, hog, [], [], "yellow", None, {})
    r = swept(1.5, 2)
    touched = house.feet(110, 340 - 5 * 53)
    assert r["thrown_to"]["burned"] and abs(r["thrown_to"]["y"] - touched[1]) < 0.7
    assert min(p["y"] for p in r["moves"][0]["points"]) >= r["thrown_to"]["y"]
    out = swept(5, 2)["thrown_to"]                # a skip sweeps it out: it carries on as it did
    assert "burned" not in out and out["over"] == "back"
    assert "burned" not in swept(5, 30)["thrown_to"]


def test_someone_in_red_is_not_followed():
    bare = picture()
    house = S.find_house(bare)
    frames = clip([lambda i: (60, 340 - 5 * (i - 100), RED) if 100 <= i < 160 else None])
    for i in range(100, 160):
        cv2.circle(frames[i], (140, 340 - 5 * (i - 100)), 16, (40, 30, 190), -1)
    walks, slides = P.Track("red", list(range(100, 160)), [house.feet(140, 340 - 5 * k) for k in range(60)]), \
        P.Track("red", list(range(100, 160)), [house.feet(60, 340 - 5 * k) for k in range(60)])
    assert P.not_clothes([walks, slides], frames, bare, house) == [slides]


def test_graze_that_moves_nothing_is_a_hit():
    way = P.Track("yellow", list(range(200, 240)), [(1.3, 17 - 0.4 * k) for k in range(40)])
    def hits(x, track=way):
        m = P.Move(None, track, 199, None)
        P._grazes([m], [S.Stone(x, 10, "red")])
        return m.hits
    (t, at, which), = hits(0.42)
    assert which == 0 and abs(t - 217.5) < 1 and abs(np.hypot(at[0] - 0.42, at[1] - 10) - 2 * S.STONE_FT) < 0.01
    assert hits(0.2) == []                        # it passed just beside it
    gap = P.Track("yellow", way.t[:8] + way.t[28:], way.p[:8] + way.p[28:])
    assert hits(0.42, gap) == []                  # nobody saw how close it came
    stops = P.Track("yellow", list(range(200, 300)), [(1.3, max(10.0, 17 - 0.4 * k) - 0.05 * (k == 90)) for k in range(100)])
    (t, _, _), = hits(0.42, stops)
    assert abs(t - 217) < 2                       # it stopped against it: when it came, not some time later


def test_stone_lost_until_it_hits_another_is_followed_on():
    a = P.Track("yellow", list(range(200, 212)), [(1.3, 11 - 0.3 * k) for k in range(12)])
    b = P.Track("yellow", list(range(224, 250)), [(1.4 + 0.1 * k, 4 - 0.18 * k) for k in range(26)])
    red = S.Stone(0.65, 2.7, "red")
    assert P._follow(a, [a, b], 18, [red]).t[-1] == 249
    assert P._follow(a, [a, b], 18, []).t[-1] == 211


def test_stone_cut_off_at_the_back_line_is_found():
    bare = picture()
    house = S.find_house(bare)
    y = int(house.y - house.r) - 4                # its front edge is just over the line
    def shot(*stones):                            # pictures that end just behind the line
        cut = int(house.y - house.r) - 3
        return np.stack([picture(stones)[cut:]] * 6), S.House(house.x, house.y - cut, house.r), bare[cut:]
    f, h, b = shot((90, y, RED))
    at = S.on_back_line(f, f, b, h, [])
    assert at and abs(at[0] - house.feet(90, 0)[0]) < 0.2 and -6.6 < at[1] < -6
    assert S.on_back_line(f, shot()[0], b, h, []) is None         # not there any more
    assert S.on_back_line(f, shot((100, y, RED))[0], b, h, []) is None             # or somewhere else
    coat = b.copy()
    cv2.rectangle(coat, (70, 0), (112, 30), (40, 20, 90), -1)
    assert S.on_back_line(f, np.stack([coat] * 6), b, h, [])      # someone stands over it
    shoe = b.copy()
    cv2.ellipse(shoe, (90, 2), (3, 12), 20, 0, 360, (30, 30, 30), -1)
    assert S.on_back_line(np.stack([shoe] * 6), np.stack([shoe] * 6), b, h, []) is None


def test_strays_are_left_out():
    rng = np.random.default_rng(1)
    y = np.linspace(17, 2, 60)
    curl = np.stack([1 + 0.008 * (17 - y) ** 2, y], axis=1)
    seen = curl + rng.normal(0, 0.1, curl.shape)
    seen[20:24, 0] += 1.2                         # a broom beside it
    assert np.nonzero(P._strays(seen, None, curl[-1]))[0].tolist() == [20, 21, 22, 23]


def test_who_hit_whom():
    # the thrown stone hits stone 0, which goes on to hit stone 1; stone 2 isn't in the way
    line = lambda a, b, t0, t1: ([*range(t0, t1 + 1)], [tuple(p) for p in np.linspace(a, b, t1 - t0 + 1)])
    before = [S.Stone(0, 6, "red"), S.Stone(0, 1, "red"), S.Stone(3, 3, "yellow")]
    moves = [P.Move(None, P.Track("yellow", *line((0, 17), (0, 7), 100, 120)), 99, None),
             P.Move(1, P.Track("red", *line((0, 1), (0, -5), 129, 150)), 129, None),
             P.Move(0, P.Track("red", *line((0, 6), (0, 2), 120, 130)), 120, None)]
    P._collisions(moves, before)
    assert [[h[2] for h in m.hits] for m in moves] == [[0], [], [1]]
    assert abs(moves[2].hits[0][1][1] - 1.95) < 0.05


def test_touching_stones_pass_a_hit_on():
    line = lambda a, b, t0, t1: ([*range(t0, t1 + 1)], [tuple(p) for p in np.linspace(a, b, t1 - t0 + 1)])
    before = [S.Stone(0.9, 1.9, "yellow"), S.Stone(0.4, 2.9, "yellow")]
    moves = [P.Move(0, P.Track("yellow", *line((0.9, 1.9), (5, -6), 120, 140)), 120, None),
             P.Move(1, P.Track("yellow", *line((0.4, 2.9), (-0.7, 1.7), 120, 140)), 120, None),
             P.Move(None, P.Track("red", *line((0.1, 14), (0.1, 3.7), 100, 120)), 99, None)]
    P._collisions(moves, before)
    assert [[h[2] for h in m.hits] for m in moves] == [[], [0], [1]]


def test_thrown_stone_that_hits_a_guard_on_the_hog_line():
    # a red guard at the hog line goes to the house; the red stone that hit it stays, and wasn't seen
    bare = picture()
    house = S.find_house(bare)
    hog = house.feet(0, 348)[1]
    frames = clip([lambda i: (100, 338 - 4 * max(0, min(i - 100, 60)), RED),
                   lambda i: (40, 338 - 6 * (i - 165), RED) if i >= 165 else None])        # and later, someone in red walks by
    lay, end, stop = (S.Stone(*house.feet(100, y), "red") for y in (338, 98, 345))
    r = P.follow(frames, bare, house, hog, [lay], [], "red", stop, {0: end})
    came = next(m for m in r["moves"] if m["stone"] is None)["points"]
    assert len(came) == 1 and came[0]["hit"] == 0 and abs(came[0]["y"] - lay.y - 2 * S.STONE_FT) < 0.1
    # lost on its way, it still leads to the place ahead of it, so that's not where the thrown one went
    near = {"was": [None, 0], "gone": [], "thrown": 0, "sure": False, "extra": 0, "colour": "red"}
    seen = {0: [((-2.9, 5.0), (-0.05, -0.15))], None: []}
    out = S.retrace(near, [S.Stone(0.2, 17.4, "red")], [S.Stone(-3.9, 2.3, "red"), S.Stone(1.3, 17.7, "red")], seen)
    assert out["was"] == [0, None] and out["thrown"] == 1 and out["sure"]


def test_slow_stone_that_curls_a_lot_is_the_thrown_one():
    y = np.linspace(17.8, 13, 50)
    t = P.Track("yellow", list(range(200, 250)), [(-1.7 + (17.8 - v) * 0.35, v) for v in y])
    assert P._incoming([t], "yellow", 18, []) is None
    assert P._incoming([t], "yellow", 18, [], S.Stone(0, 13, "yellow")) is t


def test_someone_walking_past_a_stone_that_stopped_is_not_the_thrown_one():
    y = np.linspace(14.8, 11.1, 9)
    t = P.Track("red", list(range(289, 298)), [(-5.7, v) for v in y])
    assert P._incoming([t], "red", 18.4, []) is t
    assert P._incoming([t], "red", 18.4, [], S.Stone(0.6, 17.9, "red")) is None      # it lay near the hog line
    late = P.Track("red", [f + 120 for f in t.t], t.p)
    assert P._incoming([late], "red", 18.4, []) is None


def test_stone_that_got_to_its_place_comes_before_a_sweeper():
    down = lambda x, a, b, n: P.Track("red", list(range(150, 150 + n)), [(x, v) for v in np.linspace(a, b, n)])
    sweeper, thrown = down(1.1, 17.9, 2.7, 30), down(-1, 11.3, -2.3, 29)       # the stone is only made out later on
    assert P._incoming([sweeper, thrown], "red", 18, [], stone(0.2, -3)) is thrown
    assert P._incoming([sweeper, thrown], "red", 18, []) is sweeper


def test_stone_that_turns_at_a_guard_right_after_the_hog_line_is_the_thrown_one():
    way = [(2 + 0.01 * i, 18.6 - 0.45 * i) for i in range(9)] + [(2.1 - 0.2 * i, 14.7 - 0.27 * i) for i in range(1, 21)]
    thrown = P.Track("red", list(range(129, 129 + len(way))), way)
    sweeper = P.Track("red", list(range(137, 154, 3)), [(5 - 0.08 * i, 16.1 - 0.78 * i) for i in range(6)])
    assert P._incoming([sweeper, thrown], "red", 18.65, [], stone(-1.9, 9.2)) is thrown
    assert P._incoming([thrown], "red", 18.65, []) is thrown
    longer = P.Track("red", list(range(129, 159)), [(-4, 18.4 - 0.25 * i) for i in range(30)])
    assert P._incoming([longer, thrown], "red", 18.65, [], stone(-3, 5)) is longer      # neither got there


def test_stone_that_slides_out_of_the_picture_went_over_the_side():
    straight = P.Track("yellow", list(range(200, 230)), [(6 + 0.004 * i, 17.5 - 0.2 * i) for i in range(30)])
    out = P._exit(straight, 18, [], (-6.9, 6.4))
    assert out["over"] == "side" and out["x"] > 7 and abs(out["y"] - 11.7) < 0.1 and out["dx"] > 0.7
    assert P._exit(straight, 18, [])["over"] == "back"                          # the picture is wider than that
    drifts = P.Track("red", straight.t, [(-5 - 0.03 * i, 15 - 0.2 * i) for i in range(30)])
    out = P._exit(drifts, 18, [], (-6.4, 7.2))
    assert out["over"] == "side" and out["y"] < 4 and out["dx"] < -0.7          # its drift tells where


def test_a_gentle_tap_is_a_hit():
    bare = picture()
    house = S.find_house(bare)
    hog = house.feet(0, 348)[1]
    # the yellow stone creeps up to a red one at (100, 220) and pushes it back by 10 pixels
    frames = clip([lambda i: (100, 340 - 2 * min(i - 100, 58), YELLOW) if i >= 100 else None,
                   lambda i: (100, 220 - min(10, max(0, i - 153) * 2), RED)])
    lay, end, stop = (S.Stone(*house.feet(100, y), c) for y, c in ((220, "red"), (210, "red"), (224, "yellow")))
    r = P.follow(frames, bare, house, hog, [lay], [], "yellow", stop, {0: end})
    assert [(m["stone"], p["hit"]) for m in r["moves"] for p in m["points"] if "hit" in p] == [(None, 0)]


def test_stones_of_one_colour_are_told_apart_by_their_tracks():
    before = [S.Stone(0, 5.6, "red"), S.Stone(1, 1, "red")]
    after = [S.Stone(3, 1.2, "red"), S.Stone(0.3, -3, "red"), S.Stone(-1, 6, "yellow")]
    near = S.explain(before, after, "yellow")
    assert near["was"] == [1, 0, None]            # by distance alone
    seen = {0: [((3.1, 1.3), (0, 0))], 1: [((0.3, -3.1), (0, 0))], None: [((-1, 6), (0, 0))]}
    r = S.retrace(near, before, after, seen)
    assert r["was"] == [0, 1, None] and r["thrown"] == 2 and r["gone"] == [] and r["sure"]
    assert S.retrace(near, before, after, {}) == near


def test_stone_that_never_arrives_was_hogged():
    bare = picture()
    r = P.follow(clip([]), bare, S.find_house(bare), 18.0, [], [], "red", None, {})
    out = r["thrown_to"]
    assert r["moves"] == []
    assert out["short"] and (out["y"], out["dy"]) == (18.0, 1.0)
    lay = [S.Stone(0, 0, "yellow")]               # but not if another stone was knocked out
    assert P.follow(clip([]), bare, S.find_house(bare), 18.0, lay, [0], "red", None, {})["thrown_to"] is None


def test_hogged_stone_that_a_player_pushes_away_was_hogged():
    bare = picture()
    house = S.find_house(bare)
    hog = house.feet(0, 348)[1]
    def goes(x, slows=0.0, lay=()):
        """A stone goes up the sheet at 5 pixels a frame, or slows down; x: where it is across, by frame."""
        y = lambda i: 340 - 5 * (i - 100) + slows * (i - 100) ** 2
        out = clip([lambda i: (x(i), y(i), YELLOW) if 100 <= i < 180 and y(i) > 8 else None])
        return P.follow(out, bare, house, hog, list(lay), [], "yellow", None, {})
    round_ = lambda i: 150 - 2.5 * max(0, i - 145)      # round to the middle, as fast as before
    r = goes(round_)
    assert r["thrown_to"]["short"] and r["moves"] == []
    assert goes(lambda i: 150)["thrown_to"]["over"] == "back"                          # straight through
    assert goes(lambda i: 150 - 0.006 * (i - 100) ** 2, 0.01)["thrown_to"]["over"] == "back"      # it curled
    stops = P.Track("yellow", list(range(75)), [(4, 17 - .3 * min(i, 30) - .3 * max(0, i - 55)) for i in range(75)])
    stops.p = [(x - .3 * max(0, i - 55), y) for i, (x, y) in enumerate(stops.p)]
    assert not P._pushed(stops, [])               # it lay there before it was pushed away
    bend = P.Track("yellow", list(range(60)), [(-.3 * max(0, i - 30), 17 - .3 * i) for i in range(60)])
    assert P._pushed(bend, []) and not P._pushed(bend, [stone(0.9, 7.5)])      # it turned at that one
    x, y = house.feet(150, 115)
    assert "short" not in (goes(round_, lay=[S.Stone(x + 0.9, y, "red")])["thrown_to"] or {})      # it may have hit that one


def test_stones_cleared_after_the_last_throw_are_not_its_doing():
    def spot(first, last):
        return S.Spot(0, 0, list(range(first, last + 1)), "red", [])
    # the thrown stone never arrived; players push the others off, and leave one lying at 29
    cleared = [spot(0, 14), spot(0, 17), spot(0, 18), spot(0, 33), spot(29, 32)]
    assert S.settled(cleared, 34) <= 14
    # a hit: two leave at once, and the thrown one stops soon after
    assert S.settled([spot(0, 14), spot(0, 15), spot(0, 33), spot(20, 33)], 34) >= 20


def test_thrown_stone_followed_until_it_stopped_dates_the_last_throw():
    y = np.concatenate([np.linspace(17, 2, 60), np.full(40, 2.0), np.linspace(2, -4, 20)])      # then a player takes it off
    t = P.Track("red", list(range(180, 300)), [(1.0, v) for v in y])
    at, where = P.came_to_rest([t], "red", 18.4, [])
    assert 238 <= at <= 241 and np.allclose(where, (1, 2), atol=0.3)
    assert P.came_to_rest([P.Track("red", t.t[:60], t.p[:60])], "red", 18.4, []) is None          # it slid out
    # nobody saw it lie there, and the first stone to stop was moved by a player
    spots = [S.Spot(0, 0, list(range(last + 1)), "red", []) for last in (23, 24, 33)] + [S.Spot(0, 0, list(range(26, 34)), "red", [])]
    assert S.settled(spots, 34) >= 26 and S.settled(spots, 34, 13) <= 22
    # a stone it hit is still where it was in the second it stops, and seen at rest further on right after
    hit = [S.Spot(0, 0, list(range(a, b)), "red", []) for a, b in ((0, 11), (1, 29), (11, 29))]
    assert S.settled(hit, 29, 10) >= 12


def test_last_stone_on_the_hog_line_counts_if_it_hit_another():
    bare = picture()
    house = S.find_house(bare)
    hog = house.feet(0, S.find_hog(bare))[1]
    x, y = 100, int(S.find_hog(bare)) - 5
    guard, bumped, short = (100, y - 16, YELLOW), (104, y - 40, YELLOW), (x, y, RED)
    def after(lay, end):
        frames = np.concatenate([np.stack([picture([lay])] * 11), np.stack([picture(end)] * 20)])
        return [s.colour for s in S.before_after(frames, bare, house, hog)[1]]
    assert sorted(after(guard, [bumped, short])) == ["red", "yellow"]
    assert after(bumped, [bumped, short]) == ["yellow"]


def test_result_is_tied_to_the_neighbouring_throws():
    t = [Throw(t=10.0 * i, toward=TO, end=1 + i // 3, stone=i % 3 + 1, colour="red") for i in range(6)]
    k = S.key(t, 1)
    t[4].t = 41.0                                 # another end: no effect
    assert S.key(t, 1) == k
    t[2].t = 21.0
    assert S.key(t, 1) != k


def test_clip_after_a_missing_throw_is_not_a_look_at_the_same_stones():
    t = [Throw(t=10.0 * i, toward=TO, end=1, stone=n, colour="red") for i, n in enumerate((11, 12, 14))]
    assert S._neighbours(t, 0) == (None, t[1])
    assert S._neighbours(t, 1) == (t[0], None)                    # stone 13 lies there by then
    t[2].stone = None
    assert S._neighbours(t, 1) == (t[0], t[2])


def test_stones_a_throw_may_not_take_out_yet():
    def out(stone, rule, x=0.0, y=10.0, colour="yellow", gone=(0,)):
        shot = {"colour": "red", "before": [{"x": x, "y": y, "colour": colour}], "gone": list(gone)}
        r = S.protected(shot, stone, rule)
        return "close" if r["protected_close"] else r["protected"] == [0]
    assert out(4, "four") and not out(5, "four")
    assert out(5, "five") and not out(6, "five")
    assert not out(2, "four", gone=())            # moved, but still in play
    assert not out(2, "four", colour="red")       # its own guard
    assert not out(2, "four", y=5) and not out(2, "four", x=7, y=-2)      # in the house; behind the tee line
    assert out(2, "four", x=6.6, y=1)             # beside the house, before the tee line
    assert not out(2, "four", y=6.4) and out(2, "four", y=6.55) == "close"
    assert out(3, "doubles", y=0, colour="red") and not out(4, "doubles")
    assert not out(1, "off") and not out(None, "four")


def test_last_throw_hits_a_stone_whose_place_someone_passes_later():
    bare = picture()
    house = S.find_house(bare)
    lay, pushed, thrown = (100, 220, RED), (130, 120, RED), (80, 200, YELLOW)
    frames = np.stack([picture([lay])] * 20 + [picture([pushed, thrown])] * 14
                      + [picture([pushed, thrown, lay])] + [picture([pushed, thrown])] * 3)
    before, after = S.before_after(frames, bare, house, 18)
    assert len(before) == 1 and sorted(s.colour for s in after) == ["red", "yellow"]


def test_red_stone_that_hardly_shows_for_a_while_never_left():
    bare = picture()
    house = S.find_house(bare)
    lay, thrown = (100, 220, RED), (80, 200, YELLOW)
    frames = np.stack([picture([lay])] * 18 + [picture([thrown])] * 4 + [picture([lay, thrown])] * 12)
    assert sorted(s.colour for s in S.before_after(frames, bare, house, 18)[1]) == ["red", "yellow"]


def test_pushed_stone_first_seen_on_its_way_is_followed():
    lay, end = S.Stone(2.2, 4.9, "red"), np.array([3.4, 1.8])
    late = P.Track("red", list(range(237, 257)), [(2.9 + 0.025 * k, 2.95 - 0.06 * k) for k in range(20)])
    beside = P.Track("red", list(range(350, 370)), [(4.1 - 0.035 * k, 3.7 - 0.1 * k) for k in range(20)])
    assert P._nudged([late, beside], lay, end) == [late]
