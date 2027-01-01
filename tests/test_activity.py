"""What the activity list shows, and cancelling it."""
import io
import subprocess
import sys
import threading
import time
import zipfile

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from dcc_segmenter import config, replays, shots, stopping  # noqa: E402
from dcc_segmenter.web.activity import Cancelled, Downloads  # noqa: E402
from dcc_segmenter.web.app import create_app  # noqa: E402

GAME = "2026-12-03_1900_Test-Game/sheet2"
CLIPS = [f"E01_S0{n}_yellow.mp4" for n in range(1, 6)]


def until(ok, seconds=5):
    end = time.monotonic() + seconds
    while not (r := ok()):
        assert time.monotonic() < end, "took too long"
        time.sleep(0.01)
    return r


@pytest.fixture
def client(tmp_path):
    d = tmp_path / GAME
    (d / "clips").mkdir(parents=True)
    (d / "throws.csv").write_text("end,stone,team,time_s,timestamp,direction,clip,check,flag\n" + "".join(
        f"1,{n},yellow,{n * 60}.0,{n}:00.0,to_scoreboard_end,{c},,\n" for n, c in enumerate(CLIPS, 1)))
    for c in CLIPS:
        (d / "clips" / c).write_bytes(b"\0" * 1000)
    return TestClient(create_app(config.Settings(output_dir=tmp_path)))


# ---------------------------------------------------------------- stopping
def test_a_program_is_stopped_with_the_ones_it_started(tmp_path):
    mark = tmp_path / "still-here"
    child = f"import time; time.sleep(1.5); open({str(mark)!r}, 'w')"
    parent = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}])"
    stop = stopping.Stop()
    threading.Timer(0.5, stop.request).start()
    t = time.monotonic()
    with pytest.raises(stopping.Stopped), stopping.stoppable(stop):
        stopping.run([sys.executable, "-c", parent])
    assert time.monotonic() - t < 1.4
    time.sleep(1.5)
    assert not mark.exists()


def test_run_is_otherwise_like_subprocess_run():
    with stopping.stoppable(stopping.Stop()):
        assert stopping.run([sys.executable, "-c", "print('x')"], capture_output=True, text=True).stdout == "x\n"
        with pytest.raises(subprocess.CalledProcessError):
            stopping.run([sys.executable, "-c", "raise SystemExit(3)"], check=True)
        with pytest.raises(subprocess.TimeoutExpired):
            stopping.run([sys.executable, "-c", "import time; time.sleep(9)"], timeout=0.3)
    stopping.check()                                     # nothing to stop outside


def test_protected_work_is_finished():
    stop = stopping.Stop()
    with stopping.stoppable(stop):
        with stopping.protected():
            assert not stop.request() and not stop.possible
            stopping.check()
        assert stop.kept and stop.request()
        with pytest.raises(stopping.Stopped), stopping.protected():
            pytest.fail("began after it was cancelled")


# ---------------------------------------------------------------- streams
def streams(client):
    return client.get("/api/activity").json()["streams"]


def submit(client, sheet, **more):
    return client.post("/api/jobs", json={"start": "2026-12-03T19:00", "sheet": sheet, "name": "Test Game", **more}).json()


@pytest.fixture
def slow(client, tmp_path, monkeypatch):
    """Processing that writes files, then waits to be stopped."""
    def process(g, *a, **k):
        d = tmp_path / g.folder / f"sheet{g.sheets[0]}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "game.mp4").write_bytes(b"new")
        (d / "source.json").write_text('{"name": "new"}')
        until(lambda: stopping.check())
    monkeypatch.setattr(replays, "stream_list", lambda *a: [])
    monkeypatch.setattr(replays, "process_game", process)
    return client


def test_cancelled_streams_leave_nothing_behind(slow, tmp_path):
    a, b = submit(slow, 1), submit(slow, 3)
    until(lambda: (tmp_path / a["game_id"] / "source.json").exists())
    assert [(j["status"], j["can_cancel"]) for j in streams(slow)] == [("queued", True), ("running", True)]
    for job in (b, a):
        assert slow.delete(f"/api/activity/streams/{job['id']}").status_code == 202
    until(lambda: [j["status"] for j in streams(slow)] == ["cancelled", "cancelled"])
    assert not (tmp_path / a["game_id"]).exists() and not (tmp_path / b["game_id"]).exists()
    assert slow.get(f"/api/games/{GAME}").status_code == 200           # another sheet of the same draw
    assert slow.delete("/api/activity/streams/99").status_code == 404


def test_cancelling_a_redo_keeps_the_earlier_result(slow, tmp_path):
    d = tmp_path / GAME
    (d / "source.json").write_text('{"name": "old"}')
    before = (d / "throws.csv").read_text()
    job = submit(slow, 2, redo=True)
    until(lambda: (d / "game.mp4").exists() and "new" in (d / "source.json").read_text())
    slow.delete(f"/api/activity/streams/{job['id']}")
    until(lambda: streams(slow)[0]["status"] == "cancelled")
    assert (d / "source.json").read_text() == '{"name": "old"}' and not (d / "game.mp4").exists()
    assert (d / "throws.csv").read_text() == before and len(list((d / "clips").iterdir())) == 5


def test_results_being_written_cant_be_cancelled(client, tmp_path, monkeypatch):
    go, inside = threading.Event(), threading.Event()

    def process(g, *a, **k):
        with stopping.protected():
            inside.set()
            go.wait(5)
        stopping.check()                                 # the upload
        return True
    monkeypatch.setattr(replays, "stream_list", lambda *a: [])
    monkeypatch.setattr(replays, "process_game", process)
    job = submit(client, 1)
    inside.wait(5)
    assert not streams(client)[0]["can_cancel"]
    assert client.delete(f"/api/activity/streams/{job['id']}").status_code == 409
    go.set()
    until(lambda: streams(client)[0]["status"] == "done")


# ---------------------------------------------------------------- analyses
def analyses(client):
    return client.get("/api/activity").json()["analyses"]


@pytest.fixture
def step(monkeypatch):
    """Analyses that each wait for step.release(); step.seen: the clips, in order."""
    gate = threading.Semaphore(0)
    gate.seen = []

    def analyse(sheet, throws, i):
        gate.seen.append(throws[i].clip)
        gate.acquire(timeout=5)
        if throws[i].stone == 2:
            raise ValueError("too short")
        return {"thrown": None, "gone": []}
    monkeypatch.setattr(shots, "analyse", analyse)
    yield gate
    for _ in range(50):
        gate.release()


def test_analyses_queue_up_and_a_single_throw_goes_first(client, step):
    url = f"/api/shots/{GAME}"
    assert client.post(url, json={"clips": CLIPS[:3], "label": "end 1"}).status_code == 202
    until(lambda: step.seen == CLIPS[:1])
    assert client.post(url, json={"clips": CLIPS[:3]}).status_code == 409           # they're waiting already
    assert client.post(url, json={"clips": CLIPS[2:4]}).json()["total"] == 1        # of which one is
    assert client.post(url, json={"clips": ["nope.mp4"]}).status_code == 404
    for _ in range(4):
        step.release()
    until(lambda: not any(b["can_cancel"] for b in analyses(client)))
    assert step.seen == [CLIPS[0], CLIPS[3], CLIPS[1], CLIPS[2]]
    one, end = analyses(client)
    assert one["status"] == "done"
    assert (end["status"], end["done"], end["failed"]) == ("failed", 3, {CLIPS[1]: "too short"})
    assert set(client.get(url).json()["shots"]) == {CLIPS[0], CLIPS[2], CLIPS[3]}


def test_cancelled_analyses_finish_the_throw_they_are_at(client, step):
    b = client.post(f"/api/shots/{GAME}", json={"clips": CLIPS}).json()
    until(lambda: step.seen)
    client.delete(f"/api/activity/analyses/{b['id']}")
    assert analyses(client)[0]["cancelling"]
    step.release()
    until(lambda: analyses(client)[0]["status"] == "cancelled")
    assert step.seen == CLIPS[:1] and analyses(client)[0]["done"] == 1
    assert set(client.get(f"/api/shots/{GAME}").json()["shots"]) == {CLIPS[0]}


def test_a_waiting_throw_is_found_again_after_a_correction(client, step, tmp_path):
    client.post(f"/api/shots/{GAME}", json={"clips": [CLIPS[0], CLIPS[2]]})
    until(lambda: step.seen)
    d = tmp_path / GAME
    (d / "clips" / CLIPS[2]).rename(d / "clips" / "E01_S07_red.mp4")
    f = d / "throws.csv"
    f.write_text(f.read_text().replace("1,3,yellow", "1,7,red").replace(CLIPS[2], "E01_S07_red.mp4"))
    step.release()
    until(lambda: step.seen == [CLIPS[0], "E01_S07_red.mp4"])


# ---------------------------------------------------------------- downloads
def test_downloads_are_listed(client):
    r = client.get(f"/api/games/{GAME}/export.zip", params={"clips": ",".join(CLIPS[:2]), "label": "end 1"})
    assert len(zipfile.ZipFile(io.BytesIO(r.content)).namelist()) == 3
    (d,) = client.get("/api/activity").json()["downloads"]
    assert (d["status"], d["label"], d["done"], d["total"], d["size"], d["sent"]) == ("done", "end 1", 2, 2, 2000, 2000)


def test_a_single_clip_is_listed_too(client):
    r = client.get(f"/media/{GAME}/clips/{CLIPS[0]}", params={"download": "true"})
    assert len(r.content) == int(r.headers["content-length"]) == 1000
    assert CLIPS[0] in r.headers["content-disposition"]
    (d,) = client.get("/api/activity").json()["downloads"]
    assert (d["status"], d["label"], d["done"], d["total"]) == ("done", f"throw {CLIPS[0]}", 1, 1)
    client.get(f"/media/{GAME}/clips/{CLIPS[0]}")        # only watched
    assert len(client.get("/api/activity").json()["downloads"]) == 1


def test_downloads_can_be_cancelled_and_abandoned(tmp_path):
    f = tmp_path / "a.mp4"
    f.write_bytes(b"\0" * 30)
    downloads = Downloads()

    def start():
        return downloads.send(GAME, "Test", 2, "game", [f], iter([b"\0" * 10] * 3))
    data = start()
    next(data)
    downloads.cancel(1)
    with pytest.raises(Cancelled):                       # so the browser doesn't take it for the whole file
        next(data)
    data = start()
    next(data)
    data.close()                                         # the browser went away
    assert [d["status"] for d in downloads.view()] == ["cancelled", "cancelled"]
