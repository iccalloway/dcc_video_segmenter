import shutil
import subprocess
import sys

import pytest

from dcc_segmenter import config, progress, replays, stopping, videostore
from dcc_segmenter.features import FeatureTrack, FrameFeature, compute
from dcc_segmenter.io.calibration import Calibration
from dcc_segmenter.io.video import GameVideo


@pytest.fixture
def said():
    out = []
    with progress.reporting(lambda stage, part: out.append((stage, round(part, 3)))):
        yield out


def test_parts_count_within_their_stage(said):
    progress.at(0.5)                                     # before the first stage
    progress.stage("throws")
    with progress.part(0.5, 1), progress.part(0, 0.5):
        assert list(progress.each("ab")) == ["a", "b"]
    progress.stage("clips")
    progress.at(7)
    assert said == [("throws", 0), ("throws", 0.5), ("throws", 0.5), ("throws", 0.5), ("throws", 0.625), ("throws", 0.75),
                    ("throws", 1), ("clips", 0), ("clips", 1)]


def test_nothing_happens_when_nobody_asks():
    assert not progress.wanted()
    progress.stage("throws")
    with progress.part(0, 1):
        progress.at(0.5)
        assert list(progress.each([1])) == [1]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_reading_a_video_says_how_far_it_is(said, tmp_path):
    from fractions import Fraction
    f = tmp_path / "a.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=5:duration=40", str(f)], check=True)

    class Feature(FrameFeature):
        def __init__(self, name, rate):
            self.name, self.rate = name, Fraction(rate)
        decode = lambda self, video: (self.rate, (16, 9), True)
        init = update = lambda self, *a: None
    Feature.finalize = lambda self: FeatureTrack([], [], [])
    progress.stage("throws")
    with GameVideo(f) as v:
        compute(v, Calibration(), [Feature("fast", 1), Feature("slow", Fraction(1, 5))])
    parts = [p for _, p in said]
    assert parts == sorted(parts) and parts[-1] == 1
    assert {0.167, 0.333, 0.5, 0.667, 0.75, 0.833} <= set(parts)


def test_download_goes_by_its_size(said, tmp_path, monkeypatch):
    writes = ("import sys, time; f = open(sys.argv[sys.argv.index('-o') + 1], 'wb')\n"
              "for _ in range(4): f.write(bytes(250_000)); f.flush(); time.sleep(0.3)")
    monkeypatch.setattr(replays, "YTDLP", [sys.executable, "-c", writes])
    with stopping.stoppable(stopping.Stop()):
        replays.download("x", {"start": 0, "duration": 99}, 0, 2_000_000 / replays.BYTES_PER_S, tmp_path / "game.mp4")
    parts = [p for s, p in said if s == "download"]
    assert parts == sorted(parts) and 0.1 < max(parts) <= 0.5 and (tmp_path / "game.mp4").exists()


def test_store_goes_by_what_rclone_says(said, tmp_path, monkeypatch):
    script = tmp_path / "rclone"
    (tmp_path / "said.py").write_text("""import json, pathlib, sys, time
a = sys.argv[1:]
log = pathlib.Path(a[a.index('--log-file') + 1]).open('a')
for n in (1, 3):
    log.write(json.dumps({'level': 'notice', 'stats': {'bytes': n, 'totalBytes': 4}}) + '\\n{"cut'); log.flush(); time.sleep(0.5)
    log.write('off\\n')
log.write(json.dumps({'level': 'error', 'msg': 'refused by https://key.example.com/x?sig=1'}) + '\\n')
sys.exit(a[1] == 'bad')
""")
    script.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{tmp_path}/said.py" "$@"\n')
    script.chmod(0o755)
    monkeypatch.setattr(videostore, "RCLONE", str(script))
    progress.stage("store")
    with stopping.stoppable(stopping.Stop()):
        videostore._copy("good", "there", tmp_path / "log")
        assert {("store", 0.25), ("store", 0.75)} <= set(said)
        with pytest.raises(videostore.StoreError, match="refused by <address>"):
            videostore._copy("bad", "there", tmp_path / "log")


def test_job_shows_its_stages(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    import threading
    import time
    from fastapi.testclient import TestClient
    from dcc_segmenter.web.app import create_app
    go = [threading.Event(), threading.Event()]

    def process(*a, **k):
        progress.stage("throws")
        progress.at(0.4)
        progress.at(0.2)                                 # never back
        go[0].wait(5)
        progress.stage("clips")
        go[1].wait(5)
        return True
    monkeypatch.setattr(replays, "stream_list", lambda *a: [])
    monkeypatch.setattr(replays, "process_game", process)
    for store, stages in (("", ["replay", "download", "throws", "clips"]),
                          ("r2:x", ["replay", "download", "throws", "clips", "store"])):
        c = TestClient(create_app(config.Settings(output_dir=tmp_path, video_store=store)))
        for g in go:
            g.clear()
        c.post("/api/jobs", json={"start": "2026-12-03T19:00", "sheet": 1})
        job = lambda: c.get("/api/activity").json()["streams"][0]

        def until(ok):
            end = time.time() + 5
            while not ok(job()) and time.time() < end:
                time.sleep(0.01)
            return job()
        j = until(lambda j: j["stage"] == "throws" and j["part"])
        assert (j["stages"], j["stage"], j["part"]) == (stages, "throws", 0.4)
        go[0].set()
        j = until(lambda j: j["stage"] == "clips")
        assert (j["stage"], j["part"]) == ("clips", 0)
        go[1].set()
        assert until(lambda j: j["status"] == "done")["status"] == "done"


@pytest.mark.parametrize("stored", [True, False])
def test_a_rerun_is_done_once_its_video_is_stored(tmp_path, monkeypatch, stored):
    pytest.importorskip("fastapi")
    from dcc_segmenter import pipeline
    from dcc_segmenter.web import app
    d = tmp_path / "2026-12-03_1900_x" / "sheet1"
    d.mkdir(parents=True)
    (d / "game.mp4").write_bytes(b"x")
    state = app.State(config.Settings(output_dir=tmp_path, video_store="r2:x"))
    job = app.Job(1, "x", "2026-12-03T19:00", 1, 16, 0, 0, rerun=True, status="running", game_id="2026-12-03_1900_x/sheet1")
    during = []

    def store(*a):
        during.append(job.status)
        if stored:
            monkeypatch.setattr(videostore, "up_to_date", lambda d: True)
    monkeypatch.setattr(pipeline, "analyse", lambda *a, **k: None)
    monkeypatch.setattr(videostore, "store", store)
    state._run(job)
    assert during == ["running"] and job.status == "done"
    assert job.message == ("finished" if stored else "finished, but its video isn't stored yet")
