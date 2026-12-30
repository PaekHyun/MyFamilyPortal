"""MyFamilyPortal_Old의 DB·파일을 분리된 두 포탈로 복사한다.

사용(두 서버 중지 후):
    python scripts/port_old_db.py [--source 경로] [--family 경로] [--edu 경로]
                                  [--no-files] [--no-secrets] [--dry-run]

기본값:
    --source  ../MyFamilyPortal_Old/data/portal.db  (git 제외 폴더 — Old 클론에는 없을 수 있다)
    --family  MyFamilyPortal/data
    --edu     MyBabyEduPortal/data

동작:
    - Family: DB 전체 백업 복사 + files/ 전체 복사.
    - Edu:    DB 백업 후 가족 전용 테이블(diary/board/notes/trips/album/key_dates) 삭제,
              files/english·english-attempts·exports만 복사.
    - secrets(_cred_key·google_*·nas): 목적지에 없을 때만 복사(--no-secrets로 제외).
    - 목적지 DB가 있으면 타임스탬프 백업(.bak-YYYYmmdd-HHMMSS)을 먼저 만든다.
    - SQLite Online Backup API로 복사해 WAL이 있는 상태에서도 일관된 스냅샷을 얻는다.
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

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


def _backup_db(src: Path, dst: Path) -> None:
    """SQLite Online Backup API로 src -> dst 복사."""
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


def _table_count(conn: sqlite3.Connection, table: str) -> int:
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    except sqlite3.OperationalError:
        return -1


def _source_files_roots(src_db: Path, src_data: Path) -> list[Path]:
    """소스 첨부 루트 후보: 로컬 data/files + (Old가 NAS 사용 중이었다면) NAS <nas_path>/files.

    Old 포탈은 슬러그 도입 전이라 NAS 루트 바로 아래 files/를 썼다. DB만 복사하면
    사진 파일이 없어 serve_photo가 404가 된다 — 그래서 NAS 루트도 소스로 포함한다.
    """
    roots = [src_data / "files"]
    try:
        conn = sqlite3.connect(f"file:{src_db}?mode=ro", uri=True)
        try:
            row = dict(conn.execute(
                "SELECT key, value FROM settings WHERE key IN ('nas_enabled', 'nas_path')").fetchall())
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        return roots
    if row.get("nas_enabled") == "1" and (row.get("nas_path") or "").strip():
        roots.append(Path(row["nas_path"]) / "files")
    return roots


def _copy_files(src_files: Path, dst_files: Path, subdirs: tuple[str, ...] | None, dry_run: bool) -> int:
    if not src_files.is_dir():
        print(f"  files 없음 — 건너뜀: {src_files}")
        return 0
    copied = 0
    targets = (subdirs or tuple(p.name for p in src_files.iterdir() if p.is_dir()))
    for name in targets:
        s = src_files / name
        if not s.is_dir():
            continue
        for f in s.rglob("*"):
            if not f.is_file():
                continue
            d = dst_files / f.relative_to(src_files)
            if dry_run:
                copied += 1
                continue
            d.parent.mkdir(parents=True, exist_ok=True)
            if not d.exists() or d.stat().st_size != f.stat().st_size:
                shutil.copy2(f, d)
                copied += 1
    return copied


def _backup_existing(dst_db: Path) -> Path | None:
    if not dst_db.exists():
        return None
    bak = dst_db.with_name(dst_db.name + ".bak-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(dst_db, bak)
    return bak


def port_family(src_db: Path, family_data: Path, do_files: bool, dry_run: bool) -> None:
    print(f"[Family] {src_db} -> {family_data / 'portal.db'}")
    if dry_run:
        print("  (dry-run — 복사하지 않음)")
        return
    bak = _backup_existing(family_data / "portal.db")
    if bak:
        print(f"  기존 DB 백업: {bak}")
    family_data.mkdir(parents=True, exist_ok=True)
    _backup_db(src_db, family_data / "portal.db")
    if do_files:
        n = sum(_copy_files(root, family_data / "files", None, dry_run)
                for root in _source_files_roots(src_db, src_db.parent))
        print(f"  files 복사: {n}개")


def port_edu(src_db: Path, edu_data: Path, do_files: bool, dry_run: bool) -> None:
    print(f"[Edu] {src_db} -> {edu_data / 'portal.db'} (교육 테이블만)")
    if dry_run:
        print("  (dry-run — 복사하지 않음)")
        return
    bak = _backup_existing(edu_data / "portal.db")
    if bak:
        print(f"  기존 DB 백업: {bak}")
    edu_data.mkdir(parents=True, exist_ok=True)
    _backup_db(src_db, edu_data / "portal.db")
    conn = sqlite3.connect(str(edu_data / "portal.db"))
    try:
        before = {t: _table_count(conn, t) for t in EDU_DROP_TABLES}
        for t in EDU_DROP_TABLES:
            conn.execute(f"DROP TABLE IF EXISTS {t}")
        conn.commit()
        print(f"  삭제한 가족 테이블: {', '.join(f'{t}({before[t]})' for t in EDU_DROP_TABLES if before[t] >= 0)}")
        keep = ["english_pages", "english_books", "progress_logs", "contest_attempts", "gamification"]
        print("  유지 행수: " + ", ".join(f"{t}={_table_count(conn, t)}" for t in keep))
    finally:
        conn.close()
    if do_files:
        n = sum(_copy_files(root, edu_data / "files", EDU_FILE_SUBDIRS, dry_run)
                for root in _source_files_roots(src_db, src_db.parent))
        print(f"  files 복사(english·english-attempts·exports): {n}개")


def port_secrets(src_data: Path, dst_data: Path, dry_run: bool) -> None:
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
    ap.add_argument("--no-files", action="store_true", help="files/ 복사 제외(DB만)")
    ap.add_argument("--no-secrets", action="store_true", help="secrets 복사 제외")
    ap.add_argument("--dry-run", action="store_true", help="실제 복사 없이 계획만 출력")
    args = ap.parse_args(argv)

    if not args.source.exists():
        print(f"오류: 소스 DB가 없습니다: {args.source}")
        print("  MyFamilyPortal_Old 클론에는 data/(git 제외)가 없습니다. "
              "미니 PC에서 Old 포탈이 쓰던 data/portal.db를 이 경로에 복사한 뒤 다시 실행하세요.")
        return 1
    print("주의: 두 서버(Family 8990 · Edu 8789)가 중지돼 있어야 합니다. 실행 중이면 중단하세요.")
    port_family(args.source, args.family, not args.no_files, args.dry_run)
    port_edu(args.source, args.edu, not args.no_files, args.dry_run)
    if not args.no_secrets:
        port_secrets(args.source.parent, args.family, args.dry_run)
        port_secrets(args.source.parent, args.edu, args.dry_run)
    print("완료. 각 포탈에서 서버를 다시 시작해 확인하세요.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
