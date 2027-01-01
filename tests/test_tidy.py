"""Clips made on demand, and the clean-up that makes them necessary."""
import json
import os
import shutil
import subprocess
import time
import zipfile
from contextlib import nullcontext
from io import BytesIO

import pytest

from dcc_segmenter import clips, config, output, pipeline, tidy, upload, videostore
from dcc_segmenter.model import Game, Throw

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
LONG_AGO = time.time() - 30 * 86400


@pytest.fixture(scope="module")
def footage(tmp_path_factory):
    f = tmp_path_factory.mktemp("footage") / "game.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=5:duration=130", "-g", "25",
                    "-pix_fmt", "yuv420p", str(f)], check=True)
    return f


@pytest.fixture
def sheet(tmp_path, footage, monkeypatch):
    """A processed game, stored long ago. The store is a folder."""
    d = tmp_path / "games" / "2026-12-03_1900_Test-Game" / "sheet2"
    d.mkdir(parents=True)
    shutil.copy(footage, d / "game.mp4")
    throws = [Throw(t=t, toward="to_scoreboard_end", end=1, stone=i + 1, colour=c)
              for i, (t, c) in enumerate([(10, "red"), (40, "yellow"), (80, "red")])]
    game = Game(d / "game.mp4", 16, throws)
    output.export_clips(game, d / "clips")
    pipeline.write_csv(game, d / "throws.csv")
    there = tmp_path / "stored.mp4"
    shutil.copy(footage, there)
    s = (d / "game.mp4").stat()
    (d / "video.json").write_text(json.dumps({
        "remote": "r2:x/game.mp4", "bytes": s.st_size, "seconds": 130.0, "local": [s.st_size, s.st_mtime_ns], "time": LONG_AGO}))
    for f in [d / "throws.csv", *(d / "clips").iterdir()]:
        os.utime(f, (LONG_AGO, LONG_AGO))
    monkeypatch.setattr(videostore, "link", lambda d: str(there))
    monkeypatch.setattr(videostore, "_rclone", lambda *a, **k: json.dumps({"Size": there.stat().st_size}))
    monkeypatch.setattr(pipeline, "board_cards", lambda d: [])
    return d


@pytest.fixture
def settings(tmp_path):
    return config.Settings(output_dir=tmp_path / "games", labels_dir=tmp_path / "labels", video_store="r2:x", keep_days=14)


def contents(d):
    return {f.name: f.read_bytes() for f in (d / "clips").iterdir()}


def test_clean_up_and_the_same_clips_again(sheet, settings):
    before = contents(sheet)
    assert len(before) == 3
    assert tidy.tidy_all(settings, dry_run=True) > 0 and contents(sheet) == before
    assert tidy.tidy_all(settings) > 0
    assert not (sheet / "game.mp4").exists() and not contents(sheet) and (sheet / "throws.csv").exists()
    assert clips.available(sheet, "E01_S02_yellow.mp4")
    clips.all_at_hand(sheet)
    assert contents(sheet) == before                                # byte for byte
    assert tidy.tidy_all(settings) == 0                             # used just now, so they stay
    assert not list(sheet.glob(".clip-*"))
    with pytest.raises(FileNotFoundError):
        clips.at_hand(sheet / "clips" / "E09_S09_red.mp4")


@pytest.mark.parametrize("why", ["off", "recent", "changed", "not uploaded", "not stored", "another video",
                                 "cut short", "broken", "in use", "held"])
def test_nothing_goes_unless_all_is_well(sheet, settings, tmp_path, why):
    info, hold = json.loads((sheet / "video.json").read_text()), lambda d: nullcontext(why != "held")
    if why == "off":
        settings.keep_days = 0
    elif why == "recent":
        (sheet / "video.json").write_text(json.dumps({**info, "time": time.time()}))
    elif why == "changed":
        os.utime(sheet / "throws.csv")
    elif why == "not uploaded":
        settings.upload = "gdrive:DCC"
    elif why == "not stored":
        (sheet / "video.json").unlink()
    elif why == "another video":
        os.utime(sheet / "game.mp4")
    elif why == "cut short":
        (tmp_path / "stored.mp4").write_bytes((tmp_path / "stored.mp4").read_bytes()[:-9])
    elif why == "broken":
        (tmp_path / "stored.mp4").write_bytes(b"\0" * info["bytes"])
    before = contents(sheet)
    with videostore.at_hand(sheet) if why == "in use" else nullcontext():
        assert tidy.tidy_all(settings, hold=hold) == 0
    assert (sheet / "game.mp4").exists() and contents(sheet) == before


def test_throw_corrected_while_its_clip_is_cut(sheet, settings, monkeypatch):
    tidy.tidy_all(settings)
    cut = clips._cut

    def corrected(d, window, dest):
        cut(d, window, dest)
        (d / "throws.csv").write_text((d / "throws.csv").read_text().replace(",40.0,", ",50.0,"))
    monkeypatch.setattr(clips, "_cut", corrected)
    with pytest.raises(videostore.StoreError, match="corrected"):
        clips.at_hand(sheet / "clips" / "E01_S02_yellow.mp4")
    assert not contents(sheet)


def test_upload_makes_removed_clips_first(sheet, settings, tmp_path, monkeypatch):
    """rclone sync would otherwise delete them from Drive as well."""
    tidy.tidy_all(settings)
    seen = tmp_path / "seen"
    script = tmp_path / "rclone"
    script.write_text(f'#!/bin/sh\nls "$2/clips" > "{seen}"\n')
    script.chmod(0o755)
    monkeypatch.setattr(upload, "RCLONE", str(script))
    settings.upload = "gdrive:DCC"
    assert upload.upload_sheet(sheet, settings) and len(seen.read_text().split()) == 3
    seen.unlink()
    shutil.rmtree(sheet / "clips")

    def unreachable(d):
        raise videostore.StoreError("can't be reached")
    monkeypatch.setattr(videostore, "link", unreachable)
    assert not upload.upload_sheet(sheet, settings) and not seen.exists()


def test_web_makes_clips_when_asked(sheet, settings, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from dcc_segmenter.web.app import create_app
    before = contents(sheet)
    tidy.tidy_all(settings)
    c = TestClient(create_app(settings))
    path = f"{sheet.parent.name}/{sheet.name}"
    (g,) = c.get("/api/games").json()
    assert g["has_game_video"] and not g["video_on_disk"] and g["clips"] == 3
    assert c.get(f"/media/{path}/clips/E01_S01_red.mp4?download=true").content == before["E01_S01_red.mp4"]
    assert c.get(f"/media/{path}/clips/E07_S01_red.mp4").status_code == 404
    z = zipfile.ZipFile(BytesIO(c.get(f"/api/games/{path}/export.zip").content))
    assert {n.split("/")[1]: z.read(n) for n in z.namelist() if n.endswith("mp4")} == before
    (d,) = [d for d in c.get("/api/activity").json()["downloads"] if d["label"] == "game"]
    assert (d["status"], d["done"], d["total"]) == ("done", 3, 3) and d["sent"] == d["size"]
