"""모듈 7 — 가족 소통 게시판 (포스트·메모·공지·투표·체크리스트 + 수동 정렬 + SSE)."""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from .. import db, utils

router = APIRouter(prefix="/api/v1/board", tags=["board"])

# SSE 구독자 큐 (단일 프로세스 전제)
_subscribers: set[asyncio.Queue] = set()


def notify(event: dict) -> None:
    for q in list(_subscribers):
        try:
            q.put_nowait(event)
        except Exception:
            pass


@router.get("/posts")
def list_posts(kind: str | None = None, author: str | None = None, limit: int = 100):
    sql = "SELECT * FROM board_posts WHERE deleted_at IS NULL"
    params: list = []
    if kind:
        sql += " AND kind = ?"; params.append(kind)
    if author:
        sql += " AND author = ?"; params.append(author)
    sql += " ORDER BY pinned DESC, sort_order IS NULL, sort_order ASC, posted_at DESC LIMIT ?"
    params.append(limit)
    posts = [dict(r) for r in db.query(sql, tuple(params))]
    for p in posts:
        p["media"] = [dict(m) for m in db.query("SELECT * FROM board_media WHERE post_id=?", (p["id"],))]
        if p["kind"] == "poll":
            p["options"] = [dict(o) for o in db.query(
                "SELECT o.*, (SELECT COUNT(*) FROM board_poll_votes v WHERE v.option_id=o.id) AS votes "
                "FROM board_poll_options o WHERE o.post_id=? ORDER BY o.sort_order", (p["id"],))]
        if p["kind"] == "checklist":
            p["items"] = [dict(i) for i in db.query(
                "SELECT * FROM board_checklist_items WHERE post_id=? ORDER BY sort_order", (p["id"],))]
    return {"posts": posts}


@router.post("/posts")
def create_post(payload: dict):
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO board_posts(kind, author, body, pinned, posted_at, edited_at) VALUES (?,?,?,?,?,?)",
            (payload.get("kind", "post"), payload.get("author", ""), payload.get("body", ""),
             1 if payload.get("pinned") else 0, utils.now_iso(), utils.now_iso()))
        pid = cur.lastrowid
        for i, opt in enumerate(payload.get("options", [])):
            label = opt.get("label") if isinstance(opt, dict) else str(opt)
            c.execute("INSERT INTO board_poll_options(post_id, label, sort_order) VALUES (?,?,?)", (pid, label, i))
        for i, item in enumerate(payload.get("items", [])):
            text = item.get("text") if isinstance(item, dict) else str(item)
            c.execute("INSERT INTO board_checklist_items(post_id, text, sort_order) VALUES (?,?,?)", (pid, text, i))
    notify({"type": "post_created", "id": pid})
    return {"id": pid}


@router.patch("/posts/{pid}")
def update_post(pid: int, payload: dict):
    sets, params = [], []
    for f in ["kind", "author", "body"]:
        if f in payload:
            sets.append(f"{f} = ?"); params.append(payload[f])
    if "pinned" in payload:
        sets.append("pinned = ?"); params.append(1 if payload["pinned"] else 0)
    if sets:
        sets.append("edited_at = ?"); params += [utils.now_iso(), pid]
        with db.tx() as c:
            c.execute(f"UPDATE board_posts SET {', '.join(sets)} WHERE id = ?", tuple(params))
    notify({"type": "post_updated", "id": pid})
    return {"ok": True}


@router.delete("/posts/{pid}")
def delete_post(pid: int):
    with db.tx() as c:
        c.execute("UPDATE board_posts SET deleted_at=? WHERE id=?", (utils.now_iso(), pid))
    notify({"type": "post_deleted", "id": pid})
    return {"ok": True}


@router.post("/posts/{pid}/pin")
def pin(pid: int, payload: dict | None = None):
    pinned = 1 if (payload or {}).get("pinned", True) else 0
    with db.tx() as c:
        c.execute("UPDATE board_posts SET pinned=? WHERE id=?", (pinned, pid))
    return {"ok": True, "pinned": pinned}


@router.post("/posts/reorder")
def reorder(payload: dict):
    """순서 배열 일괄 저장(단일 큐)."""
    order = payload.get("order", [])
    with db.tx() as c:
        for i, pid in enumerate(order):
            c.execute("UPDATE board_posts SET sort_order=? WHERE id=?", (i, pid))
    return {"ok": True, "count": len(order)}


@router.post("/posts/{pid}/vote")
def vote(pid: int, payload: dict):
    with db.tx() as c:
        c.execute("INSERT OR REPLACE INTO board_poll_votes(post_id, option_id, author, created_at) "
                  "VALUES (?,?,?,?)", (pid, payload.get("option_id"), payload.get("author", ""), utils.now_iso()))
    return {"ok": True}


@router.post("/posts/{pid}/check/{item_id}")
def check_item(pid: int, item_id: int):
    with db.tx() as c:
        c.execute("UPDATE board_checklist_items SET done = 1 - done WHERE id=? AND post_id=?", (item_id, pid))
    return {"ok": True}


@router.post("/posts/{pid}/media")
async def upload_media(pid: int, files: list[UploadFile] = File(...)):
    saved = []
    for uf in files:
        data = await uf.read()
        meta = utils.save_upload("board", uf.filename or "photo.jpg", data, str(pid))
        with db.tx() as c:
            cur = c.execute("INSERT INTO board_media(post_id, rel_path, mime, bytes, created_at) VALUES (?,?,?,?,?)",
                            (pid, meta["rel_path"], meta["mime"], meta["bytes"], utils.now_iso()))
        saved.append({"id": cur.lastrowid, "rel_path": meta["rel_path"]})
    return {"media": saved}


@router.get("/media/{mid}")
def serve_media(mid: int):
    row = db.query_one("SELECT rel_path, mime FROM board_media WHERE id=?", (mid,))
    if not row:
        raise HTTPException(404, "media not found")
    try:
        return utils.file_response(row["rel_path"], row["mime"])
    except FileNotFoundError:
        raise HTTPException(404, "file missing")


@router.get("/widget")
def widget(limit: int = 5):
    posts = db.query("SELECT * FROM board_posts WHERE deleted_at IS NULL "
                     "ORDER BY pinned DESC, posted_at DESC LIMIT ?", (limit,))
    return {"posts": [dict(p) for p in posts]}


@router.get("/events")
async def events(request: Request):
    """SSE — 새 글 알림(30초 하트비트)."""
    q: asyncio.Queue = asyncio.Queue()
    _subscribers.add(q)

    async def gen():
        try:
            yield "retry: 3000\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=30)
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            _subscribers.discard(q)

    return StreamingResponse(gen(), media_type="text/event-stream")
