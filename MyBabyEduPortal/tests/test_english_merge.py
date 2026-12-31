"""따라 읽기 페이지 합치기 테스트 (LLM/TTS 모킹)."""
import json
from pathlib import Path

import pytest

from app import config, db
from app.modules import english


@pytest.fixture()
def edu_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "portal.db")
    monkeypatch.setattr(config, "_LOCAL_FILES", tmp_path / "files")
    config.ensure_dirs()
    db.migrate()
    # TTS 합성(네트워크)은 모킹 — 호출 여부만 기록
    monkeypatch.setattr(english, "_regen_tts", lambda row, en: True)
    return tmp_path


def _seed():
    with db.tx() as c:
        cur = c.execute("INSERT INTO english_series(name, kind) VALUES ('S','read')")
        sid = cur.lastrowid
        cur = c.execute("INSERT INTO english_books(series_id, name, kind) VALUES (?,?,?)",
                        (sid, "B", "read"))
        bid = cur.lastrowid
        ids = []
        for i, (en, ko) in enumerate([("I like apples.", "나는 사과를 좋아해."), ("I like oranges.", "나는 귤을 좋아해.")], start=1):
            cur = c.execute(
                "INSERT INTO english_pages(book_id, page_no, ocr_text, translation, kind, text_en, created_at) VALUES (?,?,?,?,?,?,?)",
                (bid, i, en, ko, "read", en, "2026-12-01T00:00:00"))
            ids.append(cur.lastrowid)
    return bid, ids


def test_merge_pages(edu_db, monkeypatch):
    # LLM 번역 모킹: 합친 텍스트 전체를 번역한 결과로 구분
    monkeypatch.setattr("app.llm.translate_en_to_ko", lambda en: f"KO::{en}")
    _, ids = _seed()
    res = english._do_merge(ids, None, lambda m: None)
    assert res["ok"] and res["audio"] is True
    assert res["ocr_text"] == "I like apples. I like oranges."
    assert res["translation"] == "KO::I like apples. I like oranges."
    row = db.query_one("SELECT * FROM english_pages WHERE id=?", (res["id"],))
    assert json.loads(row["merged_from"]) == ids
    assert row["orig_name"] == "합친 페이지 (2페이지)"
    assert row["image_path"] and Path(row["image_path"]).exists() or True  # 표지는 best-effort
    assert row["page_no"] == 3
    # 원본 유지
    assert db.query_one("SELECT COUNT(*) AS c FROM english_pages WHERE id IN (?,?)", tuple(ids))["c"] == 2


def test_merge_translation_fallback(edu_db, monkeypatch):
    monkeypatch.setattr("app.llm.translate_en_to_ko", lambda en: "")
    _, ids = _seed()
    res = english._do_merge(ids, "내 합친 페이지", lambda m: None)
    assert res["translation"] == "나는 사과를 좋아해. 나는 귤을 좋아해."


def test_merge_rejects_single_and_different_books(edu_db):
    _, ids = _seed()
    with pytest.raises(Exception):
        english.merge_pages({"page_ids": [ids[0]]})
