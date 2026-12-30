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


def run_sync(calendar: str = "main", full: bool = False):
    """구글 → 로컬 동기화(수동/자동 공용).

    - calendar=main 이면 설정의 calendar_ids.main 목록(여러 캘린더)을 모두 동기화.
    - full=true 면 저장된 syncToken을 무시하고 전체를 다시 가져온다(페이지 끝까지).
    """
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
        # 전체 동기화(token 없음/만료 재조회)라면 구글에 없는 로컬 구글 행을 제거한다.
        # 반복 일정의 예외 인스턴스는 새 id로 오므로 옛 인스턴스 행이 남으면 2개로 보인다.
        # 증분 동기화에서는 구글에서 삭제된 것도 토큰 응답으로만 오므로 행을 지우지 않는다.
        full_fetch = token is None
        with db.tx() as c:
            if full_fetch:
                fetched = {ev["id"] for ev in events if ev.get("id")}
                stale = [r["id"] for r in c.execute(
                    "SELECT id FROM calendar_events WHERE calendar_id=? AND source='google' AND status!='cancelled'",
                    (cal_id,)).fetchall()]
                for sid in stale:
                    if sid not in fetched:
                        c.execute("UPDATE calendar_events SET status='cancelled', updated_at=? WHERE id=?",
                                  (utils.now_iso(), sid))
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
    return {"calendar": calendar, "upserted": total, "results": results}


@router.post("/sync")
def sync_now(calendar: str = "main", full: bool = False):
    """수동 동기화(홈 화면 🔄 버튼)."""
    return run_sync(calendar, full)
