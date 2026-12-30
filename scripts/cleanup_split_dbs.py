"""분리된 두 포탈의 DB·files를 자기 앱 것만 남도록 정리한다.

    python scripts/cleanup_split_dbs.py [--family 경로] [--edu 경로] [--force] [--dry-run]

기본값: MyFamilyPortal/data, MyBabyEduPortal/data

- DB: 자기 앱 전용이 아닌 테이블을 삭제한다(Family: english_*/progress_*/contest_*,
  Edu: diary_*/board_*/notes_*/trip_*·trips). 삭제 전 타임스탬프 백업(.bak-...)을 만든다.
- files: 자기 앱 서브디렉터리가 아닌 폴더를 삭제한다. 비어 있지 않으면 기본은
  경고만 하고 --force일 때만 삭제한다.
- data/exports(구 로컬 내보내기 폴더)가 비어 있으면 삭제한다.
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

EDU_ONLY = {
    "progress_subjects", "progress_logs", "progress_evaluations",
    "english_series", "english_books", "english_pages", "english_phrase_cache",
    "english_attempts", "english_targets", "english_vocabulary",
    "contest_topics", "contest_scripts", "contest_attempts",
}
FAMILY_ONLY = {
    "diary_kid_entries", "diary_kid_media",
    "diary_parents_entries", "diary_parents_media",
    "diary_parents_reactions", "diary_parents_comments",
    "board_posts", "board_media", "board_poll_options", "board_poll_votes", "board_checklist_items",
    "notes_folders", "notes_docs",
    "trips", "trip_activities", "trip_photos", "trip_cities", "trip_checklist",
    "trip_weather", "trip_places", "trip_costs", "trip_places_old",
}
KEEP_DIRS = {
    "MyFamilyPortal": {"calendar", "diary-kid", "diary-parents", "notes", "board", "misc", "trips", "exports"},
    "MyBabyEduPortal": {"calendar", "english", "misc", "exports"},
}


def cleanup_db(data_dir: Path, slug: str, dry_run: bool) -> None:
    db_path = data_dir / "portal.db"
    print(f"[{slug}] DB: {db_path}")
    if not db_path.exists():
        print("  없음 — 건너뜀")
        return
    drop = EDU_ONLY if slug == "MyFamilyPortal" else FAMILY_ONLY
    conn = sqlite3.connect(str(db_path))
    try:
        existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        targets = sorted(t for t in drop if t in existing)
        if not targets:
            print("  삭제할 테이블 없음")
            return
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM \"{t}\"").fetchone()[0] for t in targets}
        print("  삭제 대상: " + ", ".join(f"{t}({counts[t]})" for t in targets))
        if dry_run:
            print("  (dry-run — 삭제하지 않음)")
            return
        bak = db_path.with_name(db_path.name + ".bak-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
        shutil.copy2(db_path, bak)
        print(f"  백업: {bak}")
        for t in targets:
            conn.execute(f"DROP TABLE IF EXISTS \"{t}\"")
        conn.commit()
        print(f"  {len(targets)}개 테이블 삭제 완료")
    finally:
        conn.close()


def cleanup_files(data_dir: Path, slug: str, force: bool, dry_run: bool) -> None:
    files = data_dir / "files"
    print(f"[{slug}] files: {files}")
    if not files.is_dir():
        return
    keep = KEEP_DIRS[slug]
    for d in sorted(p for p in files.iterdir() if p.is_dir()):
        if d.name in keep or d.name.startswith("."):
            continue
        n_files = sum(1 for p in d.rglob("*") if p.is_file())
        if n_files and not force:
            print(f"  유지(파일 {n_files}개 — 삭제하려면 --force): {d.name}/")
            continue
        print(f"  {'삭제 예정' if dry_run else '삭제'}: {d.name}/ (파일 {n_files}개)")
        if not dry_run:
            shutil.rmtree(d)
    legacy_exports = data_dir / "exports"
    if legacy_exports.is_dir() and not any(legacy_exports.iterdir()):
        print(f"  {'삭제 예정' if dry_run else '삭제'}: data/exports (빈 폴더)")
        if not dry_run:
            legacy_exports.rmdir()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--family", type=Path, default=ROOT / "MyFamilyPortal" / "data")
    ap.add_argument("--edu", type=Path, default=ROOT / "MyBabyEduPortal" / "data")
    ap.add_argument("--force", action="store_true", help="비어 있지 않은 불필요 폴더도 삭제")
    ap.add_argument("--dry-run", action="store_true", help="실제 삭제 없이 대상만 출력")
    args = ap.parse_args(argv)
    print("주의: 두 서버가 중지돼 있어야 합니다.")
    cleanup_db(args.family, "MyFamilyPortal", args.dry_run)
    cleanup_files(args.family, "MyFamilyPortal", args.force, args.dry_run)
    cleanup_db(args.edu, "MyBabyEduPortal", args.dry_run)
    cleanup_files(args.edu, "MyBabyEduPortal", args.force, args.dry_run)
    print("완료.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
