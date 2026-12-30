"""작품 게시판: 카테고리 시드·목록 페이지네이션·생성/삭제 검증."""
import asyncio
import io
import shutil
from pathlib import Path

import pytest
from fastapi import UploadFile

from app import config, db
from app.modules import artworks as aw


@pytest.fixture()
def fam_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "portal.db")
    monkeypatch.setattr(config, "_LOCAL_FILES", tmp_path / "files")
    config.ensure_dirs()
    db.migrate()
    return tmp_path


def _mk_upload(name, data=b"x", content_type="image/png"):
    return UploadFile(filename=name, file=io.BytesIO(data), headers={"content-type": content_type})


def test_categories_seeded(fam_db):
    cats = aw.list_categories()["categories"]
    assert [c["name"] for c in cats] == ["유치원", "미술학원"]


def test_create_and_list(fam_db):
    cats = aw.list_categories()["categories"]
    art = asyncio.run(aw.create_artwork(
        title="해바라기", body="유치원에서 그린 그림", author="",
        category_id=cats[0]["id"],
        media=[_mk_upload("sun.jpg", b"jpgdata", "image/jpeg")]))
    assert art["title"] == "해바라기"
    assert art["media"][0]["kind"] == "photo"
    assert (fam_db / "files" / "artworks" / str(art["id"])).exists()
    d = aw.list_artworks(category_id=cats[0]["id"], page=1, size=12)
    assert d["total"] == 1 and d["items"][0]["id"] == art["id"]
    # 다른 서브탭에는 안 보임
    assert aw.list_artworks(category_id=cats[1]["id"])["total"] == 0


def test_bad_mime_rejected(fam_db):
    with pytest.raises(Exception):
        asyncio.run(aw.create_artwork(
            title="x", body="", author="", category_id=None,
            media=[_mk_upload("doc.pdf", b"pdf", "application/pdf")]))


def test_delete_removes_media_rows_and_file(fam_db):
    art = asyncio.run(aw.create_artwork(
        title="삭제 테스트", body="", author="", category_id=None,
        media=[_mk_upload("a.jpg", b"data", "image/jpeg")]))
    fp = fam_db / "files" / "artworks" / str(art["id"]) / art["media"][0]["rel_path"].split("/")[-1]
    assert fp.exists()
    aw.delete_artwork(art["id"])
    assert not fp.exists()
    assert aw.list_artworks()["total"] == 0
    assert db.query_one("SELECT COUNT(*) AS c FROM artwork_media")["c"] == 0
