"""순수 함수 단위 테스트 — DB/서버/외부 API 없이 실행된다.

실행: python -m pytest tests/ -q
주의: app.main 을 import 하지 않는다(import 시 migrate/storage가 돌고 실제 data/를 건드린다).
"""
from datetime import date

import pytest

from app import llm, utils


# ── utils.safe_name ──────────────────────────────────────────────
def test_safe_name_strips_path_and_bad_chars():
    assert utils.safe_name("../../etc/passwd") == "passwd"
    assert utils.safe_name("a b/c:d.png") == "c_d.png"  # Path().name 으로 basename 먼저
    assert utils.safe_name("") == "file"
    assert utils.safe_name("사진 1.jpg") == "사진_1.jpg"


def test_safe_name_truncates():
    assert len(utils.safe_name("a" * 200)) == 120


def test_rel_dir_sanitizes_parts():
    assert utils.rel_dir("diary-kid", 42, "a/b") == "diary-kid/42/b"


# ── utils.dday_info ──────────────────────────────────────────────
def test_dday_one_off_future():
    r = utils.dday_info("2026-12-30", False, today=date(2026, 12, 29))
    assert r["dday"] == "D-1" and r["days"] == 1 and r["next_date"] == "2026-12-30"


def test_dday_one_off_past():
    r = utils.dday_info("2026-12-28", False, today=date(2026, 12, 29))
    assert r["dday"] == "D+1" and r["days"] == -1


def test_dday_recurring_rolls_to_next_year():
    r = utils.dday_info("2026-01-01", True, today=date(2026, 12, 29))
    assert r["dday"] == "D-3" and r["next_date"] == "2027-01-01"


def test_dday_recurring_today():
    assert utils.dday_info("2026-12-29", True, today=date(2026, 12, 29))["dday"] == "D-Day"


def test_dday_invalid():
    assert utils.dday_info("not-a-date", False)["dday"] == ""


# ── utils media type helpers ─────────────────────────────────────
@pytest.mark.parametrize("name,ctype,expected", [
    ("a.mp4", "video/mp4", True),
    ("a.png", "image/png", False),
    ("a", "video/webm", True),
    ("a.mp4", None, True),
])
def test_is_video(name, ctype, expected):
    assert utils.is_video(name, ctype) is expected


@pytest.mark.parametrize("name,ctype,expected", [
    ("a.mp3", "audio/mpeg", True),
    ("a.png", "image/png", False),
    ("a.wav", None, True),
])
def test_is_audio(name, ctype, expected):
    assert utils.is_audio(name, ctype) is expected


def test_to_chosung_and_match_query():
    assert utils.to_chosung("가나") == "ㄱㄴ"
    assert utils.match_query("사진첩", "사") is True
    assert utils.match_query("사진첩", "xyz") is False


# ── llm pure helpers ─────────────────────────────────────────────
def test_extract_json_plain_and_fenced():
    assert llm._extract_json('{"a": 1}') == {"a": 1}
    assert llm._extract_json('```json\n{"a": 2}\n```') == {"a": 2}
    assert llm._extract_json('앞말 {"a": 3} 뒷말') == {"a": 3}


def test_extract_json_empty_or_bad_raises():
    with pytest.raises(ValueError):
        llm._extract_json("")
    with pytest.raises(ValueError):
        llm._extract_json("JSON 아님")


def test_has_korean():
    assert llm.has_korean("사과") is True
    assert llm.has_korean("apple") is False


def test_stage_usable_base_url_only():
    # base_url만 있어도 usable (mock OpenAI 서버, api_key 없음)
    assert llm._stage_usable({"engine": "openai", "base_url": "http://x", "api_key": ""}) is True
    assert llm._stage_usable({"engine": "none", "base_url": "", "api_key": ""}) is False
