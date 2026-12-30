"""MyFamilyPortal_Old의 DB·자료를 새 두 포탈(MyFamilyPortal / MyBabyEduPortal)로 복사한다.

사용(두 서버 중지 후):
    python scripts/port_to_new_portals.py [--source 경로] [--family 경로] [--edu 경로]
                                          [--storage-root 경로] [--dry-run]

기본값:
    --source        ../MyFamilyPortal_Old/data/portal.db
    --family        MyFamilyPortal/data
    --edu            MyBabyEduPortal/data
    --storage-root  소스 DB의 nas_path (없으면 오류 — --storage-root로 지정)

동작:
    - Family: DB 전체를 백업 복사. Edu: DB 백업 후 가족 전용 테이블 삭제.
    - 두 목적지 DB에 nas_enabled=1, nas_path=<저장소 루트>를 설정한다.
    - 저장소 루트 아래 <슬러그>/files 를 만들고, 소스 자료를 그 안에 복사한다:
        MyFamilyPortal/files/  — 전체 자료(로컬 data/files + 구 NAS <루트>/files)
        MyBabyEduPortal/files/ — english·english-attempts·exports만
      DB의 rel_path는 그대로라서, 두 앱은 <저장소 루트>/<슬러그>/files 를 읽는다.
    - secrets(nas.json 등)는 목적지에 없을 때만 복사한다.
    - 목적지 DB가 있으면 타임스탬프 백업(.bak-YYYYmmdd-HHMMSS)을 먼저 만든다.
    - SQLite Online Backup API로 일관된 스냅샷을 복사한다.
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FILES_SUBDIRS = ("calendar", "diary-kid", "diary-parents", "english",
                 "notes", "board", "misc", "trips", "english-attempts", "exports")

EDU_DROP_TABLES = [
    "diary_kid_entries", "diary_kid_media",
    "diary_parents_entries", "diary_parents_media",
    "diary_parents_reactions", "diary_parents_comments",
    "board_posts", "board_media", "board_poll_options", "board_poll_votes", "board_checklist_items",
    "notes_folders", "notes_docs",
    "trips", "trip_activities", "trip_photos", "trip_cities", "trip_checklist",
    "trip_weather", "trip_places", "trip_costs",
    "album_exports", "calendar_key_dates",
]
EDU_FILE_SUBDIRS = ("english", "english-attempts", "exports")
SECRET_FILES = ("_cred_key.json", "google_calendar.json", "google_token.json", "nas.json")


# ── 헬퍼 ──────────────────────────────────────────────────────────────
def _backup_db(src: Path, dst: Path) -> None:
    src_conn = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    try:
        if dst.exists():
            dst.unlink()
        dst_conn = sqlite3.connect(str(dst))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
    finally:
        src_conn.close()


def _set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT INTO settings(key, value) VALUES (?, ?) "
                 "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))


def _table_count(conn: sqlite3.Connection, table: str) -> int:
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    except sqlite3.OperationalError:
        return -1


def _backup_existing(dst_db: Path) -> Path | None:
    if not dst_db.exists():
        return None
    bak = dst_db.with_name(dst_db.name + ".bak-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(dst_db, bak)
    return bak


def _source_settings(src_db: Path) -> dict[str, str]:
    conn = sqlite3.connect(f"file:{src_db}?mode=ro", uri=True)
    try:
        return dict(conn.execute("SELECT key, value FROM settings").fetchall())
    finally:
        conn.close()


def _source_files_roots(src_db: Path, storage_root: Path) -> list[Path]:
    """소스 자료 루트: 로컬 data/files + 구 NAS <루트>/files(슬러그 이전 레이아웃)."""
    roots = [src_db.parent / "files", storage_root / "files"]
    seen: list[Path] = []
    for r in roots:
        if r not in seen:
            seen.append(r)
    return seen


def _copy_files(src_root: Path, dst_files: Path, subdirs: tuple[str, ...] | None, dry_run: bool) -> int:
    """src_root 아래 자료를 dst_files에 병합 복사(같은 크기면 건너뜀)."""
    if not src_root.is_dir():
        return 0
    copied = 0
    if subdirs is None:
        candidates = [p for p in src_root.rglob("*") if p.is_file()]
    else:
        candidates = [p for s in subdirs for p in (src_root / s).rglob("*") if p.is_file()]
    for f in candidates:
        d = dst_files / f.relative_to(src_root)
        if dry_run:
            copied += 1
            continue
        if d.exists() and d.stat().st_size == f.stat().st_size:
            continue
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, d)
        copied += 1
    return copied


# ── 포탈별 복사 ───────────────────────────────────────────────────────
def _prepare_db(src_db: Path, data_dir: Path, slug: str, storage_root: Path,
                edu: bool, dry_run: bool) -> None:
    print(f"[{slug}] {src_db} -> {data_dir / 'portal.db'}")
    if dry_run:
        print("  (dry-run — 복사하지 않음)")
        return
    bak = _backup_existing(data_dir / "portal.db")
    if bak:
        print(f"  기존 DB 백업: {bak}")
    data_dir.mkdir(parents=True, exist_ok=True)
    _backup_db(src_db, data_dir / "portal.db")
    conn = sqlite3.connect(str(data_dir / "portal.db"))
    try:
        _set_setting(conn, "nas_enabled", "1")
        _set_setting(conn, "nas_path", str(storage_root))
        if edu:
            before = {t: _table_count(conn, t) for t in EDU_DROP_TABLES}
            for t in EDU_DROP_TABLES:
                conn.execute(f"DROP TABLE IF EXISTS {t}")
            print("  삭제한 가족 테이블: " + ", ".join(
                f"{t}({before[t]})" for t in EDU_DROP_TABLES if before[t] >= 0))
        conn.commit()
    finally:
        conn.close()
    print(f"  저장소 설정: nas_enabled=1, nas_path={storage_root}")


def _prepare_files(src_db: Path, storage_root: Path, slug: str,
                   subdirs: tuple[str, ...] | None, dry_run: bool) -> None:
    dst_files = storage_root / slug / "files"
    print(f"[{slug}] 자료 -> {dst_files}")
    if dry_run:
        print("  (dry-run — 복사하지 않음)")
        return
    for sub in FILES_SUBDIRS:
        (dst_files / sub).mkdir(parents=True, exist_ok=True)
    n = 0
    for root in _source_files_roots(src_db, storage_root):
        n += _copy_files(root, dst_files, subdirs, dry_run)
    print(f"  자료 복사: {n}개 파일")


def _port_secrets(src_data: Path, dst_data: Path, dry_run: bool) -> None:
    src, dst = src_data / "secrets", dst_data / "secrets"
    if not src.is_dir():
        return
    for name in SECRET_FILES:
        s = src / name
        if not s.exists():
            continue
        d = dst / name
        if d.exists():
            print(f"  secrets/{name} — 목적지 있음, 유지")
        elif dry_run:
            print(f"  secrets/{name} — 복사 예정")
        else:
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, d)
            print(f"  secrets/{name} — 복사")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=Path, default=ROOT.parent / "MyFamilyPortal_Old" / "data" / "portal.db")
    ap.add_argument("--family", type=Path, default=ROOT / "MyFamilyPortal" / "data")
    ap.add_argument("--edu", type=Path, default=ROOT / "MyBabyEduPortal" / "data")
    ap.add_argument("--storage-root", type=Path, default=None,
                    help="저장소 루트(기본: 소스 DB의 nas_path). <루트>/<슬러그>/files 구조를 만든다.")
    ap.add_argument("--dry-run", action="store_true", help="실제 복사 없이 계획만 출력")
    args = ap.parse_args(argv)

    if not args.source.exists():
        print(f"오류: 소스 DB가 없습니다: {args.source}")
        print("  Old 포탈이 쓰던 data/portal.db를 이 경로에 복사한 뒤 다시 실행하세요.")
        return 1
    settings = _source_settings(args.source)
    storage_root = args.storage_root or (Path(settings["nas_path"]) if settings.get("nas_path", "").strip() else None)
    if storage_root is None:
        print("오류: 저장소 루트를 알 수 없습니다(소스 DB에 nas_path 없음). --storage-root를 지정하세요.")
        return 1
    print("주의: 두 서버(Family 8990 · Edu 8789)가 중지돼 있어야 합니다.")
    print(f"저장소 루트: {storage_root}")
    _prepare_db(args.source, args.family, "MyFamilyPortal", storage_root, edu=False, dry_run=args.dry_run)
    _prepare_files(args.source, storage_root, "MyFamilyPortal", None, args.dry_run)
    _prepare_db(args.source, args.edu, "MyBabyEduPortal", storage_root, edu=True, dry_run=args.dry_run)
    _prepare_files(args.source, storage_root, "MyBabyEduPortal", EDU_FILE_SUBDIRS, args.dry_run)
    _port_secrets(args.source.parent, args.family, args.dry_run)
    _port_secrets(args.source.parent, args.edu, args.dry_run)
    print("완료. 각 포탈에서 서버를 다시 시작해 확인하세요.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
