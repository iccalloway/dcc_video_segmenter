"""With the real rclone, and a folder as the store."""
import shutil
import time

import pytest

from dcc_segmenter import backup, config, videostore

pytestmark = pytest.mark.skipif(not shutil.which("rclone"), reason="needs rclone")
GAME = "2026-12-03_1900_Test-Game"


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("RCLONE_CONFIG", str(tmp_path / "rclone.conf"))
    (tmp_path / "rclone.conf").write_text(f"[r2]\ntype = alias\nremote = {tmp_path / 'store'}\n")
    (tmp_path / "store").mkdir()
    d = tmp_path / "games" / GAME / "sheet2"
    for name, text in {"throws.csv": "throws", "detected.csv": "d", "video.json": "{}", "review.jpg": "picture", "game.mp4": "big",
                       "upload.json": "{}", "clips/E01_S01_red.mp4": "big", "features/motion.npz": "big", "motion.npy": "big",
                       "shots/shots.json": "shots", "shots/over_red.png": "big", "../DONE": "", "../../leagues.json": "leagues", "../../cancelled_leagues.json": "off",
                       "../../logs/streams.json": "list", "../../../labels/x__sheet2.csv": "labels"}.items():
        (d / name).parent.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(text)
    return config.Settings(output_dir=tmp_path / "games", labels_dir=tmp_path / "labels", video_store="r2:")


def files(root):
    return {f.relative_to(root).as_posix(): f.read_text() for f in root.rglob("*") if f.is_file()}


KEPT = {"leagues.json": "leagues", "cancelled_leagues.json": "off", f"{GAME}/DONE": "", **{f"{GAME}/sheet2/{n}": t for n, t in {
    "throws.csv": "throws", "detected.csv": "d", "video.json": "{}", "review.jpg": "picture", "shots/shots.json": "shots"}.items()}}


def test_backup_and_restore_on_a_new_server(settings, tmp_path):
    store = tmp_path / "store"
    assert backup.back_up(settings, dry_run=True) and not files(store)
    assert backup.back_up(settings)
    assert files(store / "results" / "games") == KEPT
    assert files(store / "results" / "labels") == {"x__sheet2.csv": "labels"}
    assert not (store / "replaced").exists()
    shutil.rmtree(tmp_path / "games")
    shutil.rmtree(tmp_path / "labels")
    assert backup.restore(settings) == []
    assert files(tmp_path / "games") == KEPT and files(tmp_path / "labels") == {"x__sheet2.csv": "labels"}


def test_earlier_versions_are_kept_and_nothing_is_deleted(settings, tmp_path):
    backup.back_up(settings)
    labels = tmp_path / "labels" / "x__sheet2.csv"
    labels.write_text("LABELS")                                      # the same size
    (tmp_path / "games" / "leagues.json").unlink()
    assert backup.back_up(settings)
    store = tmp_path / "store"
    assert files(store / "results" / "labels") == {"x__sheet2.csv": "LABELS"}
    assert list(files(store / "replaced").values()) == ["labels"]
    assert (store / "results" / "games" / "leagues.json").exists()


def test_restore_leaves_what_differs_unless_told(settings, tmp_path):
    backup.back_up(settings)
    labels = tmp_path / "labels" / "x__sheet2.csv"
    labels.write_text("newer work")
    (tmp_path / "games" / "leagues.json").unlink()
    assert backup.restore(settings) == ["labels/x__sheet2.csv"]
    assert labels.read_text() == "newer work" and (tmp_path / "games" / "leagues.json").exists()
    assert backup.restore(settings, replace=True) == []
    assert sorted(files(tmp_path / "labels").values()) == ["labels", "newer work"] and labels.read_text() == "labels"
    assert len(list((tmp_path / "labels").glob("*__*.csv"))) == 1     # the one kept isn't taken for another game's


def test_state_changes_only_with_what_is_backed_up(settings, tmp_path):
    before, d = backup.state(settings), tmp_path / "games" / GAME / "sheet2"
    (d / "clips" / "E01_S02_red.mp4").write_text("new")
    (tmp_path / "games" / "logs" / "streams.json").write_text("newer list")
    assert backup.state(settings) == before
    (tmp_path / "labels" / "x__sheet2.csv").write_text("corrected")
    assert backup.state(settings) != before


def test_web_backs_up_after_a_change(settings, tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from dcc_segmenter.web import app
    monkeypatch.setattr(app, "BACKUP_EVERY", 0.05)
    calls = []
    monkeypatch.setattr(backup, "back_up", lambda s: calls.append(1) or len(calls) != 1)      # the first one fails
    app.create_app(settings)
    until = time.time() + 5
    while len(calls) < 2 and time.time() < until:
        time.sleep(0.02)
    time.sleep(0.3)
    assert len(calls) == 2
    (tmp_path / "labels" / "x__sheet2.csv").write_text("corrected")
    time.sleep(0.5)
    assert len(calls) == 3


def test_failure_is_reported(settings, tmp_path, caplog):
    settings.video_store = "nowhere:x"
    assert not backup.back_up(settings) and "failed" in caplog.text
    with pytest.raises(videostore.StoreError):
        backup.restore(settings)


def test_backup_command_includes_where_the_videos_are(settings, tmp_path, monkeypatch):
    from dcc_segmenter import cli
    f = tmp_path / "c.toml"
    f.write_text(f'[settings]\noutput_dir = "{settings.output_dir}"\nlabels_dir = "{settings.labels_dir}"\nvideo_store = "r2:"\n')
    marker = tmp_path / "games" / GAME / "sheet2" / "video.json"
    monkeypatch.setattr(videostore, "store_pending", lambda *a, **k: marker.write_text("stored") and 0)
    monkeypatch.setattr("sys.argv", ["dcc-segment", "backup", str(f)])
    assert not cli.main()
    assert files(tmp_path / "store" / "results" / "games")[f"{GAME}/sheet2/video.json"] == "stored"
