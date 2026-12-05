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
