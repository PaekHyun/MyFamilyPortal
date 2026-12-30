"""앱 설정 — 경로·포트. 비밀값은 여기 두지 않는다(secrets/).

roadmap 원칙 5: 환경 의존 값(IP·키)은 저장소에 두지 않는다.
"""
from __future__ import annotations

import os
from pathlib import Path

# 프로젝트 루트 = app/ 의 부모
ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = ROOT / "data"
_LOCAL_FILES = DATA_DIR / "files"        # 첨부 파일 기본(로컬) — NAS 저장소로 전환 가능(storage.apply)
_LOCAL_EXPORTS = DATA_DIR / "exports"    # 내보내기 기본(로컬) — 실질 PDF는 files/exports/ 아래(Album·성장)
SECRETS_DIR = DATA_DIR / "secrets"       # 실제 비밀값(구글 설정·토큰·NAS 자격증명) — git 제외
CERTS_DIR = DATA_DIR / "certs"           # 자체 서명 TLS 인증서 — git 제외

DB_PATH = DATA_DIR / "portal.db"
STATIC_DIR = Path(__file__).resolve().parent / "static"

# ── NAS 저장소(첨부 파일만) — DB·시크릿·인증서는 항상 로컬 ──────────────────
# storage.apply()가 _storage_override를 켜고 끈다(인메모리 캐시 — config.FILES_DIR 접근마다 DB 쿼리 없음).
# FILES_DIR/EXPORTS_DIR는 모듈 __getattr__(PEP 562)로 동적 해석 → 호출부는 `config.FILES_DIR` 그대로 유지.
_storage_override: dict = {"files": None, "exports": None}


def _set_storage_override(files=None, exports=None) -> None:
    """저장소 오버라이드 설정/해제(None=로컬) — storage.apply()만 호출한다."""
    _storage_override["files"] = Path(files) if files else None
    _storage_override["exports"] = Path(exports) if exports else None


def files_dir() -> Path:
    """첨부 파일 루트 — NAS 저장소가 켜져 있으면 <NAS>/files, 아니면 로컬 data/files."""
    return _storage_override["files"] or _LOCAL_FILES


def exports_dir() -> Path:
    """내보내기 루트(EXPORTS_DIR 호환) — 실질 PDF는 files/exports/ 아래라 보통 로컬 기본값."""
    return _storage_override["exports"] or _LOCAL_EXPORTS


def local_files_dir() -> Path:
    """로컬 원본 data/files — NAS 이전(migration)의 복사 '원본'(전환 후에도 로컬 경로를 가리킨다)."""
    return _LOCAL_FILES


def local_exports_dir() -> Path:
    return _LOCAL_EXPORTS


def __getattr__(name: str):
    # PEP 562 — 외부에서 config.FILES_DIR / config.EXPORTS_DIR 로 접근할 때 동적 해석(호출 시점).
    if name == "FILES_DIR":
        return files_dir()
    if name == "EXPORTS_DIR":
        return exports_dir()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

# 서버 (LAN 전용 — 외부 노출 안 함, roadmap §3)
HOST = os.environ.get("PORTAL_HOST", "0.0.0.0")
PORT = int(os.environ.get("PORTAL_PORT", "8789"))
APP_SLUG = os.environ.get("PORTAL_APP_SLUG", "MyBabyEduPortal")  # NAS 저장소 분리(<루트>/<슬러그>/files)

# HTTPS(자체 서명) 사용 여부 — PORTAL_SSL=1 이면 켠다(모바일 마이크 대응)
SSL_ENABLED = os.environ.get("PORTAL_SSL", "0") == "1"

# QR/딥링크 생성용 베이스 URL (내부 IP 또는 호스트명 — 미정이므로 env로 주입 가능)
_SCHEME = "https" if SSL_ENABLED else "http"
BASE_URL = os.environ.get("PORTAL_BASE_URL", f"{_SCHEME}://{HOST}:{PORT}")

# 사용자가 직접 키를 채우는 JSON 파일. **data/secrets 한 곳만** 본다(2026-12-16 통일 — 루트 secrets/는 더 이상 읽지 않음).
KEYS_FILE = SECRETS_DIR / "_cred_key.json"
NAS_SECRETS_FILE = SECRETS_DIR / "nas.json"   # NAS 로그인 자격증명 {user,password} — 비밀값(git 제외·내보내기 제외)


def load_keys() -> dict:
    """data/secrets/_cred_key.json 을 읽는다. 섹션별·키별로 빈 값은 무시한다. 없거나 손상되어도 빈 dict."""
    import json as _json
    out: dict = {}
    try:
        if not KEYS_FILE.exists():
            return out
        data = _json.loads(KEYS_FILE.read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return out
    for sec, vals in data.items():
        if not isinstance(vals, dict):
            if vals not in ("", None):
                out[sec] = vals
            continue
        cur = out.setdefault(sec, {})
        for k, v in vals.items():
            if v not in ("", None):
                cur[k] = v
    return out

# 구글 캘린더 연동 (git 제외) — 명시 지정 방식
GOOGLE_CRED_FILE = SECRETS_DIR / "google_calendar.json"   # client_id/secret + calendar_ids
GOOGLE_TOKEN_FILE = SECRETS_DIR / "google_token.json"     # OAuth 토큰(자동 생성)
OAUTH_REDIRECT = BASE_URL.rstrip("/") + "/api/v1/calendar/oauth/callback"
GOOGLE_TZ = os.environ.get("PORTAL_TZ", "Asia/Seoul")     # 구글 이벤트 시간대

# 모듈 첨부 하위 폴더
# 첨부 서브디렉터리 — 포탈별로만 필요한 것만(분리 후 중복 폴더 방지).
_SUBDIRS_BY_SLUG = {
    "MyFamilyPortal": ["calendar", "diary-kid", "diary-parents", "notes", "board", "misc", "trips"],
    "MyBabyEduPortal": ["calendar", "english", "misc"],
}
FILES_SUBDIRS = _SUBDIRS_BY_SLUG.get(APP_SLUG, ["calendar", "misc"])


def ensure_dirs() -> None:
    # 로컬 기본 디렉터리만 매번 보장(저렴). NAS 디렉터리는 storage.apply()/migration이 1회 생성한다 —
    # db.connect()가 작업마다 ensure_dirs를 불러 NAS에서 매번 mkdir(SMB 왕복) 되는 일을 막는다.
    for d in (DATA_DIR, _LOCAL_FILES, SECRETS_DIR, CERTS_DIR):
        d.mkdir(parents=True, exist_ok=True)
    for sub in FILES_SUBDIRS:
        (_LOCAL_FILES / sub).mkdir(parents=True, exist_ok=True)
    (_LOCAL_FILES / "exports").mkdir(parents=True, exist_ok=True)
