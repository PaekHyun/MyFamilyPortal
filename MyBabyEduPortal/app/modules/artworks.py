"""모듈 13 — 작품(아이의 작품 게시판). Family 전용.

서브탭(artwork_categories)별 게시판. 제목+본문+사진/영상/음성 첨부.
보기 형식·페이지당 개수는 설정 키(artworks_view_mode/artworks_page_size).
"""
from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from .. import config, db, utils

router = APIRouter(prefix="/api/v1/artworks", tags=["artworks"])

KINDS = {"photo": "image/", "video": "video/", "audio": "audio/"}


def _kind_of(mime: str) -> str | None:
    for kind, prefix in KINDS.items():
        if (mime or "").startswith(prefix):
            return kind
    return None


def _with_media(rows) -> list[dict]:
    out = [dict(r) for r in rows]
    if out:
        ids = [r["id"] for r in out]
        ph = ",".join("?" * len(ids))
        atts: dict[int, list] = {}
        for a in db.query(
                f"SELECT * FROM artwork_media WHERE artwork_id IN ({ph}) ORDER BY id", tuple(ids)):
            atts.setdefault(a["artwork_id"], []).append(dict(a))
        for r in out:
            r["media"] = atts.get(r["id"], [])
    return out


@router.get("/categories")
def list_categories():
    return {"categories": [dict(r) for r in db.query(
        "SELECT * FROM artwork_categories ORDER BY sort_order, id")]}


@router.get("")
def list_artworks(category_id: int | None = None, page: int = 1, size: int = 12):
    page = max(1, page)
    size = max(1, min(100, size))
    where = " WHERE deleted_at IS NULL"
    params: list = []
    if category_id:
        where += " AND category_id = ?"
        params.append(category_id)
    total = db.query_one(f"SELECT COUNT(*) AS c FROM artworks{where}", tuple(params))["c"]
    rows = db.query(f"SELECT * FROM artworks{where} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                    tuple(params + [size, (page - 1) * size]))
    return {"items": _with_media(rows), "total": total, "page": page, "size": size}


@router.get("/{artwork_id}")
def get_artwork(artwork_id: int):
    row = db.query_one("SELECT * FROM artworks WHERE id=? AND deleted_at IS NULL", (artwork_id,))
    if not row:
        raise HTTPException(404, "artwork not found")
    return _with_media([row])[0]


@router.post("")
async def create_artwork(
        title: str = Form(""), body: str = Form(""), author: str = Form(""),
        category_id: int | None = Form(None),
        media: list[UploadFile] | None = File(None)):
    if not title.strip():
        raise HTTPException(400, "제목을 입력하세요")
    if category_id and not db.query_one("SELECT 1 FROM artwork_categories WHERE id=?", (category_id,)):
        raise HTTPException(400, "서브탭이 올바르지 않습니다")
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO artworks(category_id, title, body, author, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?)",
            (category_id, title.strip(), body, author.strip() or None, utils.now_iso(), utils.now_iso()))
        aid = cur.lastrowid
    for uf in (media or []):
        if not uf.filename:
            continue
        kind = _kind_of(uf.content_type or "")
        if not kind:
            raise HTTPException(415, f"지원하지 않는 파일 형식: {uf.filename} ({uf.content_type})")
        meta = await utils.save_upload_stream("artworks", uf.filename, uf, str(aid),
                                              mime=uf.content_type)
        with db.tx() as c:
            c.execute("INSERT INTO artwork_media(artwork_id, kind, rel_path, mime, bytes, created_at) "
                      "VALUES (?,?,?,?,?,?)",
                      (aid, kind, meta["rel_path"], uf.content_type, meta.get("bytes"), utils.now_iso()))
    return get_artwork(aid)


@router.patch("/{artwork_id}")
def update_artwork(artwork_id: int, payload: dict):
    if not db.query_one("SELECT 1 FROM artworks WHERE id=? AND deleted_at IS NULL", (artwork_id,)):
        raise HTTPException(404, "artwork not found")
    sets, params = [], []
    if "title" in payload:
        if not str(payload["title"]).strip():
            raise HTTPException(400, "제목을 입력하세요")
        sets.append("title = ?"); params.append(str(payload["title"]).strip())
    if "body" in payload:
        sets.append("body = ?"); params.append(str(payload["body"]))
    if "author" in payload:
        sets.append("author = ?"); params.append(str(payload["author"]).strip() or None)
    if "category_id" in payload:
        sets.append("category_id = ?"); params.append(payload["category_id"] or None)
    if not sets:
        return get_artwork(artwork_id)
    sets.append("updated_at = ?"); params += [utils.now_iso(), artwork_id]
    with db.tx() as c:
        c.execute(f"UPDATE artworks SET {', '.join(sets)} WHERE id=?", tuple(params))
    return get_artwork(artwork_id)


@router.delete("/{artwork_id}")
def delete_artwork(artwork_id: int):
    row = db.query_one("SELECT * FROM artworks WHERE id=? AND deleted_at IS NULL", (artwork_id,))
    if not row:
        raise HTTPException(404, "artwork not found")
    medias = db.query("SELECT rel_path FROM artwork_media WHERE artwork_id=?", (artwork_id,))
    with db.tx() as c:
        c.execute("UPDATE artworks SET deleted_at=? WHERE id=?", (utils.now_iso(), artwork_id))
        c.execute("DELETE FROM artwork_media WHERE artwork_id=?", (artwork_id,))
    for m in medias:
        utils.delete_file(m["rel_path"])
    # 빈 폴더도 함께 제거(삭제된 게시글의 artworks/<id>/ 잔재 방지).
    try:
        (config.FILES_DIR / "artworks" / str(artwork_id)).rmdir()
    except OSError:  # noqa: BLE001
        pass
    return {"ok": True, "deleted": artwork_id}


@router.get("/media/{mid}")
def serve_media(mid: int):
    row = db.query_one("SELECT * FROM artwork_media WHERE id=?", (mid,))
    if not row:
        raise HTTPException(404, "media not found")
    fp = utils.abs_path(row["rel_path"])
    if not fp.exists():
        raise HTTPException(404, "file missing")
    if row["kind"] in ("video", "audio"):
        # 영상·음성은 Range 요청을 지원하는 FileResponse로(모바일 재생·시크).
        return FileResponse(str(fp), media_type=row["mime"] or "application/octet-stream",
                            filename=fp.name)
    try:
        return utils.file_response(row["rel_path"], row["mime"])
    except FileNotFoundError:
        raise HTTPException(404, "file missing")
