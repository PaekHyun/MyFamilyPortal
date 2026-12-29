"""모듈 1 — 통합 홈 화면 (위젯 집계 + 앰비언트 + 개인화 설정)."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from fastapi import APIRouter

from .. import db, utils

router = APIRouter(prefix="/api/v1/home", tags=["home"])


def _key_dates_upcoming(days: int = 366, limit: int = 12):
    """다가오는/기록 기념일(디데이).

    - 매년(recurring): 다음 발생일이 366일 이내인 것만(다가오는 순).
    - 1회성: 과거(D+n)는 언제든지 항상 포함, 미래(D-n)는 포함.
    가까운 순으로 정렬해 limit 개를 돌려준다.
    """
    today = date.today()
    out = []
    for kd in db.query("SELECT * FROM calendar_key_dates"):
        recur = bool(kd["recurring"])
        info = utils.dday_info(kd["date"], recur, today)
        if info["next_date"] is None:
            continue
        occ = date.fromisoformat(info["next_date"])
        d = (occ - today).days
        if recur and not (0 <= d <= days):
            continue          # 매년: 366일 이내만
        # 1회성은 과거(D+)도 항상 포함
        out.append({"label": kd["label"], "date": occ.isoformat(), "d_day": d,
                    "dday": info["dday"], "person": kd["person"], "recurring": recur})
    # 미래(작은 d) 우선, 과거(D+)는 뒤로
    out.sort(key=lambda x: (x["d_day"] < 0, abs(x["d_day"])))
    return out[:limit]


@router.get("/widgets")
def widgets():
    today = utils.now_iso()[:10]
    # 다가오는 일정 = 오늘~미래. 종일 일정은 구글의 배타적 종료일(end=종료일+1)을 하루 보정해야
    # '어제 종료'된 일정까지 들어오는 문제(calendar.js coversDate와 동일 규칙)가 없다.
    events = [dict(r) for r in db.query(
        "SELECT * FROM calendar_events WHERE status!='cancelled' "
        "AND (start_at IS NULL OR CASE "
        "  WHEN is_all_day=1 AND COALESCE(end_at,'')!='' AND substr(end_at,1,10)>substr(start_at,1,10) "
        "  THEN date(end_at,'-1 day') "
        "  ELSE substr(COALESCE(NULLIF(end_at,''),start_at),1,10) END >= ?) "
        "ORDER BY start_at LIMIT 5", (today,))]
    kid = [dict(r) for r in db.query(
        "SELECT * FROM diary_kid_entries WHERE deleted_at IS NULL ORDER BY diary_date DESC LIMIT 3")]
    parents = [dict(r) for r in db.query(
        "SELECT * FROM diary_parents_entries WHERE deleted_at IS NULL ORDER BY diary_date DESC LIMIT 3")]
    board = [dict(r) for r in db.query(
        "SELECT * FROM board_posts WHERE deleted_at IS NULL ORDER BY pinned DESC, posted_at DESC LIMIT 5")]
    gam = [dict(r) for r in db.query("SELECT * FROM gamification ORDER BY points DESC LIMIT 3")]
    # 다음 여행 상시 D-Day(§7 D-15) — 가장 가까운 미래 여행
    nt = db.query_one("SELECT id, title, start_date, end_date FROM trips WHERE start_date >= ? ORDER BY start_date ASC LIMIT 1", (today,))
    next_trip = None
    if nt:
        info = utils.dday_info(nt["start_date"], False)
        next_trip = {"id": nt["id"], "title": nt["title"], "start_date": nt["start_date"],
                     "end_date": nt["end_date"], "dday": info.get("dday", ""), "days": info.get("days")}
    return {
        "today": today,
        "events": events,
        "diary_kid": kid,
        "diary_parents": parents,
        "board": board,
        "gamification": gam,
        "key_dates": _key_dates_upcoming(),
        "next_trip": next_trip,
    }


@router.get("/ambient")
def ambient():
    """앰비언트 슬라이드쇼 소스(아이 일기 사진·여행 사진·과거 오늘)."""
    photos = [{"kind": "kid", "id": r["id"]} for r in db.query(
        "SELECT m.id FROM diary_kid_media m JOIN diary_kid_entries e ON m.entry_id=e.id "
        "WHERE m.role IN ('cropped','original') AND e.deleted_at IS NULL ORDER BY e.diary_date DESC LIMIT 20")]
    photos += [{"kind": "trip", "id": r["id"]} for r in db.query(
        "SELECT p.id FROM trip_photos p JOIN trips t ON p.trip_id=t.id ORDER BY t.start_date DESC, p.sort_order LIMIT 20")]
    return {"photos": photos, "key_dates": _key_dates_upcoming()}


def _get_settings() -> dict:
    row = db.query_one("SELECT value FROM settings WHERE key='home'")
    if not row:
        return {"widgets": {}, "ambient_minutes": 5}
    try:
        return json.loads(row["value"])
    except Exception:
        return {"widgets": {}, "ambient_minutes": 5}


@router.get("/settings")
def get_settings():
    return _get_settings()


@router.patch("/settings")
def patch_settings(payload: dict):
    cur = _get_settings()
    cur.update(payload)
    with db.tx() as c:
        c.execute("INSERT INTO settings(key, value) VALUES('home', ?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (json.dumps(cur, ensure_ascii=False),))
    return cur


@router.get("/health")
def health():
    return {"ok": True, "time": utils.now_iso()}
