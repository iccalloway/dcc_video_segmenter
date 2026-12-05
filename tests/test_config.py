import datetime as dt

import pytest

from dcc_segmenter import config


def write(tmp_path, text):
    p = tmp_path / "games.toml"
    p.write_text(text)
    return p


def test_draws_and_defaults(tmp_path):
    p = write(tmp_path, '''
[[draw]]
name = "Thu Comp"
start = "2026-12-03T19:00"
sheet = 2
''')
    settings, games = config.load(p)
    assert settings.max_age_days == 21
    (g,) = games
    assert g.sheets == [2] and g.stones_per_end == 16 and g.preroll_min == 15
    assert g.end == dt.datetime(2026, 12, 3, 21, 15)
    assert g.folder == "2026-12-03_1900_Thu-Comp"


def test_settings_override_and_sheet_lists(tmp_path):
    p = write(tmp_path, '''
[settings]
preroll_min = 5
output_dir = "elsewhere"

[[draw]]
name = "Doubles"
start = "2026-12-02T07:00"
sheet = "1,3"
stones_per_end = 10

[[draw]]
name = "All"
start = "2026-12-01T19:00"
sheet = "all"
''')
    settings, games = config.load(p)
    assert str(settings.output_dir) == "elsewhere"
    allg, dbl = games                       # sorted by start
    assert allg.sheets is None
    assert dbl.sheets == [1, 3] and dbl.preroll_min == 5 and dbl.stones_per_end == 10


def test_weekly_league(tmp_path):
    p = write(tmp_path, '''
[[league]]
name = "Tue"
weekday = "tue"
time = "19:00"
sheet = 3
''')
    _, games = config.load(p, now=dt.datetime(2026, 12, 5, 12, 0))   # a Saturday
    assert [g.start.date() for g in games] == [dt.date(2026, 11, 24), dt.date(2026, 12, 1)]


def test_rejects_bad_values(tmp_path):
    with pytest.raises(ValueError):
        config.load(write(tmp_path, '[settings]\noutput_dri = "x"\n'))
    with pytest.raises(ValueError):
        config.load(write(tmp_path, '[[draw]]\nname="x"\nstart="2026-12-01T19:00"\nstones_per_end=8\n'))
