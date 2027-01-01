import io
import zipfile

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from dcc_segmenter import config  # noqa: E402
from dcc_segmenter.web.app import create_app  # noqa: E402

ROWS = """end,stone,team,time_s,timestamp,direction,clip,check,flag
1,1,yellow,10.0,0:10.0,to_scoreboard_end,E01_S01_yellow.mp4,,
1,2,red,60.0,1:00.0,to_scoreboard_end,E01_S02_red.mp4,,
2,1,,900.0,15:00.0,to_window_end,,,suspect: short group
"""


@pytest.fixture
def client(tmp_path):
    d = tmp_path / "2026-12-03_1900_Test-Game" / "sheet2"
    (d / "clips").mkdir(parents=True)
    (d / "throws.csv").write_text(ROWS)
    for name in ("E01_S01_yellow.mp4", "E01_S02_red.mp4"):
        (d / "clips" / name).write_bytes(b"\0" * 1000)
    return TestClient(create_app(config.Settings(output_dir=tmp_path)))


def test_games_listing(client):
    (g,) = client.get("/api/games").json()
    assert g["id"] == "2026-12-03_1900_Test-Game/sheet2"
    assert g["throws"] == 2 and g["ends"] == 1 and g["draw"] == "2026-12-03T19:00"


def test_export_selection(client):
    r = client.get("/api/games/2026-12-03_1900_Test-Game/sheet2/export.zip",
                   params={"clips": "E01_S02_red.mp4"})
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert names == ["2026-12-03_1900_Test-Game_sheet2/throws.csv",
                     "2026-12-03_1900_Test-Game_sheet2/E01_S02_red.mp4"]


def test_media_range_and_traversal(client):
    r = client.get("/media/2026-12-03_1900_Test-Game/sheet2/clips/E01_S01_yellow.mp4",
                   headers={"Range": "bytes=0-9"})
    assert r.status_code == 206 and len(r.content) == 10
    assert client.get("/media/../secret.mp4").status_code == 404
    assert client.get("/api/games/..%2F..%2Fetc/sheet1").status_code == 404


def test_rejects_unfinished_game(client):
    r = client.post("/api/jobs", json={"start": "2099-01-01T19:00", "sheet": 1})
    assert r.status_code == 400
    r = client.post("/api/jobs", json={"start": "2026-12-03T19:00", "sheet": 1, "stones_per_end": 8})
    assert r.status_code == 422


GAME = "/api/labels/2026-12-03_1900_Test-Game/sheet2"


@pytest.fixture
def label_client(client, tmp_path):
    return TestClient(create_app(config.Settings(output_dir=tmp_path, labels_dir=tmp_path / "labels")))


def test_labels_draft_save_and_conflict(label_client, tmp_path):
    c = label_client
    d = c.get(GAME).json()
    assert d["version"] == "" and not d["saved"] and c.get("/api/labels").json() == {}
    assert [(r["kind"], r["end"], r["stone"], r["colour"]) for r in d["rows"]] == [
        ("throw", 1, 1, "yellow"), ("throw", 1, 2, "red"), ("practice", None, None, None)]
    assert not (tmp_path / "labels").exists()                     # reading a draft writes nothing

    rows = d["rows"]
    rows[0].update(checked=True, note="walk-past, really")
    rows[0]["kind"] = "practice"                                  # loses end, stone, colour
    rows.append({"time_s": 35.0, "direction": "to_scoreboard_end", "end": 1, "stone": 1, "colour": "yellow"})
    v1 = c.put(GAME, json={"version": "", "rows": rows}).json()["version"]
    back = c.get(GAME).json()
    assert back["version"] == v1 and back["saved"]
    assert [r["time_s"] for r in back["rows"]] == [10.0, 35.0, 60.0, 900.0]
    assert back["rows"][0]["end"] is None and back["rows"][0]["checked"]
    assert c.get("/api/labels").json() == {"2026-12-03_1900_Test-Game/sheet2": {"rows": 4, "checked": 1}}

    # a second tab still on the old version can't overwrite
    assert c.put(GAME, json={"version": "", "rows": []}).status_code == 409
    assert len(c.get(GAME).json()["rows"]) == 4
    assert (tmp_path / "2026-12-03_1900_Test-Game/sheet2/throws.csv").read_text() == ROWS


def test_labels_reject_bad_input(label_client):
    ok = {"time_s": 1.0, "direction": "to_window_end"}
    for bad in ({"stone": 17}, {"colour": "blue"}, {"direction": "up"}, {"time_s": -1}):
        assert label_client.put(GAME, json={"version": "", "rows": [{**ok, **bad}]}).status_code == 422
    assert label_client.put("/api/labels/nope/sheet1", json={"version": "", "rows": []}).status_code == 404


@pytest.fixture
def rerun_client(client, tmp_path, monkeypatch):
    """A game with its video on disk, and an analysis that waits for `go`."""
    import threading
    from dcc_segmenter import pipeline
    d = tmp_path / "2026-12-03_1900_Test-Game" / "sheet2"
    (d / "game.mp4").write_bytes(b"\0")
    go, calls = threading.Event(), []

    def analyse(video, out, n, clips, labels):
        go.wait(5)
        calls.append((video.name, out, n))
        (out / pipeline.ANALYSIS).write_text('{"method": %d}' % pipeline.METHOD)

    monkeypatch.setattr(pipeline, "analyse", analyse)
    client.go, client.calls = go, calls
    yield client
    go.set()


def test_rerun_uses_the_video_on_disk(rerun_client, tmp_path):
    import time
    c, url = rerun_client, "/api/games/2026-12-03_1900_Test-Game/sheet2/rerun"
    assert c.get("/api/games").json()[0]["outdated"]
    assert c.post(url).status_code == 202
    assert c.post(url).status_code == 409                # one at a time per game
    c.go.set()
    for _ in range(100):
        if c.get("/api/jobs").json()[0]["status"] == "done":
            break
        time.sleep(0.02)
    assert c.calls == [("game.mp4", tmp_path / "2026-12-03_1900_Test-Game" / "sheet2", 10)]
    assert not c.get("/api/games").json()[0]["outdated"]


def test_rerun_needs_the_video(client):
    r = client.post("/api/games/2026-12-03_1900_Test-Game/sheet2/rerun")
    assert r.status_code == 400 and "video is missing" in r.json()["detail"]
    assert client.post("/api/games/nope/sheet2/rerun").status_code == 404


def test_old_stream_list_is_refreshed_once(client, tmp_path, monkeypatch):
    import json
    import time
    state, calls = client.app.state.dcc, []
    monkeypatch.setattr(state, "_refresh", lambda: (calls.append(1), setattr(state, "refreshing", False)))
    live = {"id": "x", "sheet": 1, "start": 1, "duration": None, "status": "is_live"}
    state.list_path.parent.mkdir(parents=True, exist_ok=True)
    state.list_path.write_text(json.dumps({"updated": time.time(), "streams": [live]}))
    client.get("/api/streams")
    assert calls == []                                    # up to date
    state.list_path.write_text(json.dumps({"updated": time.time() - 9 * 86400, "streams": [live]}))
    assert client.get("/api/streams").json()["refreshing"]
    client.get("/api/streams")
    assert calls == [1]                                   # not again straight away, even if it failed


def test_failed_refresh_keeps_the_old_list(client, monkeypatch):
    import json
    from dcc_segmenter import replays
    state = client.app.state.dcc
    old = json.dumps({"updated": 1, "streams": [{"id": "x"}]})
    state.list_path.parent.mkdir(parents=True, exist_ok=True)
    state.list_path.write_text(old)
    monkeypatch.setattr(replays, "list_streams", lambda *a, **k: [])
    state._refresh()
    assert state.list_path.read_text() == old and "last list" in state.refresh_error


def test_saved_corrections_reach_the_game(label_client, tmp_path, monkeypatch):
    import subprocess
    import time
    from dcc_segmenter.web import app as web
    monkeypatch.setattr(subprocess, "run", lambda cmd, check: open(cmd[-1], "wb").close())
    c, url = label_client, "/api/games/2026-12-03_1900_Test-Game/sheet2"
    assert c.get(url).json()["corrections"] is None

    def wait():
        for _ in range(100):
            g = c.get(url).json()
            if g["corrections"]["state"] != "updating":
                return g
            time.sleep(0.02)

    d = c.get(GAME).json()
    d["rows"][0]["colour"] = "red"
    c.put(GAME, json={"version": "", "rows": d["rows"]})
    assert c.get(url).json()["corrections"]["state"] == "updating" and web.APPLY_AFTER > 1
    c.post(url + "/corrections/apply")                   # now rather than in a few seconds
    g = wait()
    assert g["corrections"]["state"] == "applied"
    assert [r["clip"] for r in g["rows"]] == ["E01_S01_red.mp4", "E01_S02_red.mp4", ""]
    assert c.get(GAME).json()["rows"][0]["colour"] == "red"

    def fail(*a, **k):
        raise OSError("disk full")
    from dcc_segmenter import pipeline
    monkeypatch.setattr(pipeline, "apply_corrections", fail)
    d = c.get(GAME).json()
    d["rows"][0]["colour"] = "yellow"
    c.put(GAME, json={"version": d["version"], "rows": d["rows"]})
    c.post(url + "/corrections/apply")
    g = wait()
    assert g["corrections"]["state"] == "failed" and g["corrections"]["error"] == "disk full"
    assert g["rows"][0]["team"] == "red"                 # the last good result is still there


def test_shots_are_analysed_once_and_dropped_when_corrected(client, tmp_path, monkeypatch):
    from dcc_segmenter import shots
    game, clip = "/api/shots/2026-12-03_1900_Test-Game/sheet2", "E01_S01_yellow.mp4"
    folder = tmp_path / "2026-12-03_1900_Test-Game" / "sheet2"

    def analyse(sheet, throws, i):
        (sheet / "shots").mkdir(exist_ok=True)
        return {"thrown": throws[i].clip, "gone": []}
    result = {"thrown": clip, "gone": [], "protected": [], "protected_close": False}
    monkeypatch.setattr(shots, "analyse", analyse)
    assert client.get(game).json()["shots"] == {}
    assert client.post(f"{game}/{clip}").json() == result
    assert client.get(game).json()["shots"] == {clip: result}
    assert client.post(f"{game}/nope.mp4").status_code == 404
    f = folder / "throws.csv"
    f.write_text(f.read_text().replace("1,2,red,60.0", "1,2,red,58.0"))
    assert client.get(game).json()["shots"] == {}

    def fail(*a):
        raise ValueError("this clip is too short")
    monkeypatch.setattr(shots, "analyse", fail)
    r = client.post(f"{game}/{clip}")
    assert r.status_code == 422 and r.json()["detail"] == "this clip is too short"


def test_free_guard_rule_is_kept_per_game(client, tmp_path, monkeypatch):
    from dcc_segmenter import shots
    game, clip = "/api/shots/2026-12-03_1900_Test-Game/sheet2", "E01_S02_red.mp4"
    guard = {"x": 0, "y": 10, "colour": "yellow"}
    monkeypatch.setattr(shots, "analyse", lambda *a: {"colour": "red", "before": [guard], "gone": [0]})
    assert client.get(game).json()["rule"] == "doubles"      # no stone above 10
    assert client.post(f"{game}/{clip}").json()["protected"] == [0]
    r = client.put(f"{game}/rule", json={"rule": "off"}).json()
    assert r["rule"] == "off" and r["shots"][clip]["protected"] == []
    assert client.get(game).json() == r
    assert client.put(f"{game}/rule", json={"rule": "six"}).status_code == 422
    f = tmp_path / "2026-12-03_1900_Test-Game" / "sheet2" / "throws.csv"
    client.put(f"{game}/rule", json={"rule": "five"})
    f.write_text(f.read_text() + "1,16,red,960.0,16:00.0,to_scoreboard_end,E01_S02_red.mp4,,\n")
    assert client.get(game).json()["rule"] == "five"
    (f.parent / "shots" / "rule.json").unlink()
    assert client.get(game).json()["rule"] == "four"


def test_leagues_are_saved_and_checked(client, tmp_path):
    first = client.get("/api/leagues").json()
    thu = next(x for x in first if x["name"] == "Thursday Competitive")
    assert thu["weekday"] == 3 and thu["times"] == ["16:45", "19:00", "21:15"]
    assert not (tmp_path / "leagues.json").exists()
    assert client.put("/api/leagues", json={"leagues": first}).json() == first     # the standard ones are valid

    mine = {"name": " Friday ", "weekday": 4, "times": ["19:00", "09:30", "19:00"], "rule": "five"}
    saved = client.put("/api/leagues", json={"leagues": [mine]}).json()
    assert saved[0]["name"] == "Friday" and saved[0]["times"] == ["09:30", "19:00"]
    assert client.get("/api/leagues").json() == saved
    for bad in ({"times": []}, {"times": ["25:00"]}, {"weekday": 7}, {"name": " "}, {"rule": "six"}):
        assert client.put("/api/leagues", json={"leagues": [{**mine, **bad}]}).status_code == 422
    assert client.put("/api/leagues", json={"leagues": [mine, {**mine, "name": "friday"}]}).status_code == 422
    assert client.get("/api/leagues").json() == saved
    assert client.put("/api/leagues", json={"leagues": []}).json() == client.get("/api/leagues").json() == []
    (tmp_path / "leagues.json").write_text("not json")
    assert client.get("/api/leagues").json() == first


def test_leagues_are_cancelled_for_a_day(client, tmp_path):
    day = "/api/leagues/cancelled/2026-12-24"
    assert client.get("/api/leagues/cancelled").json() == {}
    assert client.put(day, json={"leagues": ["B", "A"], "cancelled": True}).json() == {"2026-12-24": ["A", "B"]}
    client.put("/api/leagues/cancelled/2026-12-17", json={"leagues": ["A"], "cancelled": True})
    assert client.put(day, json={"leagues": ["A", "C"], "cancelled": False}).json() == {
        "2026-12-17": ["A"], "2026-12-24": ["B"]} == client.get("/api/leagues/cancelled").json()
    assert list(client.put(day, json={"leagues": ["B"], "cancelled": False}).json()) == ["2026-12-17"]
    assert client.put("/api/leagues/cancelled/christmas", json={"leagues": ["A"], "cancelled": True}).status_code == 422
    (tmp_path / "cancelled_leagues.json").write_text("not json")
    assert client.get("/api/leagues/cancelled").json() == {}


def test_finds_the_league_of_a_game():
    import datetime as dt

    from dcc_segmenter.web.leagues import League, find
    a = League(name="A", weekday=3, times=["16:45", "19:00"])
    b = League(name="B", weekday=3, times=["19:00"])
    d = League(name="D", weekday=3, times=["19:00"], stones_per_end=10)
    thu = dt.datetime(2026, 12, 3, 19, 0)
    assert find([a, b, d], thu, 16) is a and find([a, b, d], thu, 16, "B 2026-12-03") is b
    assert find([a, b, d], thu, 10) is d
    assert find([a], thu + dt.timedelta(minutes=30), 16) is a
    assert find([a], thu + dt.timedelta(minutes=45), 16) is None
    assert find([a], thu + dt.timedelta(days=1), 16) is None


def test_game_follows_its_leagues_rule(client):
    game = "/api/shots/2026-12-03_1900_Test-Game/sheet2"
    league = {"name": "Thursday", "weekday": 3, "times": ["19:00"], "stones_per_end": 10, "rule": "off"}
    client.put("/api/leagues", json={"leagues": [league]})
    assert client.get(game).json()["rule"] == "off"
    day = "/api/leagues/cancelled/2026-12-03"
    client.put(day, json={"leagues": ["Thursday"], "cancelled": True})
    assert client.get(game).json()["rule"] == "doubles"           # it wasn't the league's game then
    client.put(day, json={"leagues": ["Thursday"], "cancelled": False})
    assert client.get(game).json()["rule"] == "off"
    client.put(f"{game}/rule", json={"rule": "five"})             # its own choice wins
    assert client.get(game).json()["rule"] == "five"


@pytest.mark.parametrize("asked, kept", [("five", True), ("four", False), (None, False)])
def test_processed_game_keeps_a_rule_that_isnt_its_leagues(client, tmp_path, monkeypatch, asked, kept):
    import time

    from dcc_segmenter import replays

    def process(game, *a, **k):
        d = tmp_path / game.folder / "sheet1"
        d.mkdir(parents=True)
        (d / "throws.csv").write_text(ROWS.replace("1,2,red", "1,16,red"))
        return True

    monkeypatch.setattr(replays, "stream_list", lambda *a: [])
    monkeypatch.setattr(replays, "process_game", process)
    job = client.post("/api/jobs", json={"start": "2026-12-03T21:15", "sheet": 1, "name": "Thursday Competitive",
                                         "rule": asked}).json()
    for _ in range(100):
        if client.get("/api/jobs").json()[0]["status"] == "done":
            break
        time.sleep(0.02)
    assert client.get("/api/jobs").json()[0]["status"] == "done"
    assert (tmp_path / job["game_id"] / "shots" / "rule.json").exists() == kept
    assert client.get(f"/api/shots/{job['game_id']}").json()["rule"] == (asked or "four")


def test_scores_come_from_the_board_and_the_last_end_from_the_stones(client, tmp_path, monkeypatch):
    from dcc_segmenter import pipeline, shots
    from dcc_segmenter.infer.scores import Card
    sheet = tmp_path / "2026-12-03_1900_Test-Game" / "sheet2"
    # ends 2 and 3, as games made with an older method can have it
    rows = "".join(f"{e},10,red,{e}00.0,,to_window_end,E0{e}_S10_red.mp4,,\n" for e in (2, 3))
    (sheet / "throws.csv").write_text(ROWS.splitlines()[0] + "\n" + rows)
    for e in (2, 3):
        (sheet / "clips" / f"E0{e}_S10_red.mp4").write_bytes(b"\0")
    asked = []

    def analyse(d, throws, i):
        asked.append(throws[i].clip)
        return {"colour": "red", "before": [], "gone": [], "after": [{"x": 0.5, "y": 0.5, "colour": "red"}]}
    monkeypatch.setattr(shots, "analyse", analyse)
    monkeypatch.setattr(pipeline, "board_cards", lambda d: [Card("yellow", 2, 1, 50)])
    want = [{"end": "2", "source": "board", "colour": "yellow", "points": 2},
            {"end": "3", "source": "stones", "colour": "red", "points": 1}]
    url = "/api/scores/2026-12-03_1900_Test-Game/sheet2"
    assert client.get(url).json() == want and client.get(url).json() == want
    assert asked == ["E03_S10_red.mp4"]                              # only the end the board lacks, and once


def test_no_scores_without_a_video(client):
    assert client.get("/api/scores/2026-12-03_1900_Test-Game/sheet2").json() == []
