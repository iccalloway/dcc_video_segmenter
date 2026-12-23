import json

from dcc_segmenter.eval import labels as L
from dcc_segmenter.eval import pipeline as EP
from dcc_segmenter.model import Throw

D = "to_scoreboard_end"


def lab(t, end, stone, colour, kind="throw"):
    return L.Label(t=t, toward=D, kind=kind, end=end, stone=stone, colour=colour, checked=True)


def thr(t, end, stone, colour, flag=""):
    return Throw(t=t, toward=D, end=end, stone=stone, colour=colour, flag=flag)


def test_labels_roundtrip_and_key(tmp_path):
    rows = [lab(70.0, 1, 2, "red"), lab(12.5, None, None, None, kind="practice"), lab(30.0, 1, 1, "yellow")]
    rows[0].note = "judgement call, see video"
    f = tmp_path / "x.csv"
    L.save(f, rows)
    back = L.load(f)
    assert [x.t for x in back] == [12.5, 30.0, 70.0]                 # time order
    assert back[0].kind == "practice" and back[0].end is None
    assert back[2].note == "judgement call, see video" and back[2].checked
    assert L.key("games/2026-12-03_1900_X/sheet2") == "2026-12-03_1900_X__sheet2"
    assert L.sheet_dir("games", "2026-12-03_1900_X__sheet2").as_posix() == "games/2026-12-03_1900_X/sheet2"


def test_compare_counts_everything():
    labels = [lab(10, None, None, None, kind="practice"),
              lab(100, 1, 1, "yellow"), lab(150, 1, 2, "red"), lab(200, 1, 3, "yellow"),
              lab(300, 2, 1, "red"), lab(350, 2, 2, "yellow")]
    pred = [thr(11, 1, 1, "red", flag="suspect: practice"),           # practice, correctly suspect
            thr(102, 2, 1, "yellow"), thr(149, 2, 2, "red"),          # found
            thr(203, 2, 3, "red"),                                      # found, wrong colour
            thr(250, 2, 4, "yellow"),                                   # extra
            thr(352, 3, 2, "yellow")]                                   # end 2's first throw missed
    r = EP.compare("g", pred, labels)
    assert (r.throws, r.detected, r.missed, r.extra) == (5, 4, 1, 1)
    assert (r.stone_ok, r.colour_ok) == (4, 3)
    assert (r.ends, r.ends_ok) == (2, 0)                                # end 1 has an extra; end 2 a miss
    assert any("missed E2S1" in p for p in r.problems)


def test_direction_and_window_respected():
    labels = [lab(100, 1, 1, "yellow")]
    other_way = [Throw(t=100, toward="to_window_end", end=1, stone=1, colour="yellow")]
    assert EP.compare("g", other_way, labels).missed == 1
    assert EP.compare("g", [thr(100 + EP.WINDOW + 1, 1, 1, "yellow")], labels).missed == 1


def test_baseline(tmp_path):
    good = EP.Report("g", throws=10, detected=10, stone_ok=9, colour_ok=10, ends=1, ends_ok=1)
    path = tmp_path / "baseline.json"
    EP.save_baseline([good], path)
    assert json.loads(path.read_text())["g"]["detected"] == 10
    assert EP.against_baseline([good], path) == []
    worse = EP.Report("g", throws=10, detected=10, extra=1, stone_ok=9, colour_ok=10, ends=1, ends_ok=1)
    assert EP.against_baseline([worse], path) == ["g: extra 0 -> 1"]
