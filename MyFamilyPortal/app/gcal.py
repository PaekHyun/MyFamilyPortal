"""구글 캘린더 연동 서비스 (OAuth 2.0 + Calendar API v3).

외부 라이브러리 없이 httpx로 Google REST 엔드포인트를 직접 호출한다(폐쇄망 대비).

- 자격증명: data/secrets/google_calendar.json (client_id/secret + calendar_ids) — 사용자가 명시 지정
- 토큰: data/secrets/google_token.json (최초 동의 후 자동 저장/갱신)
- 흐름: /calendar/oauth/start → Google 동의 → /calendar/oauth/callback(코드 교환·저장)
"""
from __future__ import annotations

import json
import time
import urllib.parse
from datetime import date, timedelta
from pathlib import Path

import httpx

from . import config

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/calendar/v3"
DEFAULT_SCOPES = ["https://www.googleapis.com/auth/calendar"]

# list_calendars 결과 캐시(TTL 120초) — 화면 새로고침마다 구글 호출하지 않도록.
_CALS_CACHE: dict = {"at": 0.0, "items": []}
_CALS_TTL = 120.0


# ── 설정/토큰 파일 ────────────────────────────────
# _cred_key.json 과 동일하게 **data/secrets 한 곳만** 본다(2026-12-16 통일 — 루트 secrets/ 폴백 제거).
def _cred_path() -> Path:
    return config.GOOGLE_CRED_FILE


def _token_path() -> Path:
    return config.GOOGLE_TOKEN_FILE


def load_config() -> dict:
    p = _cred_path()
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(cfg: dict) -> None:
    config.ensure_dirs()
    _cred_path().write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def load_token() -> dict:
    p = _token_path()
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_token(tok: dict) -> None:
    config.ensure_dirs()
    _token_path().write_text(json.dumps(tok, ensure_ascii=False, indent=2), encoding="utf-8")


def is_configured() -> bool:
    cfg = load_config()
    return bool(cfg.get("client_id") and cfg.get("client_secret"))


def is_connected() -> bool:
    return bool(load_token().get("refresh_token"))


# ── OAuth ────────────────────────────────────────
def auth_url() -> str:
    cfg = load_config()
    scopes = cfg.get("scopes") or DEFAULT_SCOPES
    params = {
        "client_id": cfg["client_id"],
        "redirect_uri": config.OAUTH_REDIRECT,
        "response_type": "code",
        "scope": " ".join(scopes),
        "access_type": "offline",     # refresh_token 발급
        "prompt": "consent",          # 매번 refresh_token 확보(최초 1회)
        "include_granted_scopes": "true",
    }
    return AUTH_URL + "?" + urllib.parse.urlencode(params)


def exchange_code(code: str) -> dict:
    cfg = load_config()
    data = {
        "code": code,
        "client_id": cfg["client_id"],
        "client_secret": cfg["client_secret"],
        "redirect_uri": config.OAUTH_REDIRECT,
        "grant_type": "authorization_code",
    }
    with httpx.Client(timeout=30) as c:
        r = c.post(TOKEN_URL, data=data)
    r.raise_for_status()
    tok = r.json()
    tok["expires_at"] = time.time() + tok.get("expires_in", 3600) - 60
    save_token(tok)
    return tok


def access_token() -> str:
    tok = load_token()
    if not tok:
        raise RuntimeError("구글 캘린더 미인증 — /api/v1/calendar/oauth/start 실행 필요")
    if tok.get("access_token") and tok.get("expires_at", 0) > time.time():
        return tok["access_token"]
    # 갱신
    cfg = load_config()
    data = {
        "client_id": cfg["client_id"],
        "client_secret": cfg["client_secret"],
        "refresh_token": tok.get("refresh_token"),
        "grant_type": "refresh_token",
    }
    with httpx.Client(timeout=30) as c:
        r = c.post(TOKEN_URL, data=data)
    if r.status_code >= 400:
        # 400 등 오류 — 응답 본문(error/error_description)에 실제 사유가 있다
        # (raise_for_status는 일반 메시지만 내보내 invalid_grant 사유가 배너에 그대로 노출됐음)
        try:
            _b = r.json()
            _e = str(_b.get("error") or "")
            _d = str(_b.get("error_description") or "")
        except Exception:  # noqa: BLE001
            _e = _d = ""
        _known = {
            "invalid_grant": "구글 재인증이 필요합니다 — 리프레시 토큰이 만료(동의화면 테스트 상태 7일) 또는 폐기됨",
            "invalid_client": "client_id/client_secret 불일치 — data/secrets/google_calendar.json 확인",
        }
        _msg = _known.get(_e) or f"구글 토큰 요청 거부 ({_e or 'HTTP ' + str(r.status_code)})"
        raise RuntimeError(_msg + (f" — {_d}" if _d else "") + " — /api/v1/calendar/oauth/start 로 재연결")
    r.raise_for_status()
    new = r.json()
    tok["access_token"] = new["access_token"]
    tok["expires_at"] = time.time() + new.get("expires_in", 3600) - 60
    save_token(tok)
    return tok["access_token"]


# ── API 호출 ─────────────────────────────────────
def _headers() -> dict:
    return {"Authorization": f"Bearer {access_token()}"}


def list_calendars(force: bool = False) -> list[dict]:
    now = time.time()
    if not force and _CALS_CACHE["items"] and (now - _CALS_CACHE["at"]) < _CALS_TTL:
        return _CALS_CACHE["items"]
    with httpx.Client(timeout=30) as c:
        r = c.get(f"{API}/users/me/calendarList", headers=_headers())
    r.raise_for_status()
    items = r.json().get("items", [])
    _CALS_CACHE["at"] = now
    _CALS_CACHE["items"] = items
    return items


def list_events(calendar_id: str, sync_token: str | None = None,
                time_min: str | None = None, single_events: bool = True,
                page_token: str | None = None) -> dict:
    params = {"maxResults": 250, "singleEvents": "true" if single_events else "false",
              "orderBy": "startTime"}
    if sync_token:
        params = {"syncToken": sync_token, "maxResults": 250}
    elif time_min:
        params["timeMin"] = time_min
    if page_token:
        params["pageToken"] = page_token
    with httpx.Client(timeout=30) as c:
        r = c.get(f"{API}/calendars/{urllib.parse.quote(calendar_id)}/events",
                  headers=_headers(), params=params)
    if r.status_code == 410:  # syncToken 만료 → 전체 재동기화 필요
        return {"expired": True}
    r.raise_for_status()
    return r.json()


def insert_event(calendar_id: str, body: dict) -> dict:
    with httpx.Client(timeout=30) as c:
        r = c.post(f"{API}/calendars/{urllib.parse.quote(calendar_id)}/events",
                   headers=_headers(), json=body)
    r.raise_for_status()
    return r.json()


def patch_event(calendar_id: str, event_id: str, body: dict) -> dict:
    with httpx.Client(timeout=30) as c:
        r = c.patch(f"{API}/calendars/{urllib.parse.quote(calendar_id)}/events/{urllib.parse.quote(event_id)}",
                    headers=_headers(), json=body)
    r.raise_for_status()
    return r.json()


def get_event(calendar_id: str, event_id: str) -> dict | None:
    """이벤트 전체 조회(역방향 편집 동기화용). 없음(cancelled/404/410)·오류면 None."""
    try:
        with httpx.Client(timeout=30) as c:
            r = c.get(f"{API}/calendars/{urllib.parse.quote(calendar_id)}/events/{urllib.parse.quote(event_id)}",
                      headers=_headers())
    except Exception:  # noqa: BLE001
        return None
    if r.status_code in (404, 410):
        return None
    if r.status_code != 200:
        return None
    ev = r.json()
    return None if ev.get("status") == "cancelled" else ev


def delete_event(calendar_id: str, event_id: str) -> None:
    with httpx.Client(timeout=30) as c:
        r = c.delete(f"{API}/calendars/{urllib.parse.quote(calendar_id)}/events/{urllib.parse.quote(event_id)}",
                     headers=_headers())
    if r.status_code not in (200, 204, 404, 410):
        r.raise_for_status()


def event_exists(calendar_id: str, event_id: str) -> bool | None:
    """구글 이벤트 존재 확인.

    True=존재(confirmed/tentative), False=삭제됨(cancelled/404/410), None=판단 불가(오류).
    역방향 동기화(구글에서 지운 일기를 포털에 반영)에 사용한다.
    """
    try:
        with httpx.Client(timeout=30) as c:
            r = c.get(f"{API}/calendars/{urllib.parse.quote(calendar_id)}/events/{urllib.parse.quote(event_id)}",
                      headers=_headers())
    except Exception:  # noqa: BLE001
        return None
    if r.status_code in (404, 410):
        return False
    if r.status_code != 200:
        return None
    return r.json().get("status") != "cancelled"


def build_event_body(summary: str, description: str, location: str,
                     start_at: str, end_at: str, is_all_day: bool) -> dict:
    """로컬 저장값 → 구글 이벤트 본문. 종일 일정은 날짜(종료 배타적)로 변환."""
    body: dict = {"summary": summary or "(제목없음)"}
    if description:
        body["description"] = description
    if location:
        body["location"] = location
    if is_all_day:
        sd = (start_at or "")[:10]
        ed = (end_at or start_at or "")[:10]
        if sd and (not ed or ed <= sd):
            try:
                ed = (date.fromisoformat(sd) + timedelta(days=1)).isoformat()
            except ValueError:
                ed = sd
        body["start"] = {"date": sd}
        body["end"] = {"date": ed or sd}
    else:
        tz = getattr(config, "GOOGLE_TZ", "Asia/Seoul")
        st = (start_at or "").replace(" ", "T")
        en = (end_at or start_at or "").replace(" ", "T")
        # 구글은 dateTime 에 초(:SS)와 시간대가 필요하다. 없으면 채운다.
        body["start"] = {"dateTime": _with_seconds(st), "timeZone": tz}
        body["end"] = {"dateTime": _with_seconds(en), "timeZone": tz}
    return body


def _with_seconds(dt: str) -> str:
    """'YYYY-MM-DDTHH:MM' → 'YYYY-MM-DDTHH:MM:00' (오프셋 있으면 유지)."""
    if not dt:
        return dt
    if len(dt) == 16:  # 초 없음
        return dt + ":00"
    return dt


def status() -> dict:
    cfg = load_config()
    return {
        "configured": is_configured(),
        "connected": is_connected(),
        "calendar_ids": cfg.get("calendar_ids", {}),
        "main_calendar_ids": main_calendar_ids(),
        "calendar_catalog": calendar_catalog(),
        "cred_file": str(_cred_path()),
        "token_file": str(_token_path()),
    }


def main_calendar_ids() -> list[str]:
    """동기화할 메인 캘린더 ID 목록.

    - calendar_ids.main 이 list면 그대로 사용.
    - 문자열이면 [문자열] (하위 호환).
    - 없으면 ['primary'].
    """
    cfg = load_config()
    ids = (cfg.get("calendar_ids") or {}).get("main", ["primary"])
    if isinstance(ids, str):
        ids = [ids]
    return [i for i in ids if i] or ["primary"]


def calendar_catalog() -> list[dict]:
    """캘린더 탭에 표시할 캘린더 목록.

    이름 우선순위: calendar_labels(직접 지정) → 구글 캘린더 실제 이름(summary) → id.
    라벨을 쓰지 않아도 화면에 사람이 읽는 이름이 뜨도록 자동 폴백한다.
    "primary" 별칭은 실제 primary 캘린더의 이름으로 해석한다(2026-12-16 수정 —
    기존엔 name_by_id가 실 ID 기준이라 "primary"가 리터럴 그대로 노출됐음).
    """
    cfg = load_config()
    labels = cfg.get("calendar_labels") or {}
    # 구글에서 실제 캘린더 이름을 가져와 폴백으로 쓴다(미연결이면 빈 dict).
    name_by_id: dict[str, str] = {}
    primary_item: dict | None = None
    try:
        for c in list_calendars():
            if c.get("id") and c.get("summary"):
                name_by_id[c["id"]] = c["summary"]
            if c.get("primary") is True and primary_item is None:
                primary_item = c
    except Exception:  # noqa: BLE001
        pass
    # "primary" 별칭 → 실제 primary 캘린더 이름 매핑(라벨이 없을 때만 폴백으로 사용)
    if primary_item and primary_item.get("id"):
        real = name_by_id.get(primary_item["id"], "")
        if real:
            name_by_id.setdefault("primary", real)
    out = []
    for cid in main_calendar_ids():
        name = labels.get(cid) or name_by_id.get(cid)
        if not name:
            # 최후 폴백: id 앞부분만(긴 해시 노출 방지)
            name = cid if "@" not in cid else cid.split("@")[0][:12] + "…"
        out.append({"id": cid, "name": name})
    return out
