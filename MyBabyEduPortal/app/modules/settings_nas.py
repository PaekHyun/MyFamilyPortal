"""설정 — NAS 저장소 엔드포인트(리팩토링 2단계로 settings.py에서 분리).

settings.py의 router를 공유한다(경로는 /api/v1/settings/nas/* 그대로).
"""
from __future__ import annotations

from fastapi import HTTPException

from .. import storage
from . import settings as _st

router = _st.router


# ── NAS 저장소(첨부 파일만 — DB·시크릿·인증서는 항상 로컬) ──────────────────────
@router.get("/nas/status")
def nas_status():
    """저장소 상태 — 활성 여부·경로·기존 파일 이전 진행률."""
    return storage.status()


@router.post("/nas/test")
def nas_test(payload: dict):
    """NAS 주소·자격증명 연결 테스트(쓰기/읽기). **저장하지 않는다.** password 빈칸 = 저장된 비밀번호 사용."""
    path = str(payload.get("path") or "").strip()
    creds = storage._load_creds()
    user = str(payload.get("user") if payload.get("user") is not None else creds.get("user", ""))
    pw = payload.get("password")
    password = str(pw) if (pw is not None and str(pw) != "") else str(creds.get("password", ""))
    return storage.test_connection(path, user, password)


@router.post("/nas/enable")
def nas_enable(payload: dict):
    """NAS 저장소 켜기 — 주소·자격증명 저장 → 접속 확인 → 기존 파일 이전(백그라운드 복사) 시작.

    password 빈칸/미입력 = 저장된 비밀번호 유지. 이전이 끝나면 파일 저장 위치가 <NAS>/files 로 자동 전환된다.
    """
    path = str(payload.get("path") or "").strip()
    if not path:
        raise HTTPException(400, "NAS 주소를 입력하세요 — UNC(공유 폴더) 또는 매핑 드라이브 경로")
    creds = storage._load_creds()
    user = str(payload.get("user") if payload.get("user") is not None else creds.get("user", ""))
    pw = payload.get("password")
    password = str(pw) if (pw is not None and str(pw) != "") else str(creds.get("password", ""))
    storage._save_creds(user, password)          # 자격증명은 secrets/nas.json(비밀값) — DB·내보내기 제외
    storage._set("nas_path", path)
    t = storage.test_connection(path, user, password)
    if not t.get("ok"):
        raise HTTPException(400, f"NAS 접속 실패 — {t.get('detail', '원인 미상')}")
    storage._set("nas_enabled", "1")
    storage.start_migration()                     # 백그라운드 복사 — 완료·검증되면 자동 전환
    return {"ok": True, "test": t, "status": storage.status()}


@router.post("/nas/disable")
def nas_disable():
    """NAS 저장소 끄기 — 새 파일은 로컬 data/files 로 다시 저장. NAS에 남아 있는 파일은 그대로 둔다."""
    storage._set("nas_enabled", "0")
    res = storage.apply()
    return {"ok": True, "apply": res, "status": storage.status(),
            "note": "이제 새 파일은 로컬에 저장됩니다. NAS 사용 중 올라간 파일은 NAS에 남아 있어요."}
