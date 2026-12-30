"""SQLite 계층 — 단일 portal.db. 모든 텍스트·메타는 DB(roadmap §2 데이터 원칙).

- 테이블 접두어로 모듈 구분(calendar_*, diary_kid_*, ...).
- 스키마는 schema_version 으로 관리하고 CREATE TABLE IF NOT EXISTS 로 멱등 적용.
- 쓰기는 짧은 트랜잭션(원칙 3: 리소스당 기록자 하나 — 단일 DB 큐 역할).
"""
from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime

from . import config
from .utils import now_iso

SCHEMA_VERSION = 1

_SCHEMA = """
-- 전역 설정(key-value: 홈 위젯 순서, LLM 설정, 앨범 옵션 등)
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

-- 사용자 프로필(이름으로 구분; 아이 1명 + 부모 등)
CREATE TABLE IF NOT EXISTS profiles (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    kind       TEXT DEFAULT 'child',   -- child / parent / etc
    created_at TEXT
);

-- 게이미피케이션(모듈 6)
CREATE TABLE IF NOT EXISTS gamification (
    profile_id     INTEGER PRIMARY KEY,
    streak_current INTEGER DEFAULT 0,
    streak_best    INTEGER DEFAULT 0,
    level          INTEGER DEFAULT 1,
    points         INTEGER DEFAULT 0,
    updated_at     TEXT
);

-- ── 모듈 2 Calendar ──────────────────────────────
CREATE TABLE IF NOT EXISTS calendar_events (
    id            TEXT PRIMARY KEY,   -- 구글 event id (수동 입력이면 로컬 id)
    calendar_id   TEXT DEFAULT 'local',
    summary       TEXT,
    description   TEXT,
    location      TEXT,
    start_at      TEXT,               -- ISO8601
    end_at        TEXT,
    is_all_day    INTEGER DEFAULT 0,
    status        TEXT DEFAULT 'confirmed',
    source        TEXT DEFAULT 'local', -- local / google
    updated_at    TEXT
);
CREATE TABLE IF NOT EXISTS calendar_key_dates (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    label      TEXT NOT NULL,
    date       TEXT NOT NULL,          -- YYYY-MM-DD
    recurring  INTEGER DEFAULT 1,
    person     TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS calendar_sync_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id    TEXT,
    kind        TEXT,                   -- conflict/apply/cancel
    detail      TEXT,
    at          TEXT
);
CREATE TABLE IF NOT EXISTS calendar_attachments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id   TEXT,
    file_name  TEXT,
    rel_path   TEXT,
    mime       TEXT,
    bytes      INTEGER,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_cal_events_start ON calendar_events(start_at);
CREATE INDEX IF NOT EXISTS idx_cal_events_cal ON calendar_events(calendar_id);
CREATE INDEX IF NOT EXISTS idx_cal_att_event ON calendar_attachments(event_id);

-- ── 모듈 3 아이 일기장 ───────────────────────────
CREATE TABLE IF NOT EXISTS diary_kid_entries (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    diary_date  TEXT NOT NULL,          -- YYYY-MM-DD
    title       TEXT,
    note        TEXT,
    crop_status TEXT DEFAULT 'none',    -- none/ok/crop_failed/original_only
    guide_json  TEXT,
    album_pick  INTEGER DEFAULT 0,
    cover_media_id INTEGER,             -- 대표그림(media id)
    calendar_event_id TEXT,             -- 아이 일기를 구글 캘린더 종일 일정으로 미러링
    mirror_dirty INTEGER DEFAULT 0,     -- 1=로컬 저장 후 아직 구글 미전송
    created_at  TEXT,
    updated_at  TEXT,
    deleted_at  TEXT
);
CREATE TABLE IF NOT EXISTS diary_kid_media (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id   INTEGER,
    role       TEXT,                    -- original/cropped/thumb/voice/video
    rel_path   TEXT,
    mime       TEXT,
    bytes      INTEGER,
    group_id   TEXT,                    -- 같은 업로드(원본+크롭+썸네일) 묶음 키
    created_at TEXT
);

-- ── 모듈 4 엄마아빠 일기장 ───────────────────────
CREATE TABLE IF NOT EXISTS diary_parents_entries (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    author            TEXT,
    diary_date        TEXT NOT NULL,
    title             TEXT,
    body              TEXT,
    mood              TEXT,
    calendar_event_id TEXT,
    mirror_status     TEXT DEFAULT 'local',  -- local/pending/synced/failed
    cover_media_id    INTEGER,               -- 대표그림(diary_parents_media id)
    mirror_dirty      INTEGER DEFAULT 0,     -- 1=로컬 저장 후 아직 구글 미전송
    created_at        TEXT,
    updated_at        TEXT,
    deleted_at        TEXT
);
CREATE TABLE IF NOT EXISTS diary_parents_media (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id   INTEGER,
    kind       TEXT,                    -- photo/voice/video
    rel_path   TEXT,
    mime       TEXT,
    bytes      INTEGER,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS diary_parents_reactions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id   INTEGER,
    author     TEXT,
    created_at TEXT,
    UNIQUE(entry_id, author)
);
CREATE TABLE IF NOT EXISTS diary_parents_comments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id   INTEGER,
    author     TEXT,
    body       TEXT,
    created_at TEXT
);

-- ── 모듈 5 성장(매일의 공부 누적) ─────────────────
CREATE TABLE IF NOT EXISTS progress_subjects (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT,
    kind       TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS progress_logs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id INTEGER,
    log_date   TEXT,
    minutes    INTEGER,
    range_from TEXT,
    range_to   TEXT,
    note       TEXT,
    source     TEXT DEFAULT 'manual',
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS progress_evaluations (
    log_date   TEXT PRIMARY KEY,
    text       TEXT,
    created_at TEXT
);

-- ── 모듈 6 영어 수업 도구 ────────────────────────
CREATE TABLE IF NOT EXISTS english_series (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    kind TEXT DEFAULT 'read'      -- read(따라 읽기) / picture(그림 보고 말하기)
);
CREATE TABLE IF NOT EXISTS english_books (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    series_id INTEGER,
    name      TEXT,
    kind      TEXT DEFAULT 'read'      -- read(따라 읽기) / picture(그림 보고 말하기)
);
CREATE TABLE IF NOT EXISTS english_pages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id     INTEGER,
    page_no     INTEGER,
    orig_name   TEXT,                    -- 업로드 원본 파일명(정렬·트리 표시)
    ocr_text    TEXT,
    translation TEXT,
    audio_path  TEXT,
    image_path  TEXT,                    -- 페이지 대표 이미지(상대경로)
    kind        TEXT DEFAULT 'read',     -- read / picture
    text_en     TEXT,                    -- picture: AI 설명(마지막 생성 단계)
    text_ko     TEXT,                    -- picture: 번역
    created_at  TEXT
);
-- 그림 보고 말하기: (페이지 × 단계) 별 AI 설명 캐시(재생성 없이 재사용)
CREATE TABLE IF NOT EXISTS english_phrase_cache (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    page_id    INTEGER,
    level      INTEGER,
    text_en    TEXT,
    text_ko    TEXT,
    audio_path TEXT,
    created_at TEXT,
    UNIQUE(page_id, level)
);
CREATE TABLE IF NOT EXISTS english_attempts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id      INTEGER,
    prompt_text     TEXT,
    recognized_text TEXT,
    correction      TEXT,
    score           INTEGER,
    created_at      TEXT,
    -- 2026-12-16 녹음 채점(모듈 6): 모드·페이지·오디오·상세 JSON·참고 텍스트·채점 출처
    mode            TEXT,
    page_id         INTEGER,
    audio_path      TEXT,
    detail          TEXT,
    reference_text  TEXT,
    source          TEXT
);
-- ── 말하기 대회(모듈 6 확장): 주제·참여자별 대본·촬영 시도 ──
CREATE TABLE IF NOT EXISTS contest_topics (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    title      TEXT,
    note       TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS contest_scripts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    topic_id    INTEGER,
    participant TEXT,        -- dad(아빠) / mom(엄마) / siyeon(시연)
    level       TEXT,        -- 자유 입력(초급 1, 중급 2, 고급 1 …) — datalist 제안 목록 + 자유 입력
    script_en   TEXT,
    script_ko   TEXT,
    created_at  TEXT
);
CREATE TABLE IF NOT EXISTS contest_attempts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    script_id       INTEGER,
    participant     TEXT,
    video_path      TEXT,    -- 기록용 촬영 영상(rel_path)
    audio_path      TEXT,    -- 평가용 WAV(rel_path)
    status          TEXT DEFAULT 'pending',  -- pending(저장만) / evaluated / failed
    azure_scores    TEXT,    -- JSON: pron/accuracy/fluency/completeness/prosody + words
    stt_text        TEXT,    -- Whisper STT 인식 문장(항상 병행)
    recognized_text TEXT,    -- LLM 피드백 입력용 인식 문장(azure 우선, 없으면 STT)
    feedback        TEXT,    -- LLM 피드백(대회 전용 프롬프트)
    feedback_source TEXT,
    score           INTEGER, -- Azure pron 없으면 STT 유사도
    detail          TEXT,    -- JSON: 평가 메타(azure_ok, stt_ok, error)
    created_at      TEXT,
    evaluated_at    TEXT
);
-- 그림 보고 말하기: 짧은 목표 문장 캐시(LLM 생성 — 채점 참고 텍스트용, 페이지×단계별)
CREATE TABLE IF NOT EXISTS english_targets (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    page_id    INTEGER,
    level      INTEGER,
    sentence   TEXT,
    created_at TEXT,
    UNIQUE(page_id, level)
);
CREATE TABLE IF NOT EXISTS english_vocabulary (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id INTEGER,
    word       TEXT,
    meaning    TEXT,               -- 대표 뜻(간단)
    meanings   TEXT,               -- 영한 목록 JSON [{meaning, example_en, example_ko}]
    en_defs    TEXT,               -- 영영 목록 JSON [{pos, definition, example}]
    page_id    INTEGER,
    created_at TEXT
);

-- ── 모듈 7 가족 게시판 ───────────────────────────
CREATE TABLE IF NOT EXISTS board_posts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    kind       TEXT DEFAULT 'post',     -- post/memo/notice/poll/checklist
    author     TEXT,
    body       TEXT,
    pinned     INTEGER DEFAULT 0,
    sort_order INTEGER,
    posted_at  TEXT,
    edited_at  TEXT,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS board_media (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id    INTEGER,
    rel_path   TEXT,
    mime       TEXT,
    bytes      INTEGER,
    created_at TEXT
);
-- ── 모듈 13 작품(아이의 작품 게시판) ───────────────────
CREATE TABLE IF NOT EXISTS artwork_categories (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    sort_order INTEGER DEFAULT 0,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS artworks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER,
    title      TEXT NOT NULL DEFAULT '',
    body       TEXT NOT NULL DEFAULT '',
    author     TEXT,
    created_at TEXT,
    updated_at TEXT,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS artwork_media (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    artwork_id INTEGER,
    kind       TEXT,                    -- photo / video / audio
    rel_path   TEXT,
    mime       TEXT,
    bytes      INTEGER,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS board_poll_options (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id    INTEGER,
    label      TEXT,
    sort_order INTEGER
);
CREATE TABLE IF NOT EXISTS board_poll_votes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id    INTEGER,
    option_id  INTEGER,
    author     TEXT,
    created_at TEXT,
    UNIQUE(post_id, author)
);
CREATE TABLE IF NOT EXISTS board_checklist_items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id    INTEGER,
    text       TEXT,
    done       INTEGER DEFAULT 0,
    sort_order INTEGER
);

-- ── 모듈 8 노트 ─────────────────────────────────
CREATE TABLE IF NOT EXISTS notes_folders (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    parent_id  INTEGER,
    name       TEXT,
    sort_order INTEGER
);
CREATE TABLE IF NOT EXISTS notes_docs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    folder_id  INTEGER,
    title      TEXT,
    body_md    TEXT,
    sort_order INTEGER,
    created_at TEXT,
    updated_at TEXT,
    deleted_at TEXT
);

-- ── 모듈 10 연간 앨범 ────────────────────────────
CREATE TABLE IF NOT EXISTS album_exports (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    date_from    TEXT,
    date_to      TEXT,
    modules      TEXT,
    options_json TEXT,
    rel_path     TEXT,
    bytes        INTEGER,
    status       TEXT DEFAULT 'done',
    created_at   TEXT
);

-- ── 모듈 12 여행 ────────────────────────────
-- 여행 1건(trips) — 국내(domestic)/해외(overseas). cities·members는 JSON 배열 문자열.
CREATE TABLE IF NOT EXISTS trips (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    title        TEXT NOT NULL,
    start_date   TEXT NOT NULL,
    end_date     TEXT,
    trip_type    TEXT NOT NULL DEFAULT 'domestic',
    regions      TEXT,
    cities       TEXT,
    transport    TEXT,
    lodging      TEXT,
    total_cost   INTEGER,
    members      TEXT,
    cover_file   TEXT,
    notes        TEXT,
    source       TEXT NOT NULL DEFAULT 'manual',
    sort_order   INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_trips_start ON trips(start_date);
CREATE INDEX IF NOT EXISTS idx_trips_type ON trips(trip_type);

-- 날짜별 활동(일정). day_index=여행 within 일차(1부터), date=실날짜, time_slot='09:00' 등.
CREATE TABLE IF NOT EXISTS trip_activities (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id      INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    day_index    INTEGER,
    date         TEXT,
    time_slot    TEXT,
    category     TEXT NOT NULL DEFAULT 'etc',
    title        TEXT NOT NULL,
    detail       TEXT,
    place_link   TEXT,
    price        INTEGER,
    sort_order   INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_acts_trip ON trip_activities(trip_id);

-- 여행 사진 — rel_path는 config.FILES_DIR 기준(NAS 설정 자동 추종). activity_id는 선택 연결.
CREATE TABLE IF NOT EXISTS trip_photos (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id      INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    activity_id  INTEGER REFERENCES trip_activities(id) ON DELETE SET NULL,
    rel_path     TEXT NOT NULL,
    thumb_path   TEXT,
    mime         TEXT,
    bytes        INTEGER,
    sha256       TEXT,
    caption      TEXT,
    taken_at     TEXT,
    sort_order   INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_photos_trip ON trip_photos(trip_id);

-- 도시 레지스트리(지도 핀·방문 횟수 집계용). name UNIQUE. 방문 횟수는 trips.cities에서 동적 계산.
CREATE TABLE IF NOT EXISTS trip_cities (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL UNIQUE,
    region       TEXT,
    trip_type    TEXT NOT NULL DEFAULT 'domestic',
    lat          REAL,
    lng          REAL
);

-- 여행 준비물 체크리스트(템플릿 자동 생성 후 개별 토글/추가). 기본 템플릿은 trips.py.
CREATE TABLE IF NOT EXISTS trip_checklist (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id    INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    group_name TEXT,
    label      TEXT NOT NULL,
    done       INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_checklist_trip ON trip_checklist(trip_id);

-- 날짜별 날씨·기온 메모(임포트 그리드 날씨 행 / 수동 입력).
CREATE TABLE IF NOT EXISTS trip_weather (
    trip_id    INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    date       TEXT NOT NULL,
    weather    TEXT,
    PRIMARY KEY (trip_id, date)
);

-- 맛집·숙소 전용 기록(일정 그리드와 별개 구역). 시간은 없고 날짜만.
CREATE TABLE IF NOT EXISTS trip_places (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id    INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL CHECK (kind IN ('food','stay')),
    date       TEXT NOT NULL,
    title      TEXT NOT NULL,
    detail     TEXT,
    place_link TEXT,
    price      INTEGER,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_places_trip ON trip_places(trip_id);

-- 직접 입력 경비(일정 price와 별개). 날짜는 선택(없으면 빈 문자열).
CREATE TABLE IF NOT EXISTS trip_costs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id    INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    date       TEXT,
    title      TEXT NOT NULL,
    amount     INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_costs_trip ON trip_costs(trip_id);

CREATE TABLE IF NOT EXISTS schema_version (version INTEGER);
"""


def connect() -> sqlite3.Connection:
    config.ensure_dirs()
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")     # roadmap §3: WAL(백업 일관성)
    except sqlite3.OperationalError:
        # 일시적 I/O 오류(체크포인트 경합 등)로 WAL 전환이 실패해도 연결은 이미
        # 열려 있다 — 요청 전체를 죽이지 않고 기존 저널 모드로 계속 진행한다.
        pass
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def tx():
    """짧은 쓰기 트랜잭션(단일 큐 역할)."""
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def query(sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    conn = connect()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def query_one(sql: str, params: tuple = ()):
    rows = query(sql, params)
    return rows[0] if rows else None


# 포탈별 전용 테이블 — migrate()는 자기 앱 테이블만 만든다(분리 후 중복 방지).
_EDU_ONLY_TABLES = {
    "progress_subjects", "progress_logs", "progress_evaluations",
    "english_series", "english_books", "english_pages", "english_phrase_cache",
    "english_attempts", "english_targets", "english_vocabulary",
    "contest_topics", "contest_scripts", "contest_attempts",
    "artwork_categories", "artworks", "artwork_media",
}
_FAMILY_ONLY_TABLES = {
    "diary_kid_entries", "diary_kid_media",
    "diary_parents_entries", "diary_parents_media",
    "diary_parents_reactions", "diary_parents_comments",
    "board_posts", "board_media", "board_poll_options", "board_poll_votes", "board_checklist_items",
    "notes_folders", "notes_docs",
    "trips", "trip_activities", "trip_photos", "trip_cities", "trip_checklist",
    "trip_weather", "trip_places", "trip_costs",
}
# album_exports는 성장 내보내기(Edu)·앨범 내보내기(Family) 양쪽에서 쓰므로 공통.


def _filtered_schema() -> str:
    excluded = _EDU_ONLY_TABLES if config.APP_SLUG == "MyFamilyPortal" else _FAMILY_ONLY_TABLES
    chunks = re.split(r"(?=CREATE TABLE IF NOT EXISTS )", _SCHEMA)
    kept = []
    for chunk in chunks:
        m = re.match(r"CREATE TABLE IF NOT EXISTS (\w+)", chunk)
        if not m or m.group(1) not in excluded:
            kept.append(chunk)
    return "".join(kept)


def migrate() -> None:
    conn = connect()
    try:
        conn.executescript(_filtered_schema())
        # 기존 DB에 누락된 컬럼 보강(멱등)
        _add_column_if_missing(conn, "trips", "memo", "TEXT")
        _add_column_if_missing(conn, "diary_kid_entries", "cover_media_id", "INTEGER")
        if config.APP_SLUG == "MyBabyEduPortal":
            conn.execute(
                "INSERT INTO artwork_categories(name, sort_order, created_at) "
                "SELECT '유치원', 1, ? WHERE NOT EXISTS (SELECT 1 FROM artwork_categories)", (now_iso(),))
            conn.execute(
                "INSERT INTO artwork_categories(name, sort_order, created_at) "
                "SELECT '미술학원', 2, ? WHERE NOT EXISTS (SELECT 1 FROM artwork_categories WHERE name='미술학원')", (now_iso(),))
        # trip_places.date NOT NULL → nullable 재구축(맛집·숙소 날짜 선택 등록)
        try:
            _cols = {r[1]: r for r in conn.execute("PRAGMA table_info(trip_places)")}
            if _cols.get("date") and _cols["date"][3] == 1:
                conn.execute("ALTER TABLE trip_places RENAME TO trip_places_old")
                conn.executescript(
                    "CREATE TABLE trip_places ("
                    " id INTEGER PRIMARY KEY AUTOINCREMENT,"
                    " trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,"
                    " kind TEXT NOT NULL CHECK (kind IN ('food','stay')),"
                    " date TEXT, title TEXT NOT NULL, detail TEXT, place_link TEXT,"
                    " price INTEGER, sort_order INTEGER NOT NULL DEFAULT 0, created_at TEXT);"
                    " CREATE INDEX idx_places_trip ON trip_places(trip_id);"
                    " INSERT INTO trip_places SELECT * FROM trip_places_old;"
                    " DROP TABLE trip_places_old;")
                conn.commit()
        except Exception:  # noqa: BLE001 — 재구축 실패 시 기존 테이블 유지
            pass
        _add_column_if_missing(conn, "diary_kid_entries", "calendar_event_id", "TEXT")
        _add_column_if_missing(conn, "diary_kid_entries", "mirror_dirty", "INTEGER DEFAULT 0")
        _add_column_if_missing(conn, "diary_kid_media", "group_id", "TEXT")
        _add_column_if_missing(conn, "diary_parents_entries", "cover_media_id", "INTEGER")
        _add_column_if_missing(conn, "english_pages", "image_path", "TEXT")
        _add_column_if_missing(conn, "english_pages", "orig_name", "TEXT")
        _add_column_if_missing(conn, "english_vocabulary", "meanings", "TEXT")
        _add_column_if_missing(conn, "english_vocabulary", "en_defs", "TEXT")
        _add_column_if_missing(conn, "english_books", "kind", "TEXT DEFAULT 'read'")
        _add_column_if_missing(conn, "english_series", "kind", "TEXT DEFAULT 'read'")
        _add_column_if_missing(conn, "english_pages", "kind", "TEXT DEFAULT 'read'")
        _add_column_if_missing(conn, "english_pages", "text_en", "TEXT")
        _add_column_if_missing(conn, "english_pages", "text_ko", "TEXT")
        _add_column_if_missing(conn, "english_pages", "merged_from", "TEXT")  # JSON: 합쳐진 원본 페이지 id 목록
        _add_column_if_missing(conn, "diary_parents_entries", "mirror_dirty", "INTEGER DEFAULT 0")
        # english_attempts 확장(2026-12-16 녹음 채점)
        _add_column_if_missing(conn, "english_attempts", "mode", "TEXT")
        _add_column_if_missing(conn, "english_attempts", "page_id", "INTEGER")
        _add_column_if_missing(conn, "english_attempts", "audio_path", "TEXT")
        _add_column_if_missing(conn, "english_attempts", "detail", "TEXT")
        _add_column_if_missing(conn, "english_attempts", "reference_text", "TEXT")
        _add_column_if_missing(conn, "english_attempts", "source", "TEXT")
        # 성장 탭(모듈 5) 재구축 — 과목 기준값·자동 과목·정렬, 로그 값, 녹음 시간
        _add_column_if_missing(conn, "progress_subjects", "baseline", "REAL DEFAULT 0")
        _add_column_if_missing(conn, "progress_subjects", "auto", "INTEGER DEFAULT 0")
        _add_column_if_missing(conn, "progress_subjects", "sort", "INTEGER DEFAULT 0")
        _add_column_if_missing(conn, "progress_logs", "value", "REAL")
        _add_column_if_missing(conn, "english_attempts", "duration_sec", "REAL")
        # 기본 과목 시드(비어 있을 때만) — 국어·수학·독서·영어 + 포털 영어 말하기(자동)
        if "progress_subjects" in _filtered_tables(conn) and conn.execute("SELECT COUNT(*) FROM progress_subjects").fetchone()[0] == 0:
            _now = datetime.now().isoformat(timespec="seconds")
            for _name, _kind, _base, _auto, _sort in (
                ("국어", "minutes", 30, 0, 1),
                ("수학", "minutes", 30, 0, 2),
                ("독서", "books", 5, 0, 3),
                ("영어", "minutes", 30, 0, 4),
                ("영어 말하기", "minutes", 5, 1, 5),
            ):
                conn.execute("INSERT INTO progress_subjects(name, kind, baseline, auto, sort, created_at) "
                             "VALUES (?,?,?,?,?,?)", (_name, _kind, _base, _auto, _sort, _now))
        row = conn.execute("SELECT version FROM schema_version").fetchone()
        if row is None:
            conn.execute("INSERT INTO schema_version(version) VALUES (?)", (SCHEMA_VERSION,))
        conn.commit()
    finally:
        conn.close()


def _filtered_tables(conn) -> set:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _add_column_if_missing(conn, table: str, column: str, decl: str) -> None:
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
    if not cols:  # 포탈별 전용 테이블이 없는 앱에서는 건너뜀
        return
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
