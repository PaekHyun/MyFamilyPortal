"""Edu 통합 검색 — 캘린더·성장·영어만 (Family 모듈은 없다).

Family search.py와 동일한 일반+초성 매칭. 캘린더는 calendar_ids.main+local만.
"""
from __future__ import annotations

from fastapi import APIRouter

from .. import db, gcal, utils

router = APIRouter(prefix="/api/v1/search", tags=["search"])


@router.get("")
def search(q: str = "", modules: str = "", sort: str = "relevance", limit: int = 20):
    q = (q or "").strip()
    want = set(m for m in modules.split(",") if m) if modules else None
    groups: list[dict] = []

    def add(module_key: str, sid, title, body, date):
        if want is not None and module_key not in want:
            return
        if utils.match_query(f"{title}\n{body}", q):
            groups.append({"module": module_key, "id": sid, "title": title,
                           "snippet": (body or "")[:160], "date": date})

    allowed = set(gcal.main_calendar_ids()) | {"local"}
    ph = ",".join("?" * len(allowed))
    for r in db.query(
            f"SELECT * FROM calendar_events WHERE status != 'cancelled' "
            f"AND (calendar_id IS NULL OR calendar_id IN ({ph}))", tuple(sorted(allowed))):
        add("calendar", r["id"], r["summary"], r["description"], r["start_at"])
    for r in db.query("SELECT * FROM progress_logs"):
        add("progress", r["id"], "", (r["note"] or ""), r["log_date"])
    for r in db.query("SELECT * FROM english_pages"):
        add("english", r["id"], "", (r["ocr_text"] or "") + " " + (r["translation"] or ""), None)

    if sort == "recent":
        groups.sort(key=lambda g: g["date"] or "", reverse=True)
    by_mod: dict[str, list] = {}
    for g in groups:
        by_mod.setdefault(g["module"], []).append(g)
    return {"query": q, "total": len(groups),
            "groups": [{"module": mod, "items": items[:limit]} for mod, items in by_mod.items()]}


@router.get("/recommend")
def recommend():
    """추천 검색어 — 최근 성장 기록 날짜(월별)."""
    rows = db.query("SELECT DISTINCT substr(log_date, 1, 7) AS ym FROM progress_logs ORDER BY ym DESC LIMIT 3")
    recs = [{"label": f"{r['ym']} 성장 기록", "query": ""} for r in rows]
    return {"recommend": recs or [{"label": "성장 기록", "query": ""}]}
