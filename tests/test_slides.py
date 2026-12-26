import numpy as np

from dcc_segmenter.detect import slides as S
from dcc_segmenter.features.base import FeatureTrack
from dcc_segmenter.features.overhead_flow import COLUMNS, FPS, OverheadFlow
from dcc_segmenter.infer import candidates
from dcc_segmenter.model import MotionBurst, Slide


def wave(n=200, at=50, step=3, scale=2.0):
    """Flow crossing the zones in order, starting at sample `at`."""
    a = np.zeros((n, 4))
    for z in range(4):
        a[at + z * step:at + z * step + 2, z] = S.LEAST[z] * scale
    return a


def test_find_needs_the_zones_in_order():
    (i, last, strength), = S.find(wave())
    assert 49 <= i <= 50 and last >= i + 2 * 3 and strength == 2.0
    assert S.find(wave()[:, ::-1]) == []              # toward the hack
    assert S.find(wave(step=9)) == []                 # walking pace
    assert S.find(wave(scale=0.9)) == []
    assert S.find(np.zeros((0, 4))) == []


def test_slide_direction_is_away_from_its_house():
    v = np.zeros((200, len(COLUMNS)))
    for z in range(4):
        v[:, COLUMNS.index(f"over_red_away{z}")] = wave()[:, z]
    s, = S.Slides().detect({"overhead_flow": FeatureTrack(np.arange(200) / FPS, v, COLUMNS)}, None)
    assert s.toward == "to_scoreboard_end" and s.house == "over_red"
    assert s.t_release == s.t_start + S.RELEASE


def test_flow_is_away_from_the_hack_in_both_houses():
    rng = np.random.default_rng(0)
    blob = rng.integers(0, 255, (40, 40), np.uint8)
    f = OverheadFlow()
    f.init(None, None)
    for k in range(4):
        g = np.full((360, 640), 120, np.uint8)
        g[40 + 3 * k:80 + 3 * k, 305:345] = blob      # top house, hack at the top: moving away
        g[260 + 3 * k:300 + 3 * k, 305:345] = blob    # bottom house, hack at the bottom: moving toward
        f.update(k / FPS, g)
    tr = f.finalize()

    def total(p, way):
        return sum(tr.col(f"{p}_{way}{z}").sum() for z in range(4))

    assert total("over_blue", "away") > 5 * total("over_blue", "toward")
    assert total("over_red", "toward") > 5 * total("over_red", "away")


class Play:
    def toward(self, t):
        return "to_window_end"

    def inside(self, t):
        return True


def test_slide_joins_its_burst_or_stands_alone():
    burst = MotionBurst(t_start=62.5, t_end=66.0, toward="to_window_end", source="b", t_release=62.5)

    def slide(t, toward="to_window_end"):
        return Slide(t_start=t, t_end=t + 2, toward=toward, source="s", t_release=t + S.RELEASE)
    def make(t, toward, lag=None, **seen):
        return candidates.Candidate(t=t, toward=toward, arrival=1.0, lag=lag, agrees=True, power=0.1, **seen)

    cs = candidates.attach([make(62.5, "to_window_end", burst=burst)],
                           [slide(60.0), slide(120.0), slide(150.0, "to_scoreboard_end")], Play(), make, end=190)
    assert [(c.t, bool(c.burst), bool(c.slide)) for c in cs] == [(62.5, True, True), (122.5, False, True)]


def test_local_lag_near_the_end_of_the_video():
    from dcc_segmenter.infer.ends import local_lag
    b, r = np.zeros(300), np.zeros(300)
    b[245:255] = r[265:275] = 1.0                 # the red camera moves 4 s later
    assert local_lag(b, r, 49.0) == 4.0           # 11 s before the end


def _occupancy(counts_red):
    """5 s samples: nothing in the blue house, the given counts in the red one."""
    n = len(counts_red)
    return np.column_stack([np.arange(n) * 5.0, np.zeros(n), counts_red])


def test_slides_overrule_a_clear_found_too_early():
    from dcc_segmenter.infer.ends import move_early_clears

    def slide(t, toward):
        return Slide(t_start=t, t_end=t + 2, toward=toward, source="s")

    occ = _occupancy([0] * 40 + [3] * 60 + [1] * 60 + [0] * 140)       # emptied at 800 s
    segs = [[-1, 100.0, 500.0], [1, 500.0, 1400.0]]
    after = [slide(900 + 60 * i, "to_scoreboard_end") for i in range(5)]
    still = [slide(560, "to_window_end"), slide(580, "to_scoreboard_end"),    # the stone arriving
             slide(700, "to_window_end")]
    assert move_early_clears(segs, occ, still + after) == [[-1, 100.0, 800.0], [1, 800.0, 1400.0]]
    # no throws the old way: the clear stands
    other = [slide(560, "to_scoreboard_end"), slide(700, "to_scoreboard_end")]
    assert move_early_clears(segs, occ, other + after) == segs
    assert move_early_clears([], None, after) == []
