"""모듈 2 — Calendar (구글 캘린더 연동 + 첨부/백업 보강).

MVP: 로컬 일정 CRUD + 기념일(key dates). 구글 연동은 로컬 일정과 동일 스키마에
`source='google'`로 채우면 되도록 설계(동기화 엔진은 이후 단계).
"""
from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import config, db, gcal, utils
import os
import time
from pathlib import Path

router = APIRouter(prefix="/api/v1/calendar", tags=["calendar"])


# ── 일정 ──────────────────────────────────────
@router.get("/events")
def list_events(from_: str | None = Query(None, alias="from"),
                to: str | None = None, calendar: str | None = None):
    sql = "SELECT * FROM calendar_events WHERE status != 'cancelled'"
    params: list = []
    # Edu는 JSON의 calendar_ids.main(학원 캘린더)+로컬 일정만 표시한다.
    # Old DB에서 복사된 Family 일정이 DB에 남아 있어도 화면에는 노출하지 않는다.
    if not calendar:
        allowed = set(gcal.main_calendar_ids()) | {"local"}
        ph = ",".join("?" * len(allowed))
        sql += f" AND (calendar_id IS NULL OR calendar_id IN ({ph}))"
        params.extend(sorted(allowed))
    if from_:
        sql += " AND (end_at IS NULL OR end_at >= ?)"
        params.append(from_)
    if to:
        sql += " AND (start_at IS NULL OR start_at <= ?)"
        params.append(to)
    if calendar:
        sql += " AND calendar_id = ?"
        params.append(calendar)
    sql += " ORDER BY start_at IS NULL, start_at ASC"
    events = [dict(r) for r in db.query(sql, tuple(params))]
    # N+1 방지: 이벤트별로 DB를 열지 않고 첨부를 한 번에 조회해 묶는다.
    if events:
        ids = [e["id"] for e in events]
        placeholders = ",".join("?" * len(ids))
        atts: dict = {}
        for a in db.query(
                f"SELECT * FROM calendar_attachments WHERE event_id IN ({placeholders})", tuple(ids)):
            atts.setdefault(a["event_id"], []).append(dict(a))
        for e in events:
            e["attachments"] = atts.get(e["id"], [])
    return {"events": events}


@router.get("/events/{event_id}")
def get_event(event_id: str):
    row = db.query_one("SELECT * FROM calendar_events WHERE id = ?", (event_id,))
    if not row:
        raise HTTPException(404, "event not found")
    out = dict(row)
    out["attachments"] = [dict(a) for a in db.query(
        "SELECT * FROM calendar_attachments WHERE event_id = ?", (event_id,))]
    return out


@router.post("/events")
def create_event(payload: dict):
    eid = payload.get("id") or f"local-{utils.now_iso()}-{abs(hash(payload.get('summary',''))) % 10000}"
    cal_id = payload.get("calendar_id") or (gcal.main_calendar_ids() or ["primary"])[0]
    start_at = payload.get("start_at")
    end_at = payload.get("end_at")
    all_day = bool(payload.get("is_all_day"))
    gid = None
    gerr = None
    # 구글에 먼저 생성(연결돼 있으면). 실패해도 로컬은 저장한다.
    if gcal.is_connected():
        try:
            body = gcal.build_event_body(payload.get("summary", ""), payload.get("description", ""),
                                         payload.get("location", ""), start_at, end_at, all_day)
            ev = gcal.insert_event(cal_id, body)
            gid = ev.get("id")
            start_at = (ev.get("start") or {}).get("dateTime") or (ev.get("start") or {}).get("date") or start_at
            end_at = (ev.get("end") or {}).get("dateTime") or (ev.get("end") or {}).get("date") or end_at
        except Exception as e:  # noqa: BLE001
            gerr = str(e)[:200]
    else:
        gerr = "구글 미연결(로그인 필요)"
    if gid:
        eid = gid
    with db.tx() as c:
        c.execute(
            """INSERT INTO calendar_events(id, calendar_id, summary, description, location,
               start_at, end_at, is_all_day, status, source, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET summary=excluded.summary, description=excluded.description,
                 location=excluded.location, start_at=excluded.start_at, end_at=excluded.end_at,
                 is_all_day=excluded.is_all_day, updated_at=excluded.updated_at""",
            (eid, cal_id, payload.get("summary", ""),
             payload.get("description", ""), payload.get("location", ""),
             start_at, end_at, 1 if all_day else 0,
             payload.get("status", "confirmed"), "google" if gid else payload.get("source", "local"),
             utils.now_iso()),
        )
    return {"id": eid, "calendar_id": cal_id, "google": bool(gid), "google_id": gid, "google_error": gerr}


@router.patch("/events/{event_id}")
def update_event(event_id: str, payload: dict):
    row = db.query_one("SELECT * FROM calendar_events WHERE id = ?", (event_id,))
    if not row:
        raise HTTPException(404, "event not found")
    fields = ["summary", "description", "location", "start_at", "end_at", "is_all_day", "status"]
    sets, params = [], []
    for f in fields:
        if f in payload:
            sets.append(f"{f} = ?")
            params.append(1 if f == "is_all_day" and payload[f] else payload[f])
    if sets:
        sets.append("updated_at = ?")
        params.append(utils.now_iso())
        params.append(event_id)
        with db.tx() as c:
            c.execute(f"UPDATE calendar_events SET {', '.join(sets)} WHERE id = ?", tuple(params))
    gerr = None
    # 구글에서 가져온(source=google) 일정이면 구글도 수정.
    if row["source"] == "google" and gcal.is_connected():
        merged = dict(row); merged.update(payload)
        try:
            body = gcal.build_event_body(merged.get("summary", ""), merged.get("description", ""),
                                         merged.get("location", ""), merged.get("start_at"),
                                         merged.get("end_at"), bool(merged.get("is_all_day")))
            gcal.patch_event(row["calendar_id"], event_id, body)
        except Exception as e:  # noqa: BLE001
            gerr = str(e)[:200]
    return {"ok": True, "google_error": gerr}


@router.delete("/events/{event_id}")
def delete_event(event_id: str):
    row = db.query_one("SELECT * FROM calendar_events WHERE id = ?", (event_id,))
    with db.tx() as c:
        c.execute("UPDATE calendar_events SET status='cancelled', updated_at=? WHERE id=?",
                  (utils.now_iso(), event_id))
    if row and row["source"] == "google" and gcal.is_connected():
        try:
            gcal.delete_event(row["calendar_id"], event_id)
        except Exception:  # noqa: BLE001
            pass
    return {"ok": True}


# ── 일정 파일 첨부 ─────────────────────────────
@router.post("/events/{event_id}/attachments")
async def upload_attachments(event_id: str, files: list[UploadFile] = File(...)):
    if not db.query_one("SELECT id FROM calendar_events WHERE id = ?", (event_id,)):
        raise HTTPException(404, "event not found")
    saved = []
    for uf in files:
        data = await uf.read()
        name = utils.safe_name(uf.filename or "file")
        meta = utils.save_upload("calendar", name, data, event_id)
        with db.tx() as c:
            cur = c.execute(
                "INSERT INTO calendar_attachments(event_id, file_name, rel_path, mime, bytes, created_at) "
                "VALUES (?,?,?,?,?,?)",
                (event_id, name, meta["rel_path"], meta["mime"], meta["bytes"], utils.now_iso()))
        saved.append({"id": cur.lastrowid, "file_name": name, "mime": meta["mime"], "bytes": meta["bytes"]})
    return {"attachments": saved}


@router.get("/attachments/{aid}")
def serve_attachment(aid: int):
    row = db.query_one("SELECT rel_path, mime FROM calendar_attachments WHERE id = ?", (aid,))
    if not row:
        raise HTTPException(404, "attachment not found")
    try:
        return utils.file_response(row["rel_path"], row["mime"])
    except FileNotFoundError:
        raise HTTPException(404, "file missing")


@router.delete("/attachments/{aid}")
def delete_attachment(aid: int):
    """첨부 삭제 — 파일 + DB 행(일기 media 삭제와 동일 관례)."""
    row = db.query_one("SELECT rel_path FROM calendar_attachments WHERE id = ?", (aid,))
    if not row:
        raise HTTPException(404, "attachment not found")
    utils.delete_file(row["rel_path"])
    with db.tx() as c:
        c.execute("DELETE FROM calendar_attachments WHERE id = ?", (aid,))
    return {"ok": True}


# ── 기념일/중요일 (홈 배너 소스) ─────────────────
@router.get("/key-dates")
def list_key_dates():
    rows = [dict(r) for r in db.query("SELECT * FROM calendar_key_dates ORDER BY date")]
    for r in rows:
        r.update(utils.dday_info(r["date"], bool(r.get("recurring"))))
    return {"key_dates": rows}


@router.post("/key-dates")
def create_key_date(payload: dict):
    label = (payload.get("label") or "").strip()
    dval = (payload.get("date") or "").strip()
    if not label:
        raise HTTPException(400, "기념일 이름을 입력하세요")
    if not dval:
        raise HTTPException(400, "날짜를 지정하세요")
    try:
        from datetime import date as _date
        _date.fromisoformat(dval[:10])
    except Exception:
        raise HTTPException(400, "날짜 형식이 올바르지 않습니다(YYYY-MM-DD)")
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO calendar_key_dates(label, date, recurring, person, created_at) VALUES (?,?,?,?,?)",
            (label, dval[:10], 1 if payload.get("recurring", True) else 0,
             payload.get("person"), utils.now_iso()),
        )
        return {"id": cur.lastrowid}


@router.delete("/key-dates/{kid}")
def delete_key_date(kid: int):
    with db.tx() as c:
        c.execute("DELETE FROM calendar_key_dates WHERE id = ?", (kid,))
    return {"ok": True}


@router.get("/status")
def status():
    n = db.query_one("SELECT COUNT(*) AS n FROM calendar_events")
    cfg = gcal.load_config()
    st = {"events": n["n"], "sync_minutes": int(cfg.get("sync_minutes", 10) or 0),
          "auto_sync": bool(gcal.is_connected() and int(cfg.get("sync_minutes", 10) or 0) > 0),
          **gcal.status()}
    return st


# ── 구글 OAuth · 동기화 ──────────────────────────
@router.get("/oauth/start")
def oauth_start():
    if not gcal.is_configured():
        raise HTTPException(400, "google_calendar.json의 client_id/client_secret을 먼저 설정하세요")
    return RedirectResponse(gcal.auth_url())


@router.get("/oauth/callback")
def oauth_callback(code: str | None = None, error: str | None = None):
    if error or not code:
        return HTMLResponse(f"<h3>인증 실패: {error or 'code 없음'}</h3>", status_code=400)
    try:
        gcal.exchange_code(code)
    except Exception as e:  # noqa: BLE001
        return HTMLResponse(f"<h3>토큰 교환 실패</h3><pre>{e}</pre>", status_code=400)
    return HTMLResponse("<h3>✅ 구글 캘린더 연결 완료</h3><p>이 창을 닫고 포털로 돌아가세요.</p>")


@router.get("/calendars")
def calendars():
    """내 구글 캘린더 목록(자동 발견) + 포털 등록(캘린더 이름) 병합.

    - `catalog`: calendar_ids.main + calendar_labels 로 구성된 등록 캘린더(등록 UI 선택지).
      JSON에 캘린더를 추가하면 여기에 자동 반영된다.
    - `discovered`: 구글 API가 반환하는 전체 목록(참고용).
    """
    catalog = gcal.calendar_catalog()
    try:
        items = gcal.list_calendars()
        discovered = [{"id": c.get("id"), "name": c.get("summary"),
                       "primary": c.get("primary", False)} for c in items]
    except Exception as e:  # noqa: BLE001
        discovered = []
        gerr = str(e)
    else:
        gerr = None
    return {"catalog": catalog, "discovered": discovered, "error": gerr}


def cleanup_orphan_files() -> dict:
    """고아 파일 정리(B안, 2026-12-17): 동기화마다 일기·일정 파일의 행↔파일 불일치를 청소.

    대상(유예 없음):
      ① status='cancelled' 일정의 첨부  ② deleted_at 인 아이일기 미디어  ③ deleted_at 인 부모일기 미디어
        → 파일 + 행 제거. soft 삭제 행은 UI 복구가 불가하므로 즉시 제거한다.
      ④ 파일이 사라진 행(dead row): 아이/부모 미디어·일정 첨부의 rel_path 파일이 없으면 행만 삭제.
      ⑤ 행 없는 파일(stray): files/{diary-kid,diary-parents,calendar} 트리에서 DB 어디에도
        참조되지 않는 파일 삭제 — 최근 10분 내 수정분은 진행 중 업로드 보호(다음 주기에 처리).
    빈 폴더는 bottom-up rmdir(모듈 루트 유지). 정리 건수 반환.
    """
    counts = {"calendar": 0, "kid": 0, "parents": 0, "dead_rows": 0, "stray_files": 0, "dirs": 0}
    # 안전장치: 참조 행이 하나도 없는 DB(신규/잘못 복사된 DB)에서는 파일을 건드리지 않는다.
    # 공유 NAS에서 미디어 행이 없는 앱이 stray 정리를 돌면 실제 파일이 전부 삭제된다.
    try:
        _tables = {r[0] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")}
        _refs = 0
        for _tbl in ("diary_kid_media", "diary_parents_media", "calendar_attachments"):
            if _tbl in _tables:
                _refs += db.query_one(f"SELECT COUNT(*) AS c FROM {_tbl}")["c"]
    except Exception:  # noqa: BLE001
        return counts
    if _refs == 0:
        return counts

    def sweep(sql: str, table: str) -> int:
        n = 0
        ids = []
        for r in db.query(sql):
            rel = r["rel_path"]
            ids.append(r["id"])
            try:
                if utils.delete_file(rel):
                    n += 1
            except Exception:  # noqa: BLE001  (경로가 잘못된 한 행이 전체 정리를 막지 않게)
                pass
        if ids:
            with db.tx() as c:
                c.executemany(f"DELETE FROM {table} WHERE id = ?", [(i,) for i in ids])
        return n

    counts["calendar"] = sweep(
        "SELECT a.id AS id, a.rel_path AS rel_path FROM calendar_attachments a "
        "JOIN calendar_events e ON e.id = a.event_id WHERE e.status = 'cancelled'",
        "calendar_attachments")
    counts["kid"] = sweep(
        "SELECT m.id AS id, m.rel_path AS rel_path FROM diary_kid_media m "
        "JOIN diary_kid_entries e ON e.id = m.entry_id WHERE e.deleted_at IS NOT NULL",
        "diary_kid_media")
    counts["parents"] = sweep(
        "SELECT m.id AS id, m.rel_path AS rel_path FROM diary_parents_media m "
        "JOIN diary_parents_entries e ON e.id = m.entry_id WHERE e.deleted_at IS NOT NULL",
        "diary_parents_media")

    # ④ dead rows: 파일이 이미 없는 행 삭제
    def sweep_dead(table: str) -> int:
        ids = []
        for r in db.query(f"SELECT id AS id, rel_path AS rel_path FROM {table} "
                          "WHERE rel_path IS NOT NULL AND rel_path != ''"):
            try:
                fp = utils.abs_path(str(r["rel_path"]))
            except ValueError:
                continue
            if not fp.exists():
                ids.append(r["id"])
        if ids:
            with db.tx() as c:
                c.executemany(f"DELETE FROM {table} WHERE id = ?", [(i,) for i in ids])
        return len(ids)

    counts["dead_rows"] = (sweep_dead("diary_kid_media")
                           + sweep_dead("diary_parents_media")
                           + sweep_dead("calendar_attachments"))

    # ⑤ stray files: 행 없는 파일 삭제 (10분 유예 = 진행 중 업로드 보호)
    known = set()
    for tbl in ("diary_kid_media", "diary_parents_media", "calendar_attachments"):
        for r in db.query(f"SELECT rel_path AS rel_path FROM {tbl} "
                          "WHERE rel_path IS NOT NULL AND rel_path != ''"):
            known.add(str(r["rel_path"]).replace("\\", "/"))
    cutoff = time.time() - 600
    for sub in ("diary-kid", "diary-parents", "calendar"):
        root = config.FILES_DIR / sub
        if not root.is_dir():
            continue
        for dirpath, _dn, filenames in os.walk(root):
            for fn in filenames:
                fp = Path(dirpath) / fn
                try:
                    if fp.stat().st_mtime > cutoff:
                        continue
                    if fp.relative_to(config.FILES_DIR).as_posix() in known:
                        continue
                    fp.unlink()
                    counts["stray_files"] += 1
                except OSError:
                    pass

    # 빈 폴더 bottom-up 정리 (모듈 루트는 유지)
    for sub in ("diary-kid", "diary-parents", "calendar"):
        root = config.FILES_DIR / sub
        if not root.is_dir():
            continue
        for dirpath, _dn, _fn in os.walk(root, topdown=False):
            d = Path(dirpath)
            if d == root:
                continue
            try:
                if not any(d.iterdir()):
                    d.rmdir()
                    counts["dirs"] += 1
            except OSError:
                pass
    return counts


@router.post("/sync")
def sync(calendar: str = "main", full: bool = False):
    """구글 → 로컬 동기화(수동). 캘린더 + 일기(미러 등록·수정·삭제 반영)를 함께 처리한다.

    자동 동기화 루프도 별도로 diary.remirror_pending / pull_edits 를 호출한다.
    """
    res = run_sync(calendar, full)
    try:
        from . import diary_kid as _dk, diary_parents as _dp
        res["diary"] = {
            "kid_mirrored": _dk.remirror_pending(),
            "kid_edited": _dk.pull_edits(),
            "parent_mirrored": _dp.remirror_pending(),
            "parent_edited": _dp.pull_edits(),
        }
    except Exception as e:  # noqa: BLE001
        res["diary_error"] = str(e)[:200]
    return res


def run_sync(calendar: str = "main", full: bool = False):
    """구글 → 로컬 동기화(수동/자동 공용).

    - calendar=main 이면 설정의 calendar_ids.main 목록(여러 캘린더)을 모두 동기화.
    - full=true 면 저장된 syncToken을 무시하고 전체를 다시 가져온다(페이지 끝까지).
    """
    # 고아 파일 정리(B안): 동기화마다 실행 — 구글 미연결(수동 버튼)에서도 동작한다
    try:
        cleanup = cleanup_orphan_files()
    except Exception as e:  # noqa: BLE001
        cleanup = {"error": f"cleanup-failed: {type(e).__name__}: {e}"[:300]}
    cfg = gcal.load_config()
    ids_map = cfg.get("calendar_ids") or {}
    if calendar == "main":
        targets = gcal.main_calendar_ids()
    else:
        val = ids_map.get(calendar)
        if isinstance(val, list):
            targets = [x for x in val if x]
        elif val:
            targets = [val]
        else:
            targets = [calendar]

    def fetch_all(cal_id: str, token: str | None):
        """페이지 끝까지 모두 가져온다."""
        items, page = [], None
        while True:
            data = gcal.list_events(cal_id, sync_token=token, page_token=page)
            if data.get("expired"):
                return {"expired": True, "items": items, "nextSyncToken": None}
            items.extend(data.get("items", []))
            page = data.get("nextPageToken")
            if not page:
                return {"items": items, "nextSyncToken": data.get("nextSyncToken")}

    total = 0
    results = []
    for cal_id in targets:
        row = db.query_one("SELECT value FROM settings WHERE key=?", (f"sync_token:{cal_id}",))
        token = None if full else (row["value"] if row else None)
        try:
            data = fetch_all(cal_id, token)
        except Exception as e:  # noqa: BLE001
            results.append({"calendar_id": cal_id, "error": str(e)})
            continue
        if data.get("expired"):
            try:
                data = fetch_all(cal_id, None)
            except Exception as e:  # noqa: BLE001
                results.append({"calendar_id": cal_id, "error": str(e)})
                continue
        events = data.get("items", [])
        n = 0
        with db.tx() as c:
            for ev in events:
                if ev.get("status") == "cancelled":
                    c.execute("UPDATE calendar_events SET status='cancelled', updated_at=? WHERE id=?",
                              (utils.now_iso(), ev["id"]))
                    continue
                start = (ev.get("start") or {}).get("dateTime") or (ev.get("start") or {}).get("date")
                end = (ev.get("end") or {}).get("dateTime") or (ev.get("end") or {}).get("date")
                c.execute(
                    """INSERT INTO calendar_events(id, calendar_id, summary, description, location,
                       start_at, end_at, is_all_day, status, source, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?, 'google', ?)
                       ON CONFLICT(id) DO UPDATE SET summary=excluded.summary, description=excluded.description,
                       location=excluded.location, start_at=excluded.start_at, end_at=excluded.end_at,
                       is_all_day=excluded.is_all_day, status=excluded.status, updated_at=excluded.updated_at""",
                    (ev["id"], cal_id, ev.get("summary", ""), ev.get("description", ""),
                     ev.get("location", ""), start, end,
                     1 if (ev.get("start") or {}).get("date") else 0, "confirmed", utils.now_iso()))
                n += 1
            if data.get("nextSyncToken"):
                c.execute("INSERT INTO settings(key, value) VALUES(?,?) "
                          "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                          (f"sync_token:{cal_id}", data["nextSyncToken"]))
        total += n
        results.append({"calendar_id": cal_id, "upserted": n, "full": token is None})
    return {"calendar": calendar, "upserted": total, "results": results, "cleanup": cleanup}
