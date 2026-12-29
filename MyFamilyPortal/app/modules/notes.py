"""모듈 8 — 노트 (Synapse 참고 내부 재구현).

MVP: 폴더/노트 CRUD + 초성 검색. Synapse 전체 기능 차용·재구현 범위는 추후 확정.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import db, utils

router = APIRouter(prefix="/api/v1/notes", tags=["notes"])


@router.get("/folders")
def list_folders():
    return {"folders": [dict(r) for r in db.query("SELECT * FROM notes_folders ORDER BY sort_order, name")]}


@router.post("/folders")
def create_folder(payload: dict):
    with db.tx() as c:
        cur = c.execute("INSERT INTO notes_folders(parent_id, name, sort_order) VALUES (?,?,?)",
                        (payload.get("parent_id"), payload.get("name", ""), payload.get("sort_order", 0)))
        return {"id": cur.lastrowid}


@router.get("/docs")
def list_docs(folder_id: int | None = None):
    if folder_id:
        rows = db.query("SELECT * FROM notes_docs WHERE deleted_at IS NULL AND folder_id=? ORDER BY sort_order, title",
                        (folder_id,))
    else:
        rows = db.query("SELECT * FROM notes_docs WHERE deleted_at IS NULL ORDER BY folder_id, sort_order, title")
    return {"docs": [dict(r) for r in rows]}


@router.post("/docs")
def create_doc(payload: dict):
    with db.tx() as c:
        cur = c.execute("INSERT INTO notes_docs(folder_id, title, body_md, sort_order, created_at, updated_at) "
                        "VALUES (?,?,?,?,?,?)",
                        (payload.get("folder_id"), payload.get("title", "새 노트"),
                         payload.get("body_md", ""), payload.get("sort_order", 0),
                         utils.now_iso(), utils.now_iso()))
        return {"id": cur.lastrowid}


@router.get("/docs/{did}")
def get_doc(did: int):
    row = db.query_one("SELECT * FROM notes_docs WHERE id=? AND deleted_at IS NULL", (did,))
    if not row:
        raise HTTPException(404, "doc not found")
    return dict(row)


@router.patch("/docs/{did}")
def update_doc(did: int, payload: dict):
    sets, params = [], []
    for f in ["title", "body_md", "folder_id", "sort_order"]:
        if f in payload:
            sets.append(f"{f} = ?"); params.append(payload[f])
    if sets:
        sets.append("updated_at = ?"); params += [utils.now_iso(), did]
        with db.tx() as c:
            c.execute(f"UPDATE notes_docs SET {', '.join(sets)} WHERE id = ?", tuple(params))
    return {"ok": True}


@router.delete("/docs/{did}")
def delete_doc(did: int):
    with db.tx() as c:
        c.execute("UPDATE notes_docs SET deleted_at=? WHERE id=?", (utils.now_iso(), did))
    return {"ok": True}


@router.get("/search")
def search(q: str = ""):
    rows = db.query("SELECT * FROM notes_docs WHERE deleted_at IS NULL")
    hits = [dict(r) for r in rows if utils.match_query(r["title"] + "\n" + (r["body_md"] or ""), q)]
    return {"docs": hits}
