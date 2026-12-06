import json
import os
import time
from pathlib import Path

import pytest

from dcc_segmenter import config, upload


@pytest.fixture
def games(tmp_path):
    """Two processed sheets in a fake output folder."""
    out = tmp_path / "games"
    for folder in ("2026-12-03_1900_Thursday", "2026-12-02_0700_Doubles"):
        d = out / folder / "sheet2"
        (d / "clips").mkdir(parents=True)
        (d / "throws.csv").write_text("end,stone\n1,1\n")
        (d / "clips" / "E01_S01_red.mp4").write_bytes(b"x")
        (d / "game.mp4").write_bytes(b"x")
    return out


@pytest.fixture
def rclone(tmp_path, monkeypatch):
    """Stand-in rclone: records each call's arguments; exits 1 if FAIL exists."""
    calls = tmp_path / "calls.jsonl"
    fail = tmp_path / "FAIL"
    script = tmp_path / "rclone"
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys, pathlib\n"
        f"open({str(calls)!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "if sys.argv[1] == 'listremotes':\n"
        "    print('gdrive:  drive\\nbox:     box'); sys.exit(0)\n"
        # like Drive: --stat on a folder has no ID; its parent's listing does
        "if sys.argv[1] == 'lsjson' and '--stat' in sys.argv:\n"
        "    print(json.dumps({'Path': '', 'Name': '', 'IsDir': True})); sys.exit(0)\n"
        "if sys.argv[1] == 'lsjson':\n"
        "    print(json.dumps([{'Name': n, 'IsDir': True, 'ID': 'F1D'}\n"
        "                      for n in ('sheet2', 'x', 'DCC Clips')])); sys.exit(0)\n"
        f"if pathlib.Path({str(fail)!r}).exists():\n"
        "    print('Failed to sync: directory not found', file=sys.stderr); sys.exit(1)\n")
    script.chmod(0o755)
    monkeypatch.setattr(upload, "RCLONE", str(script))

    class R:
        def calls(self):
            every = [json.loads(x) for x in calls.read_text().splitlines()] if calls.exists() else []
            return [c for c in every if c[0] == "sync"]

        def fail(self, on=True):
            fail.touch() if on else fail.unlink(missing_ok=True)
    return R()


def settings(out, **kw):
    return config.Settings(output_dir=out, upload="gdrive:DCC Clips/", **kw)


def test_filter_skips_game_video_unless_asked():
    assert "+ /game.mp4" not in upload.files_filter(False)
    assert "+ /game.mp4" in upload.files_filter(True)
    assert upload.files_filter(False)[-1] == "- **"


def test_upload_sheet_mirrors_to_game_folder(games, rclone):
    d = games / "2026-12-03_1900_Thursday" / "sheet2"
    assert upload.upload_sheet(d, settings(games))
    (args,) = rclone.calls()
    assert args[:3] == ["sync", str(d), "gdrive:DCC Clips/2026-12-03_1900_Thursday/sheet2"]
    info = upload.status(d)
    assert info["remote"] == "gdrive:DCC Clips/2026-12-03_1900_Thursday/sheet2"
    assert info["clips"] == 1


def test_failed_upload_leaves_no_marker(games, rclone):
    rclone.fail()
    d = games / "2026-12-03_1900_Thursday" / "sheet2"
    assert not upload.upload_sheet(d, settings(games))
    assert upload.status(d) is None


def test_reanalysed_sheet_counts_as_not_uploaded(games, rclone):
    d = games / "2026-12-03_1900_Thursday" / "sheet2"
    upload.upload_sheet(d, settings(games))
    later = time.time() + 5
    os.utime(d / "throws.csv", (later, later))
    assert upload.status(d) is None


def test_pending_uploads_only_new_and_retries_failures(games, rclone):
    s = settings(games)
    rclone.fail()
    assert upload.upload_pending(s) == 2
    rclone.fail(False)
    assert upload.upload_pending(s) == 0
    assert len(rclone.calls()) == 4                 # 2 failed + 2 retried
    upload.upload_pending(s)
    assert len(rclone.calls()) == 4                 # nothing new
    upload.upload_pending(s, only="doubles", force=True)
    assert len(rclone.calls()) == 5


def test_no_destination_means_no_upload(games, rclone):
    assert upload.upload_pending(config.Settings(output_dir=games)) == 0
    assert rclone.calls() == []


def test_config_reads_upload_settings(tmp_path):
    cfg = tmp_path / "c.toml"
    cfg.write_text('[settings]\nupload = "gdrive:DCC"\nupload_video = true\n')
    s, _ = config.load(cfg)
    assert (s.upload, s.upload_video) == ("gdrive:DCC", True)


def test_upload_keeps_drive_folder_link(games, rclone):
    d = games / "2026-12-03_1900_Thursday" / "sheet2"
    upload.upload_sheet(d, settings(games))
    assert upload.status(d)["link"] == "https://drive.google.com/drive/folders/F1D"


def test_drive_links_come_from_the_parent_listing(rclone):
    assert upload.web_link("gdrive:DCC/x").endswith("/F1D")
    assert upload.web_link("gdrive:DCC Clips/").endswith("/F1D")   # top level
    assert upload.web_link("gdrive:DCC/missing") == ""
    assert upload.web_link("gdrive:") == ""
    assert upload.web_link("box:DCC/x") == ""                      # not Drive


def test_missing_links_are_added(games, rclone):
    d = games / "2026-12-03_1900_Thursday" / "sheet2"
    upload.upload_sheet(d, settings(games))
    info = upload.status(d)
    (d / upload.MARKER).write_text(json.dumps({k: v for k, v in info.items() if k != "link"}))
    assert upload.add_missing_links(games) == 1
    assert upload.status(d)["link"].endswith("/F1D")
    assert upload.status(d)["time"] == info["time"]       # still counts as uploaded
    assert upload.add_missing_links(games) == 0
