"""Edu 앨범 — 성장 내보내기 이력 조회·다운로드·삭제.

PDF 생성은 progress.export_growth(POST /api/v1/progress/export)가 담당하고,
이력은 album_exports(modules='progress')에 쌓인다. 연간 앨범(Family 전용)은 없다.
"""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException

from .. import db, utils

router = APIRouter(prefix="/api/v1/album", tags=["album"])


@router.get("/export/{eid}/download")
def download(eid: int):
    row = db.query_one("SELECT rel_path FROM album_exports WHERE id=?", (eid,))
    if not row:
        raise HTTPException(404, "export not found")
    try:
        return utils.file_response(row["rel_path"], "application/pdf", filename=os.path.basename(row["rel_path"]))
    except FileNotFoundError:
        raise HTTPException(404, "file missing")


@router.delete("/export/{eid}")
def delete_export(eid: int):
    """내보내기 이력 삭제 — PDF 파일 + 행 함께 삭제."""
    row = db.query_one("SELECT rel_path FROM album_exports WHERE id = ?", (eid,))
    if not row:
        raise HTTPException(404, "export not found")
    utils.delete_file(row["rel_path"])
    with db.tx() as c:
        c.execute("DELETE FROM album_exports WHERE id = ?", (eid,))
    return {"ok": True, "deleted": eid}


@router.get("/exports")
def list_exports():
    return {"exports": [dict(r) for r in db.query(
        "SELECT * FROM album_exports WHERE modules='progress' ORDER BY created_at DESC LIMIT 50")]}
