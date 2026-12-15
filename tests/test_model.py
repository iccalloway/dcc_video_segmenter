import csv
import shutil
import subprocess

import numpy as np
import pytest

from dcc_segmenter.io.layout import DELIVERY_CAMERA, PANELS, TARGET_HOUSE, crop, panel_box
from dcc_segmenter.io.video import GameVideo
from dcc_segmenter.model import Game
from dcc_segmenter.pipeline import summary, write_csv


def throws():
    out = [{"t": 30.0, "dir": "to_window_end", "end": 1, "stone": 1, "team": None,
            "flag": "suspect: short group at start/end (practice, partial end, next draw)"}]
    for k in range(1, 5):
        out.append({"t": 100.0 + 40 * k, "dir": "to_scoreboard_end", "end": 2, "stone": k + 1,
                    "team": "red" if k % 2 else "yellow", "flag": "", "check": "stone 1 not detected (no clip)",
                    "lag": 5.0, "arrival": 1.2, "lit": "red"})
    return out


def test_from_dicts_splits_game_and_other():
    g = Game.from_dicts(throws(), "game.mp4", 16)
    assert g.kind == "fours"
    assert [e.number for e in g.ends] == [2]
    assert len(g.other) == 1 and g.other[0].suspect
    th = g.ends[0].throws[0]
    assert th.colour == "red" and th.extra == {"lag": 5.0, "arrival": 1.2, "lit": "red"}
    # first seen throw is stone 2, red -> stone 1 was yellow
    assert g.ends[0].first_colour == "yellow"


def test_unknown_direction_rejected():
    with pytest.raises(ValueError):
        Game.from_dicts([{"t": 1.0, "dir": "to_blue"}], "game.mp4", 16)


def test_csv_and_summary(tmp_path):
    g = Game.from_dicts(throws(), "game.mp4", 16)
    write_csv(g, tmp_path / "throws.csv")
    rows = list(csv.DictReader(open(tmp_path / "throws.csv")))
    assert len(rows) == 5
    assert rows[0]["team"] == "" and rows[0]["flag"].startswith("suspect")
    assert rows[1] == {"end": "2", "stone": "2", "team": "red", "time_s": "140.0", "timestamp": "2:20.0",
                       "direction": "to_scoreboard_end", "clip": "", "check": "stone 1 not detected (no clip)",
                       "flag": ""}
    assert summary(g) == ["end 2: 4 throws toward the scoreboard end, first stone yellow, 2.3-4.3 min"]


def test_layout_maps_and_boxes():
    assert set(TARGET_HOUSE) == set(DELIVERY_CAMERA) == {"to_scoreboard_end", "to_window_end"}
    for shape in ((720, 1280, 3), (1080, 1920, 3)):
        frame = np.zeros(shape, np.uint8)
        for name in PANELS:
            x0, y0, x1, y1 = panel_box(name, shape)
            assert crop(frame, name).shape[:2] == (y1 - y0, x1 - x0)
    assert panel_box("over_blue", (1080, 1920)) == (842, 5, 1129, 538)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_game_video(tmp_path):
    path = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc=size=320x180:rate=10:duration=3", "-pix_fmt", "yuv420p", str(path)], check=True)
    v = GameVideo(path)
    assert v.size == (320, 180) and abs(v.duration - 3.0) < 0.2
    f = v.frame_at(1.0)
    assert f.shape == (180, 320, 3) and v.frame_at(1.0) is f       # cached
    assert not f.flags.writeable
    assert v.frame_at(-5) is not None and v.frame_at(60) is None
    ts = [t for t, _ in v.frames(5, (64, 36), gray=True)]
    assert len(ts) in (14, 15, 16) and ts[:3] == [0.0, 0.2, 0.4]
    _, g = next(iter(v.frames(5, (64, 36), gray=True)))
    assert g.shape == (36, 64)
    v.close()
