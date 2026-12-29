"""모듈 4 — 엄마아빠 일기장 (캘린더 기반 + 사진·음성·영상 + 좋아요·댓글 + 무드).

로컬 우선 저장. 구글 미러는 후속 단계(mirror_status로 상태만 관리).
"""
from __future__ import annotations

import threading
import re

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .. import db, gcal, utils
from . import settings

router = APIRouter(prefix="/api/v1/diary-parents", tags=["diary-parents"])


# ── 구글 캘린더 미러(부모 일기 = 종일 일정) ──────────────
def _parent_calendar_id(author: str) -> str | None:
    """작성자별 캘린더: 엄마→diary_mom, 아빠→diary_dad. 없으면 main 첫 캘린더."""
    cfg = gcal.load_config()
    ids = cfg.get("calendar_ids") or {}
    key = "diary_mom" if (author or "").startswith("엄") else ("diary_dad" if (author or "").startswith("아") else None)
    cid = ids.get(key) if key else None
    if not cid:
        cid = (gcal.main_calendar_ids() or [None])[0]
    if isinstance(cid, list):
        cid = cid[0] if cid else None
    return cid or None


def _parent_emoji(author: str | None) -> str:
    """작성자별 구글 일정 제목 이모지: 엄마→parent_emoji_mom, 아빠→parent_emoji_dad, 기타→📔."""
    if (author or "").startswith("엄"):
        return settings.parent_emoji_mom()
    if (author or "").startswith("아"):
        return settings.parent_emoji_dad()
    return "📔"


# 항목별 미러 직렬화 락 — 동시 저장(사진추가/녹음 등) 시 중복 생성 방지
_mirror_locks: dict = {}
_locks_guard = threading.Lock()


def _lock_for(eid: int) -> threading.Lock:
    with _locks_guard:
        lk = _mirror_locks.get(eid)
        if lk is None:
            lk = threading.Lock()
            _mirror_locks[eid] = lk
        return lk


def _mirror_parent(eid: int) -> dict:
    # 같은 일기에 동시에 미러가 돌면 둘 다 '이벤트 없음'으로 보고 중복 생성한다.
    # 항목별 락으로 직렬화하고, 락 안에서 행을 새로 읽어 판단한다.
    with _lock_for(eid):
        row = db.query_one("SELECT * FROM diary_parents_entries WHERE id=?", (eid,))
        if not row or row["deleted_at"]:
            return {"status": "skipped"}
        e = dict(row)
        if not gcal.is_connected():
            return {"status": "noauth"}
        cal_id = _parent_calendar_id(e.get("author"))
        if not cal_id:
            return {"status": "noconfig"}
        summary = _parent_summary(e)
        body = gcal.build_event_body(summary, e.get("body") or "", None, e.get("diary_date"), None, True)
        try:
            if e.get("calendar_event_id"):
                gcal.patch_event(cal_id, e["calendar_event_id"], body)
                with db.tx() as c:
                    c.execute("UPDATE diary_parents_entries SET mirror_status='ok', mirror_dirty=0 WHERE id=?", (eid,))
            else:
                ev = gcal.insert_event(cal_id, body)
                with db.tx() as c:
                    c.execute("UPDATE diary_parents_entries SET calendar_event_id=?, mirror_status='ok', mirror_dirty=0 WHERE id=?",
                              (ev["id"], eid))
            return {"status": "ok"}
        except Exception as ex:  # noqa: BLE001
            return {"status": "error", "detail": str(ex)[:200]}


def _mirror_parent_bg(eid: int) -> None:
    try:
        threading.Thread(target=_mirror_parent, args=(eid,), daemon=True).start()
    except Exception:  # noqa: BLE001
        pass


def remirror_pending() -> int:
    """미러 재시도: (1) 구글에서 아직 못 지운 삭제분 (2) 아직 구글에 없는 일기.

    백그라운드 미러/삭제가 조용히 실패해도(네트워크 순단 등) 주기 동기화에서 복구한다.
    삭제분은 soft-delete 상태에서 calendar_event_id가 남아 있으면 재시도 대상이다.
    """
    if not gcal.is_connected():
        return 0
    pull_deletions()
    # (1) 구글 이벤트 삭제 재시도
    for r in db.query("SELECT id, calendar_event_id, author FROM diary_parents_entries "
                     "WHERE deleted_at IS NOT NULL AND calendar_event_id IS NOT NULL"):
        cal_id = _parent_calendar_id(r["author"])
        if cal_id and r["calendar_event_id"] and _delete_parent_event(cal_id, r["calendar_event_id"]):
            with db.tx() as c:
                c.execute("UPDATE diary_parents_entries SET calendar_event_id=NULL WHERE id=?", (r["id"],))
    # (2) 미등록분 등록
    n = 0
    for r in db.query("SELECT id FROM diary_parents_entries WHERE deleted_at IS NULL AND calendar_event_id IS NULL"):
        if _mirror_parent(r["id"]).get("status") == "ok":
            n += 1
    return n


@router.post("/remirror")
def remirror_all():
    """구글에서 지워지거나 수정된 일기를 반영(pulled)한 뒤, 구글에 없는 일기를 등록(mirrored)."""
    pulled = pull_deletions() + pull_edits()
    return {"ok": True, "mirrored": remirror_pending(), "pulled": pulled}


@router.get("/entries")
def list_entries(from_: str | None = None, to: str | None = None, author: str | None = None):
    sql = "SELECT * FROM diary_parents_entries WHERE deleted_at IS NULL"
    params: list = []
    if from_:
        sql += " AND diary_date >= ?"; params.append(from_)
    if to:
        sql += " AND diary_date <= ?"; params.append(to)
    if author:
        sql += " AND author = ?"; params.append(author)
    sql += " ORDER BY diary_date DESC, id DESC"
    entries = [dict(r) for r in db.query(sql, tuple(params))]
    for e in entries:
        e["media"] = [dict(m) for m in db.query(
            "SELECT * FROM diary_parents_media WHERE entry_id = ?", (e["id"],))]
        e["reactions"] = db.query_one(
            "SELECT COUNT(*) AS n FROM diary_parents_reactions WHERE entry_id = ?", (e["id"],))["n"]
        e["comments"] = db.query_one(
            "SELECT COUNT(*) AS n FROM diary_parents_comments WHERE entry_id = ?", (e["id"],))["n"]
    return {"entries": entries}


@router.get("/entries/{eid}")
def get_entry(eid: int):
    row = db.query_one("SELECT * FROM diary_parents_entries WHERE id = ?", (eid,))
    if not row or row["deleted_at"]:
        raise HTTPException(404, "entry not found")
    out = dict(row)
    out["media"] = [dict(m) for m in db.query(
        "SELECT * FROM diary_parents_media WHERE entry_id = ?", (eid,))]
    out["reactions"] = [dict(r) for r in db.query(
        "SELECT * FROM diary_parents_reactions WHERE entry_id = ?", (eid,))]
    out["comments"] = [dict(r) for r in db.query(
        "SELECT * FROM diary_parents_comments WHERE entry_id = ? ORDER BY created_at", (eid,))]
    return out


@router.post("/entries")
def create_entry(payload: dict):
    with db.tx() as c:
        cur = c.execute(
            """INSERT INTO diary_parents_entries(author, diary_date, title, body, mood,
               mirror_status, mirror_dirty, created_at, updated_at) VALUES (?,?,?,?,?,?,1,?,?)""",
            (payload.get("author", ""), payload.get("diary_date") or utils.now_iso()[:10],
             payload.get("title", ""), payload.get("body", ""), payload.get("mood"),
             "local", utils.now_iso(), utils.now_iso()),
        )
        eid = cur.lastrowid
    _mirror_parent_bg(eid)   # 로컬 우선 저장, 구글은 백그라운드
    return {"id": eid, "mirror_status": "queued"}


@router.patch("/entries/{eid}")
def update_entry(eid: int, payload: dict):
    fields = ["author", "diary_date", "title", "body", "mood"]
    sets, params = [], []
    for f in fields:
        if f in payload:
            sets.append(f"{f} = ?"); params.append(payload[f])
    if sets:
        sets.append("mirror_dirty=1")
        sets.append("updated_at = ?"); params += [utils.now_iso(), eid]
        with db.tx() as c:
            c.execute(f"UPDATE diary_parents_entries SET {', '.join(sets)} WHERE id = ?", tuple(params))
    _mirror_parent_bg(eid)   # 수정도 백그라운드 미러
    return {"ok": True, "mirror_status": "queued"}


def _parent_summary(e: dict) -> str:
    return _parent_emoji(e.get("author")) + " " + (e.get("author") or "") + (": " + e["title"] if e.get("title") else "")


def _parse_parent_summary(summary: str) -> tuple:
    """'📔 엄마: 제목'(접두 이모지는 설정과 무관) → (author, title). 해석 실패 시 (None, None).

    작성자명은 동기화하지 않으므로(정체성 보호), 이모지 접두사를 걷고 ':' 뒤 제목을 추출한다.
    """
    s = (summary or "").strip()
    if ":" in s:
        head, title = s.split(":", 1)
        parts = head.split(" ", 1)   # "이모지 작성자"
        author = parts[1].strip() if len(parts) > 1 and len(parts[0]) <= 8 else head.strip()
        return author, title.strip()
    return (None, None)


def pull_edits() -> int:
    """구글에서 수정된 부모 일기(제목·날짜·본문)를 포털에 반영. 반영 건수 반환.

    mirror_dirty=1(아직 구글에 못 올린 로컬 편집)은 덮어쓰지 않는다.
    작성자 이름은 포털에 표시되는 정체성이므로 동기화하지 않는다.
    """
    if not gcal.is_connected():
        return 0
    n = 0
    rows = db.query("SELECT id, calendar_event_id, author FROM diary_parents_entries "
                    "WHERE deleted_at IS NULL AND calendar_event_id IS NOT NULL AND COALESCE(mirror_dirty,0)=0")
    for r in rows:
        cal_id = _parent_calendar_id(r["author"])
        if not cal_id:
            continue
        ev = gcal.get_event(cal_id, r["calendar_event_id"])
        if not ev:
            continue
        gdate = ((ev.get("start") or {}).get("date") or ((ev.get("start") or {}).get("dateTime") or ""))[:10]
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", gdate or ""):
            continue
        _author, gtitle = _parse_parent_summary(ev.get("summary", ""))
        gnote = ev.get("description", "") or ""
        cur = db.query_one("SELECT diary_date, title, body FROM diary_parents_entries WHERE id=?", (r["id"],))
        if cur and (cur["diary_date"] != gdate or (cur["title"] or "") != (gtitle or "") or (cur["body"] or "") != gnote):
            with db.tx() as c:
                c.execute("UPDATE diary_parents_entries SET diary_date=?, title=?, body=?, updated_at=? WHERE id=?",
                          (gdate, gtitle or "", gnote, utils.now_iso(), r["id"]))
            n += 1
    return n


def _delete_parent_event(cal_id: str, event_id: str) -> bool:
    """구글 이벤트 삭제. 성공 여부 반환(404/410은 이미 없음 → 성공)."""
    try:
        gcal.delete_event(cal_id, event_id)
        return True
    except Exception:  # noqa: BLE001
        return False


def pull_deletions() -> int:
    """구글에서 지워진 부모 일기를 포털에도 반영. 반영 건수 반환."""
    if not gcal.is_connected():
        return 0
    n = 0
    rows = db.query("SELECT id, calendar_event_id, author FROM diary_parents_entries "
                    "WHERE deleted_at IS NULL AND calendar_event_id IS NOT NULL")
    for r in rows:
        cal_id = _parent_calendar_id(r["author"])
        if cal_id and gcal.event_exists(cal_id, r["calendar_event_id"]) is False:
            with db.tx() as c:
                c.execute("UPDATE diary_parents_entries SET deleted_at=?, updated_at=? WHERE id=?",
                          (utils.now_iso(), utils.now_iso(), r["id"]))
            n += 1
    return n


@router.delete("/entries/{eid}")
def delete_entry(eid: int):
    """부모 일기 삭제(soft) + 구글 이벤트 삭제.

    구글 삭제가 실패하면 조용히 넘기지 않고 calendar_event_id를 남겨
    주기 동기화에서 재시도한다(로컬만 지워지고 구글에 남는 문제 방지).
    """
    row = db.query_one("SELECT calendar_event_id, author FROM diary_parents_entries WHERE id=?", (eid,))
    cleared = False
    if row and row["calendar_event_id"] and gcal.is_connected():
        cal_id = _parent_calendar_id(row["author"])
        if cal_id:
            cleared = _delete_parent_event(cal_id, row["calendar_event_id"])
    with db.tx() as c:
        if cleared:
            c.execute("UPDATE diary_parents_entries SET deleted_at=?, updated_at=?, calendar_event_id=NULL WHERE id=?",
                      (utils.now_iso(), utils.now_iso(), eid))
        else:
            c.execute("UPDATE diary_parents_entries SET deleted_at=?, updated_at=? WHERE id=?",
                      (utils.now_iso(), utils.now_iso(), eid))
    return {"ok": True, "google_deleted": cleared}


@router.post("/entries/{eid}/photos")
async def upload_photos(eid: int, files: list[UploadFile] = File(...)):
    if not db.query_one("SELECT id FROM diary_parents_entries WHERE id=? AND deleted_at IS NULL", (eid,)):
        raise HTTPException(404, "entry not found")
    saved = []
    for uf in files:
        fname = uf.filename or "photo.jpg"
        ctype = (uf.content_type or "").split(";")[0].strip().lower()
        if utils.is_video(fname, ctype):
            # 영상: 청크 스트리밍 저장(용량 제한 없음 — RAM 안전), kind='video'(2026-12-16)
            meta = await utils.save_upload_stream("diary-parents", fname, uf, str(eid), mime=ctype or None)
            with db.tx() as c:
                cur = c.execute("INSERT INTO diary_parents_media(entry_id, kind, rel_path, mime, bytes, created_at) "
                                "VALUES (?,?,?,?,?,?)",
                                (eid, "video", meta["rel_path"], ctype or meta["mime"], meta["bytes"], utils.now_iso()))
            saved.append({"id": cur.lastrowid, "rel_path": meta["rel_path"], "kind": "video"})
            continue
        data = await uf.read()
        meta = utils.save_upload("diary-parents", uf.filename or "photo.jpg", data, str(eid))
        with db.tx() as c:
            cur = c.execute("INSERT INTO diary_parents_media(entry_id, kind, rel_path, mime, bytes, created_at) "
                            "VALUES (?,?,?,?,?,?)",
                            (eid, "photo", meta["rel_path"], meta["mime"], meta["bytes"], utils.now_iso()))
        saved.append({"id": cur.lastrowid, "rel_path": meta["rel_path"], "kind": "photo"})
    # 대표그림이 없으면 첫 사진을 자동 대표로 — 영상 제외(대표는 <img>로 렌더된다)
    photo_ids = [s["id"] for s in saved if s.get("kind", "photo") == "photo"]
    e = db.query_one("SELECT cover_media_id FROM diary_parents_entries WHERE id=?", (eid,))
    if e and not e["cover_media_id"] and photo_ids:
        with db.tx() as c:
            c.execute("UPDATE diary_parents_entries SET cover_media_id=? WHERE id=?", (photo_ids[0], eid))
    return {"media": saved}


@router.post("/entries/{eid}/voice")
async def upload_voice(eid: int, file: UploadFile = File(...)):
    data = await file.read()
    meta = utils.save_upload("diary-parents", file.filename or "voice.webm", data, str(eid))
    with db.tx() as c:
        cur = c.execute("INSERT INTO diary_parents_media(entry_id, kind, rel_path, mime, bytes, created_at) "
                        "VALUES (?,?,?,?,?,?)",
                        (eid, "voice", meta["rel_path"], meta["mime"], meta["bytes"], utils.now_iso()))
    return {"id": cur.lastrowid, "rel_path": meta["rel_path"]}


@router.get("/media/{mid}")
def serve_media(mid: int):
    row = db.query_one("SELECT rel_path, mime FROM diary_parents_media WHERE id = ?", (mid,))
    if not row:
        raise HTTPException(404, "media not found")
    try:
        if (row["mime"] or "").startswith("video/"):
            # 영상: FileResponse 스트리밍 + Range(206) — 대용량 파일 탐색(2026-12-16)
            fp = utils.abs_path(row["rel_path"])
            if not fp.exists():
                raise FileNotFoundError(row["rel_path"])
            return FileResponse(fp, media_type=row["mime"])
        return utils.file_response(row["rel_path"], row["mime"])
    except FileNotFoundError:
        raise HTTPException(404, "file missing")


@router.delete("/media/{mid}")
def delete_media(mid: int):
    """첨부(사진/음성/영상) 삭제 — 파일 + DB 행. 대표그림이었다면 해제."""
    row = db.query_one("SELECT * FROM diary_parents_media WHERE id = ?", (mid,))
    if not row:
        raise HTTPException(404, "media not found")
    utils.delete_file(row["rel_path"])
    with db.tx() as c:
        c.execute("DELETE FROM diary_parents_media WHERE id = ?", (mid,))
        c.execute("UPDATE diary_parents_entries SET cover_media_id=NULL WHERE cover_media_id=?", (mid,))
    return {"ok": True}


@router.post("/entries/{eid}/cover")
def set_cover(eid: int, payload: dict):
    """대표그림 지정. media_id 미지정/null 이면 해제(그때는 첫 사진으로 자동)."""
    mid = payload.get("media_id")
    if mid in ("", 0, "0"):
        mid = None
    if mid is not None:
        m = db.query_one("SELECT id FROM diary_parents_media WHERE id=? AND entry_id=? AND kind='photo'", (mid, eid))
        if not m:
            raise HTTPException(400, "해당 일기의 사진이 아닙니다")
    else:
        first = db.query_one("SELECT id FROM diary_parents_media WHERE entry_id=? AND kind='photo' ORDER BY id LIMIT 1", (eid,))
        mid = first["id"] if first else None
    with db.tx() as c:
        c.execute("UPDATE diary_parents_entries SET cover_media_id=? WHERE id=?", (mid, eid))
    return {"ok": True, "cover_media_id": mid}


# ── 좋아요 / 댓글 ────────────────────────────────
@router.post("/entries/{eid}/react")
def react(eid: int, payload: dict):
    author = payload.get("author", "")
    with db.tx() as c:
        c.execute("INSERT OR IGNORE INTO diary_parents_reactions(entry_id, author, created_at) VALUES (?,?,?)",
                  (eid, author, utils.now_iso()))
    return {"ok": True}


@router.delete("/entries/{eid}/react")
def unreact(eid: int, author: str):
    with db.tx() as c:
        c.execute("DELETE FROM diary_parents_reactions WHERE entry_id=? AND author=?", (eid, author))
    return {"ok": True}


@router.get("/entries/{eid}/comments")
def list_comments(eid: int):
    return {"comments": [dict(r) for r in db.query(
        "SELECT * FROM diary_parents_comments WHERE entry_id=? ORDER BY created_at", (eid,))]}


@router.post("/entries/{eid}/comments")
def add_comment(eid: int, payload: dict):
    with db.tx() as c:
        cur = c.execute("INSERT INTO diary_parents_comments(entry_id, author, body, created_at) VALUES (?,?,?,?)",
                        (eid, payload.get("author", ""), payload.get("body", ""), utils.now_iso()))
        return {"id": cur.lastrowid}


@router.get("/mood/monthly")
def mood_monthly(month: str | None = None):
    month = month or utils.now_iso()[:7]
    rows = db.query(
        "SELECT mood, COUNT(*) AS n FROM diary_parents_entries "
        "WHERE deleted_at IS NULL AND mood IS NOT NULL AND substr(diary_date,1,7)=? GROUP BY mood",
        (month,))
    return {"month": month, "moods": {r["mood"]: r["n"] for r in rows}}
