import shutil
import stat
import subprocess
import time

import pytest

from dcc_segmenter import config, stopping, videostore

# a stand-in rclone that keeps "remote:path" in a folder
FAKE = """#!/usr/bin/env python3
import json, os, pathlib, shutil, sys
root, a = pathlib.Path({root!r}), sys.argv[1:]
open(root / "calls", "a").write(json.dumps(a) + "\\n")
at = lambda p: root / p.replace(":", "/") if p.startswith("r2:") else pathlib.Path(p)
if (root / "FAIL").exists():
    print('Failed: Get "https://secretkey.example.com/x": refused', file=sys.stderr); sys.exit(1)
if a[0] == "copyto":
    at(a[2]).parent.mkdir(parents=True, exist_ok=True)
    data = at(a[1]).read_bytes()
    at(a[2]).write_bytes(data[:-1] if (root / "SHORT").exists() else data)
elif a[0] == "lsjson":
    print(json.dumps({{"Size": at(a[2]).stat().st_size}}))
elif a[0] == "link":
    print("https://store.example/" + a[1] + "?signed=" + str(len(open(root / "calls").readlines())))
"""


@pytest.fixture
def store(tmp_path, monkeypatch):
    root = tmp_path / "store"
    root.mkdir()
    script = tmp_path / "rclone"
    script.write_text(FAKE.format(root=str(root)))
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(videostore, "RCLONE", str(script))
    monkeypatch.setattr(videostore, "_index_first", shutil.copyfile)
    monkeypatch.setattr(videostore, "seconds", lambda video: 100.0)
    monkeypatch.setattr(videostore, "_links", {})
    monkeypatch.setattr(videostore, "_unreachable", 0.0)
    return root


@pytest.fixture
def sheet(tmp_path):
    d = tmp_path / "games" / "2026-12-03_1900_Test-Game" / "sheet2"
    d.mkdir(parents=True)
    (d / "throws.csv").write_text("end,stone,team,time_s,timestamp,direction,clip,check,flag\n"
                                  "1,1,yellow,10.0,0:10.0,to_scoreboard_end,,,\n")
    (d / "game.mp4").write_bytes(b"the whole game")
    return d


@pytest.fixture
def settings(tmp_path):
    return config.Settings(output_dir=tmp_path / "games", labels_dir=tmp_path / "labels", video_store="r2:videos")


def remote(store):
    return store / "r2" / "videos" / "2026-12-03_1900_Test-Game" / "sheet2" / "game.mp4"


def test_video_is_copied_once_and_kept_on_disk(store, sheet, settings):
    assert videostore.store(sheet, settings)
    assert remote(store).read_bytes() == b"the whole game" == (sheet / "game.mp4").read_bytes()
    assert videostore.up_to_date(sheet) and not list(sheet.glob(".store-*"))
    n = len((store / "calls").read_text().splitlines())
    assert videostore.store(sheet, settings) and videostore.store_pending(settings) == 0
    assert len((store / "calls").read_text().splitlines()) == n
    (sheet / "game.mp4").write_bytes(b"downloaded again")           # a new video is stored again
    assert not videostore.up_to_date(sheet)
    assert videostore.store_pending(settings) == 0 and remote(store).read_bytes() == b"downloaded again"


@pytest.mark.parametrize("trouble", ["FAIL", "SHORT"])
def test_copy_that_fails_or_is_cut_short_doesnt_count(store, sheet, settings, trouble, caplog):
    (store / trouble).touch()
    assert videostore.store_pending(settings) == 1
    assert videostore.stored(sheet) is None and not list(sheet.glob(".store-*"))
    assert "secretkey" not in caplog.text


def test_off_without_the_setting(store, sheet, tmp_path):
    off = config.Settings(output_dir=tmp_path / "games")
    assert not videostore.store(sheet, off) and videostore.store_pending(off) == 0
    assert not (store / "calls").exists()


def test_stored_video_is_at_hand_only_meanwhile(store, sheet, settings):
    with videostore.at_hand(sheet):                                  # on disk: left alone
        pass
    assert (sheet / "game.mp4").exists()
    videostore.store(sheet, settings)
    (sheet / "game.mp4").unlink()
    assert videostore.available(sheet)
    with pytest.raises(RuntimeError), videostore.at_hand(sheet):
        assert (sheet / "game.mp4").read_bytes() == b"the whole game"
        raise RuntimeError
    assert not (sheet / "game.mp4").exists() and remote(store).exists()
    (store / "SHORT").touch()
    with pytest.raises(videostore.StoreError), videostore.at_hand(sheet):
        pass
    assert [f.name for f in sheet.glob("game*")] == []


def test_cancelling_a_copy_leaves_nothing_behind(store, sheet, settings):
    stop = stopping.Stop()
    with stopping.stoppable(stop):
        stop.request()
        with pytest.raises(stopping.Stopped):
            videostore.store(sheet, settings)
    assert videostore.stored(sheet) is None and not list(sheet.glob(".store-*"))


def test_fetched_video_stays_while_someone_else_uses_it(store, sheet, settings):
    videostore.store(sheet, settings)
    (sheet / "game.mp4").unlink()
    with videostore.at_hand(sheet):
        assert videostore.up_to_date(sheet)                          # so it isn't stored again
        with videostore.at_hand(sheet), videostore.unused(sheet) as free:
            assert not free
        assert (sheet / "game.mp4").exists()
    assert not (sheet / "game.mp4").exists()
    with videostore.unused(sheet) as free:
        assert free


def test_link_is_reused_until_its_half_time(store, sheet, settings, monkeypatch):
    videostore.store(sheet, settings)
    first = videostore.link(sheet)
    assert videostore.link(sheet) == first
    now = time.time()
    monkeypatch.setattr(videostore.time, "time", lambda: now + videostore.LINK_HOURS * 1800 + 60)
    assert videostore.link(sheet) != first


def test_web_plays_and_reruns_a_stored_video(store, sheet, settings, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from dcc_segmenter import pipeline
    from dcc_segmenter.web.app import create_app
    seen = []
    monkeypatch.setattr(pipeline, "analyse", lambda video, *a, **k: seen.append(video.read_bytes()))
    c = TestClient(create_app(settings), follow_redirects=False)
    path = f"{sheet.parent.name}/{sheet.name}"
    assert c.get(f"/media/{path}/game.mp4").content == b"the whole game"      # not stored yet
    videostore.store(sheet, settings)
    assert c.get(f"/media/{path}/game.mp4").status_code == 307               # the store comes first
    (store / "FAIL").touch()
    videostore._links.clear()
    assert c.get(f"/media/{path}/game.mp4").content == b"the whole game"      # unless it can't be reached
    n = len((store / "calls").read_text().splitlines())
    assert c.get(f"/media/{path}/game.mp4").status_code == 200
    assert len((store / "calls").read_text().splitlines()) == n              # not tried again at once
    (store / "FAIL").unlink()
    (sheet / "game.mp4").unlink()
    (g,) = c.get("/api/games").json()
    assert g["has_game_video"] and g["video_stored"]
    r = c.get(f"/media/{path}/game.mp4")
    assert r.status_code == 307 and r.headers["location"].startswith("https://store.example/")
    assert r.headers["cache-control"] == "no-store"
    assert c.post(f"/api/games/{path}/rerun").status_code == 202
    for _ in range(200):
        if c.get("/api/jobs").json()[0]["status"] not in ("queued", "running"):
            break
        time.sleep(0.02)
    assert c.get("/api/jobs").json()[0]["status"] == "done" and seen == [b"the whole game"]
    assert not (sheet / "game.mp4").exists()
    (store / "FAIL").touch()
    videostore._links.clear()
    assert c.get(f"/media/{path}/game.mp4").status_code == 502
    (sheet / "video.json").unlink()
    assert c.get(f"/media/{path}/game.mp4").status_code == 404


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_index_is_moved_to_the_front(tmp_path):
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=10:duration=4",
                    "-pix_fmt", "yuv420p", str(a)], check=True)
    videostore._index_first(a, b)
    before, after = a.read_bytes(), b.read_bytes()
    assert before.index(b"moov") > before.index(b"mdat") and after.index(b"moov") < after.index(b"mdat")


def test_setting_is_read(tmp_path):
    f = tmp_path / "c.toml"
    f.write_text('[settings]\nvideo_store = "r2:dcc-games"\n')
    assert config.load(f)[0].video_store == "r2:dcc-games"


def test_older_configs_with_the_drive_upload_still_work(tmp_path, caplog):
    f = tmp_path / "c.toml"
    f.write_text('[settings]\nupload = "gdrive:DCC Clips"\nupload_video = true\npreroll_min = 5\n')
    assert config.load(f)[0].preroll_min == 5 and "upload and upload_video" in caplog.text
    f.write_text('[settings]\nuplod = "x"\n')
    with pytest.raises(ValueError, match="uplod"):
        config.load(f)
