import subprocess

import pytest

from dcc_segmenter import corrections as C
from dcc_segmenter import output, pipeline
from dcc_segmenter.eval import labels as L
from dcc_segmenter.model import Game, Throw

S = "to_scoreboard_end"
OTHER = {"red": "yellow", "yellow": "red"}


def found(n=4, start=100.0, first="red", end=1, **kw):
    """n detected throws a minute apart."""
    return [Throw(t=start + 60 * i, toward=S, end=end, stone=i + 1, colour=first if i % 2 == 0 else OTHER[first], **kw)
            for i in range(n)]


def summary(rows):
    return [(x.t, x.kind, x.end, x.stone, x.colour) for x in rows]


def test_merge_takes_the_new_detection_where_nothing_was_touched():
    old, new = L.draft(found()), L.draft(found(first="yellow"))
    assert C.merge(L.draft(found()), old, new) == new


def test_merge_keeps_what_a_person_did():
    rows = L.draft(found(5))
    rows[0].checked = True                                            # checked
    rows[1].colour = "red"                                            # changed, not checked
    del rows[2]                                                       # deleted (220 s)
    rows.append(L.Label(t=400.0, toward=S, end=1, stone=6, colour="red", note="added by hand"))
    new = found(5, start=107.0, first="yellow")                       # every throw timed 7 s later
    got = C.merge(sorted(rows, key=lambda x: x.t), L.draft(found(5)), L.draft(new))
    assert summary(got) == [(100.0, "throw", 1, 1, "red"), (160.0, "throw", 1, 2, "red"),
                            (287.0, "throw", 1, 4, "red"), (347.0, "throw", 1, 5, "yellow"),
                            (400.0, "throw", 1, 6, "red")]


def test_merge_leaves_a_fully_checked_game_alone():
    rows = L.draft(found(3))
    for x in rows:
        x.checked = True
    assert C.merge(rows, L.draft(found(3)), L.draft(found(5, first="yellow"))) == rows


def test_result_drops_doubts_once_checked():
    det = found(4, flag="no slide seen from above", check="last 12 stone(s) of the end not found; " + C.OFF_BY_ONE)
    rows = L.draft(det)
    got = C.result(rows, det, 16)
    assert [t.flag for t in got] == ["no slide seen from above"] * 4
    assert got[0].check == det[0].check
    rows[0].checked = True
    assert C.result(rows, det, 16)[0].flag == "" and C.result(rows, det, 16)[0].check
    for x in rows:
        x.checked = True
    assert all(not t.flag and not t.check for t in C.result(rows, det, 16))    # a conceded end is fine


def test_result_marks_what_is_wrong():
    rows = L.draft(found(4))
    rows[1].kind, rows[1].end, rows[1].stone, rows[1].colour, rows[1].checked = "practice", None, None, None, True
    rows[2].stone, rows[3].stone = 4, 4
    rows.append(L.Label(t=400.0, toward=S, end=1))
    got = C.result(rows, found(4), 16)
    assert got[1].suspect and "stone 4 used twice" in got[0].check and "stone 2, 3 not" in got[0].check
    assert got[4].flag == C.INCOMPLETE
    assert output.clip_names([t for t in got if not t.suspect]) == [
        "E01_S01_red.mp4", "E01_S04_red.mp4", "E01_S04_yellow.mp4", ""]
    assert output.clip_names([got[2], got[2]]) == ["E01_S04_red.mp4", "E01_S04_red_2.mp4"]


@pytest.fixture
def sheet(tmp_path, monkeypatch):
    """An analysed sheet whose clips hold the start time they were cut at."""
    cut = []

    def run(cmd, check, **kw):
        cut.append(float(cmd[cmd.index("-ss") + 1]))
        with open(cmd[-1], "w") as f:
            f.write(cmd[cmd.index("-ss") + 1])

    monkeypatch.setattr(subprocess, "run", run)
    d = tmp_path / "game" / "sheet1"
    d.mkdir(parents=True)
    game = Game(d / "game.mp4", 16, found(4))
    output.export_clips(game, d / "clips")
    pipeline.write_csv(game, d / "throws.csv")
    cut.clear()
    return d, tmp_path / "labels" / "game__sheet1.csv", cut


def clips(d):
    return {f.name: float(f.read_text()) for f in sorted((d / "clips").iterdir())}


def test_corrections_rename_clips_and_cut_only_what_changed(sheet):
    d, labels, cut = sheet
    original = (d / "throws.csv").read_text()
    rows = L.draft(pipeline.detected(d))
    for x in rows:                                       # swap the colours: renames that overlap
        x.colour = OTHER[x.colour]
    rows[0].stone, rows[1].stone = 2, 1
    L.save(labels, rows)
    pipeline.apply_corrections(d, labels, 16)
    assert cut == []
    assert clips(d) == {"E01_S02_yellow.mp4": 95, "E01_S01_red.mp4": 155,
                        "E01_S03_yellow.mp4": 215, "E01_S04_red.mp4": 275}
    assert (d / "detected.csv").read_text() == original
    assert pipeline.info(d)["corrections"] == C.version(labels)

    rows.append(L.Label(t=400.0, toward=S, end=1, stone=5, colour="yellow"))
    del rows[0]
    L.save(labels, rows)
    pipeline.apply_corrections(d, labels, 16)
    # the new throw, and the one before it: a game's last clip is a little shorter
    assert cut == [275.0, 395.0] and "E01_S02_yellow.mp4" not in clips(d) and len(clips(d)) == 4

    labels.unlink()                                      # without corrections: what was detected
    pipeline.apply_corrections(d, labels, 16)
    assert (d / "throws.csv").read_text() == original


def test_failed_cut_leaves_everything_as_it_was(sheet, monkeypatch):
    d, labels, _ = sheet
    before, csv = clips(d), (d / "throws.csv").read_text()
    rows = L.draft(pipeline.detected(d))
    rows[0].colour = "yellow"
    rows.append(L.Label(t=400.0, toward=S, end=1, stone=5, colour="red"))
    L.save(labels, rows)

    def fail(*a, **k):
        raise subprocess.CalledProcessError(1, "ffmpeg")
    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        pipeline.apply_corrections(d, labels, 16)
    assert clips(d) == before and (d / "throws.csv").read_text() == csv
