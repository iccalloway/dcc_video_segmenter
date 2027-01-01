import pytest

from dcc_segmenter import replays, scheduler


class Stop(Exception):
    pass


def test_loop_survives_a_failed_run(tmp_path, monkeypatch):
    cfg = tmp_path / "games.toml"
    cfg.write_text('[[draw]]\nname = "x"\nstart = "2026-12-03T19:00"\nsheet = 2\n')
    calls, sleeps = [], []

    def fake_process(path):
        calls.append(path)
        if len(calls) == 1:
            raise RuntimeError("network down")

    def fake_sleep(s):
        sleeps.append(s)
        if len(sleeps) == 2:
            raise Stop

    monkeypatch.setattr(replays, "process", fake_process)
    monkeypatch.setattr(scheduler.time, "sleep", fake_sleep)
    with pytest.raises(Stop):
        scheduler.loop(cfg, interval=600)
    assert len(calls) == 2                      # kept going after the failure
    assert all(540 < s <= 600 for s in sleeps)


def test_loop_rejects_bad_config(tmp_path):
    cfg = tmp_path / "bad.toml"
    cfg.write_text('[settings]\nnot_a_setting = 1\n')
    with pytest.raises(Exception):
        scheduler.loop(cfg)


def test_stream_lookups_stop_when_youtube_refuses(monkeypatch):
    known = {"start": 1, "duration": 9.0, "status": "was_live"}
    asked, saved = [], []
    streams = [(f"v{i}", 1, "was_live") for i in range(30)] + [("old", 2, "was_live")]
    monkeypatch.setattr(replays, "stream_list", lambda channel: streams)
    monkeypatch.setattr(replays, "stream_info", lambda vid, cache: asked.append(vid))
    got = replays.list_streams("", {"old": known}, found=lambda: saved.append(1))
    assert [s["id"] for s in got] == ["old"]                     # what's known is still listed
    assert len(asked) <= replays.MAX_REFUSED + 1 and not saved

    def slow_once(vid, cache):
        if vid == "v0":
            raise replays.subprocess.TimeoutExpired("yt-dlp", 1)
        return known

    monkeypatch.setattr(replays, "stream_info", slow_once)
    assert len(replays.list_streams("", {}, found=lambda: saved.append(1))) == 30 == len(saved)
