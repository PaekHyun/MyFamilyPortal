"""여행 잠금 + 엑셀 내보내기 왕복 테스트."""
import shutil
from datetime import date as _date
from pathlib import Path

import pytest

from app import config, db
from app.trip import export_xlsx, xlsx_import


@pytest.fixture()
def fam_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "portal.db")
    monkeypatch.setattr(config, "_LOCAL_FILES", tmp_path / "files")
    config.ensure_dirs()
    db.migrate()
    return tmp_path


def _seed_trip():
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO trips(title, start_date, end_date, trip_type, source, locked, memo, created_at) "
            "VALUES ('2026. 12. 30 ~12.31 제주여행','2026-12-30','2026-12-31','domestic','manual',0,'메모 한 줄',?)",
            ("2026-12-01T00:00:00",))
        tid = cur.lastrowid
        c.execute("INSERT INTO trip_activities(trip_id, day_index, date, time_slot, category, title, detail, place_link, price, sort_order, created_at) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (tid, 1, "2026-12-30", "09:00", "food", "흑돼지집", "점심", "https://example.com", 15000, 1, "2026-12-01T00:00:00"))
        c.execute("INSERT INTO trip_places(trip_id, kind, date, title, detail, sort_order, created_at) VALUES (?,?,?,?,?,?,?)",
                  (tid, "food", "2026-12-30", "흑돼지집", "점심", 1, "2026-12-01T00:00:00"))
        c.execute("INSERT INTO trip_costs(trip_id, date, title, amount, sort_order, created_at) VALUES (?,?,?,?,?,?)",
                  (tid, "2026-12-30", "택시", 8000, 1, "2026-12-01T00:00:00"))
        c.execute("INSERT INTO trip_checklist(trip_id, label, done, sort_order, created_at) VALUES (?,?,?,?,?)",
                  (tid, "여권", 0, 1, "2026-12-01T00:00:00"))
    return tid


def test_export_round_trip(fam_db):
    tid = _seed_trip()
    data = export_xlsx.build_export_bytes(tid)
    path = fam_db / "roundtrip.xlsx"
    path.write_bytes(data)
    trips = xlsx_import.parse_domestic(path)
    assert len(trips) == 1
    got = trips[0]
    assert got["title"] == "2026. 12. 30 ~12.31 제주여행"
    assert got["start"] == _date(2026, 12, 30) and got["end"] == _date(2026, 12, 31)
    titles = [a["title"] for a in got["activities"]]
    assert "흑돼지집" in titles
    act = next(a for a in got["activities"] if a["title"] == "흑돼지집")
    assert act["price"] == 15000 and act["place_link"] == "https://example.com"
    assert any(p["title"] == "흑돼지집" for p in got["places"])
    assert any(c["title"] == "택시" and c["amount"] == 8000 for c in got["costs"])
    assert "여권" in got["checklist"]
    assert got["memo"] == "메모 한 줄"


def test_locked_trip_not_overwritten(fam_db):
    _seed_trip()
    # 잠금 해제 상태: 같은 제목·시작일 엑셀 등록 → 덮어쓴다
    status, tid = xlsx_import._register_trip(
        {"title": "2026. 12. 30 ~12.31 제주여행", "start": _date(2026, 12, 30),
         "end": _date(2026, 12, 31), "trip_type": "domestic", "activities": []})
    assert status == "created"
    assert db.query_one("SELECT locked FROM trips WHERE id=?", (tid,))["locked"] == 1
    # 잠긴 상태: 다시 등록 → 건너뜀
    status2, tid2 = xlsx_import._register_trip(
        {"title": "2026. 12. 30 ~12.31 제주여행", "start": _date(2026, 12, 30),
         "end": _date(2026, 12, 31), "trip_type": "domestic", "activities": []})
    assert status2 == "skipped" and tid2 == tid
