"""영어 페이지 이동 회귀 테스트 — 이동해도 image_path(미리보기 그림)가 보존돼야 한다.

실제 data/portal.db를 건드리지 않기 위해 config.DB_PATH를 tmp 파일로 바꿔 migrate()한다.
"""
from app import config, db
from app.modules.english import move_pages, update_page


def _setup(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    db.migrate()
    with db.tx() as c:
        c.execute("INSERT INTO english_books(id, series_id, name, kind) VALUES (1, 1, 'A', 'picture')")
        c.execute("INSERT INTO english_books(id, series_id, name, kind) VALUES (2, 1, 'B', 'picture')")
        c.execute(
            "INSERT INTO english_pages(id, book_id, page_no, orig_name, image_path, kind) "
            "VALUES (1, 1, 1, 'p1.jpg', 'english/그림보고말하기/1/1/img/p1.jpg', 'picture')")


def test_move_pages_preserves_image_path(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    r = move_pages({"page_ids": [1], "book_id": 2})
    assert r == {"ok": True, "moved": 1}
    row = db.query_one("SELECT book_id, image_path FROM english_pages WHERE id=1")
    assert row["book_id"] == 2
    assert row["image_path"] == "english/그림보고말하기/1/1/img/p1.jpg"


def test_update_page_move_preserves_image_path(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    assert update_page(1, {"book_id": 2}) == {"ok": True}
    row = db.query_one("SELECT book_id, image_path FROM english_pages WHERE id=1")
    assert row["book_id"] == 2
    assert row["image_path"] == "english/그림보고말하기/1/1/img/p1.jpg"
