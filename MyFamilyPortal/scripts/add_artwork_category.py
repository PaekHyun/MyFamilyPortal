"""작품 게시판 서브탭(카테고리) 추가 스크립트.

사용법:
    python scripts/add_artwork_category.py "학교"
    python scripts/add_artwork_category.py "음악학원" --sort 3
    python scripts/add_artwork_category.py "미술학원"   # 이미 있으면 아무것도 안 함

DB는 Family 포탈의 data/portal.db(app/config.py 기준)이며, 실행 전 migrate()를
돌려 테이블이 없으면 만든다. 서버가 켜져 있어도 SQLite WAL이라 안전하게 쓸 수 있다.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config, db, utils  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="작품 게시판 서브탭 추가")
    ap.add_argument("name", help="서브탭 이름 (예: 학교, 음악학원)")
    ap.add_argument("--sort", type=int, default=None,
                    help="정렬 순서(기본: 기존 최대값 + 1)")
    args = ap.parse_args()
    name = args.name.strip()
    if not name:
        print("이름이 비어 있습니다.")
        return 1

    config.ensure_dirs()
    db.migrate()
    row = db.query_one("SELECT id FROM artwork_categories WHERE name = ?", (name,))
    if row:
        print(f"이미 있습니다: {name} (id={row['id']}) — 변경 없음")
        return 0
    sort = args.sort
    if sort is None:
        mx = db.query_one("SELECT COALESCE(MAX(sort_order), 0) AS m FROM artwork_categories")["m"]
        sort = mx + 1
    with db.tx() as c:
        c.execute("INSERT INTO artwork_categories(name, sort_order, created_at) VALUES (?,?,?)",
                  (name, sort, utils.now_iso()))
    print(f"추가 완료: {name} (sort_order={sort})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
