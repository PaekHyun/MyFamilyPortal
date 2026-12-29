"""모듈 9 — 통합 검색 (구글식 검색창, 전 모듈 검색).

MVP: portal.db의 모듈 테이블을 스캔해 일반+초성 매칭. (데이터 규모 작음 가정)
섀도우 인덱스/FTS5/추천검색어는 후속 단계.
"""
from __future__ import annotations

from fastapi import APIRouter

from .. import db, utils

router = APIRouter(prefix="/api/v1/search", tags=["search"])


def _rows(table: str, fields: list[str], where: str = "", params: tuple = ()):
    return db.query(f"SELECT * FROM {table} {where}", params), fields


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

    # 모듈 2 일정
    for r in db.query("SELECT * FROM calendar_events WHERE status!='cancelled'"):
        add("calendar", r["id"], r["summary"], r["description"], r["start_at"])
    # 모듈 3 아이 일기
    for r in db.query("SELECT * FROM diary_kid_entries WHERE deleted_at IS NULL"):
        add("diary-kid", r["id"], r["title"], r["note"], r["diary_date"])
    # 모듈 4 부모 일기
    for r in db.query("SELECT * FROM diary_parents_entries WHERE deleted_at IS NULL"):
        add("diary-parents", r["id"], r["title"], (r["body"] or "") + " " + (r["author"] or ""), r["diary_date"])
    # 모듈 5 성장
    for r in db.query("SELECT * FROM progress_logs"):
        add("progress", r["id"], "", (r["note"] or ""), r["log_date"])
    # 모듈 6 영어 페이지
    for r in db.query("SELECT * FROM english_pages"):
        add("english", r["id"], "", (r["ocr_text"] or "") + " " + (r["translation"] or ""), None)
    # 모듈 7 게시판
    for r in db.query("SELECT * FROM board_posts WHERE deleted_at IS NULL"):
        add("board", r["id"], "", (r["body"] or "") + " " + (r["author"] or ""), r["posted_at"])
    # 모듈 8 노트
    for r in db.query("SELECT * FROM notes_docs WHERE deleted_at IS NULL"):
        add("notes", r["id"], r["title"], r["body_md"], r["updated_at"])

    if sort == "recent":
        groups.sort(key=lambda g: g["date"] or "", reverse=True)
    # 모듈별 그룹화
    by_mod: dict[str, list] = {}
    for g in groups:
        by_mod.setdefault(g["module"], []).append(g)
    grouped = []
    for mod, items in by_mod.items():
        grouped.append({"module": mod, "items": items[:limit]})
    return {"query": q, "total": len(groups), "groups": grouped}


@router.get("/recommend")
def recommend():
    """추천 검색어 — '1년 전 오늘' 계열(모듈 4·1 소스 재사용)."""
    today = utils.now_iso()[:10]
    y = f"{int(today[:4]) - 1}{today[4:]}"
    rows = db.query("SELECT diary_date, title FROM diary_parents_entries WHERE deleted_at IS NULL AND diary_date=?", (y,))
    recs = [{"label": "1년 전 오늘 일기", "query": (r["title"] or "")} for r in rows]
    if not recs:
        recs = [{"label": "작년 오늘", "query": ""}]
    return {"recommend": recs}
