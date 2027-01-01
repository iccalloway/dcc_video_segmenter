from fractions import Fraction

import numpy as np

from dcc_segmenter import features
from dcc_segmenter.detect import run
from dcc_segmenter.detect.bursts import MotionBursts
from dcc_segmenter.detect.colour import DeliveryColours
from dcc_segmenter.detect.house_clear import HouseClears
from dcc_segmenter.features.base import FeatureTrack, FrameFeature, SeekFeature, cache_path
from dcc_segmenter.features.motion import COLUMNS as MOTION_COLUMNS
from dcc_segmenter.features.occupancy import COLUMNS as OCC_COLUMNS
from dcc_segmenter.io.calibration import Calibration
from dcc_segmenter.model import HandleColour, HouseClear, MotionBurst


class FakeVideo:
    """10 grey frames at 2 fps; counts decode passes."""
    duration = 5.0

    def __init__(self):
        self.passes = []
        self.path = type("P", (), {"name": "fake.mp4"})()

    def frames(self, rate, size, gray=False):
        self.passes.append((rate, size, gray))
        for n in range(10):
            yield n / 2, np.full((4, 4), n, np.uint8)


class Mean(FrameFeature):
    def __init__(self, name, reads=(), rate=Fraction(2)):
        self.name, self.reads, self.rate, self.columns = name, tuple(reads), rate, ["mean"]

    def decode(self, video):
        return self.rate, (4, 4), True

    def init(self, video, calib):
        self.rows = []

    def update(self, t, frame):
        self.rows.append((t, frame.mean()))

    def finalize(self):
        return FeatureTrack.from_array(np.array(self.rows), self.columns)


class Doubled(SeekFeature):
    name, columns = "doubled", ["x2"]

    def compute(self, video, calib, inputs):
        m = inputs["a"]
        return FeatureTrack(m.t, m.values * 2, self.columns)


def test_calibration_hash_and_roundtrip(tmp_path):
    c = Calibration()
    assert Calibration.load(tmp_path) == c                       # no file: empty calibration
    h_all, h_hack, h_flip = c.hash(), c.hash(["hack"]), c.hash(["flip"])
    c.hack = {"end_blue": [0.5, 0.3]}
    assert c.hash(["hack"]) != h_hack and c.hash(["flip"]) == h_flip and c.hash() != h_all
    c.save(tmp_path)
    assert Calibration.load(tmp_path).hash() == c.hash()


def test_frame_features_share_one_pass_and_seek_features_see_them():
    v = FakeVideo()
    out = features.compute(v, Calibration(), [Mean("a"), Mean("b"), Doubled()])
    assert len(v.passes) == 1
    assert out["a"].col("mean").tolist() == list(range(10))
    assert out["doubled"].values[:, 0].tolist() == [2 * n for n in range(10)]
    features.compute(v, Calibration(), [Mean("c", rate=Fraction(1, 5))])
    assert len(v.passes) == 2


def test_cache_reuse_and_calibration_invalidation(tmp_path):
    v, calib = FakeVideo(), Calibration()
    feats = [Mean("a", reads=["hack"]), Mean("b")]
    features.compute(v, calib, feats, tmp_path)
    features.compute(v, calib, feats, tmp_path)
    assert len(v.passes) == 1                                     # second run: all cached
    calib.hack = {"end_red": [0.4, 0.2]}                          # edit a field "a" reads
    out = features.compute(v, calib, feats, tmp_path)
    assert len(v.passes) == 2                                     # "a" recomputed ...
    assert cache_path(tmp_path, feats[1], calib).exists()         # ... "b" still cached
    assert out["a"].col("mean").tolist() == list(range(10))


def test_legacy_npy_adopted(tmp_path):
    v = FakeVideo()
    f = Mean("a")
    f.legacy = "a.npy"
    np.save(tmp_path / "a.npy", np.array([[0.0, 7.0], [0.5, 8.0]]))
    out = features.compute(v, Calibration(), [f], tmp_path)
    assert v.passes == [] and out["a"].col("mean").tolist() == [7.0, 8.0]
    assert cache_path(tmp_path, f, Calibration()).exists()


def test_motion_bursts():
    t = np.arange(0, 60, 0.2)
    vals = np.zeros((len(t), len(MOTION_COLUMNS)))
    vals[(t >= 10) & (t < 14), MOTION_COLUMNS.index("end_blue_bottom")] = 0.1
    vals[(t >= 30) & (t < 33), MOTION_COLUMNS.index("end_red_bottom")] = 0.1
    ev = run([MotionBursts()], {"motion": FeatureTrack(t, vals, MOTION_COLUMNS)})
    assert [(type(e), e.toward, e.camera) for e in ev] == [
        (MotionBurst, "to_scoreboard_end", "end_blue"), (MotionBurst, "to_window_end", "end_red")]
    assert abs(ev[0].t_start - 10) < 0.6 and abs(ev[1].t_end - 33) < 0.6


def test_house_clears():
    t = np.arange(0, 1500, 5.0)
    blue = np.where((t > 100) & (t < 600), np.minimum((t - 100) // 100 + 1, 4), 0)
    red = np.where((t > 700) & (t < 1200), np.minimum((t - 700) // 100 + 1, 4), 0)
    ev = run([HouseClears()], {"occupancy": FeatureTrack(t, np.column_stack([blue, red]), OCC_COLUMNS)})
    assert [(type(e), e.house, e.toward) for e in ev] == [
        (HouseClear, "over_blue", "to_scoreboard_end"), (HouseClear, "over_red", "to_window_end")]
    assert abs(ev[0].t_start - 600) <= 10 and abs(ev[1].t_start - 1200) <= 10


def test_delivery_colours():
    tr = FeatureTrack(np.array([5.0, 9.0, 12.0]), np.array([[6, 1], [0, 3], [2, 2]], float),
                      ["votes_yellow", "votes_red"])
    ev = DeliveryColours().detect({"delivery_colour": tr}, None)
    assert [e.colour for e in ev] == ["yellow", "red", None]
    assert isinstance(ev[0], HandleColour) and ev[0].votes_yellow == 6
