"""설정 — LLM·Azure 연결 테스트 엔드포인트(리팩토링 2단계로 settings.py에서 분리).

settings.py의 router를 공유한다(경로는 /api/v1/settings/test-* 그대로).
"""
from __future__ import annotations

from fastapi import HTTPException

from .. import llm
from . import settings as _st

router = _st.router
azure_region = _st.azure_region
_azure_key = _st._azure_key


def _llm_test_image() -> str | None:
    """비전 테스트용 초소형 이미지(64×64 빨강 PNG, 임시 파일). PIL 없으면 None."""
    try:
        import os
        import tempfile
        from PIL import Image
        path = os.path.join(tempfile.gettempdir(), "mbp_llm_test.png")
        Image.new("RGB", (64, 64), (220, 30, 30)).save(path, "PNG")
        return path
    except Exception:  # noqa: BLE001
        return None


@router.post("/test-llm")
def test_llm(payload: dict):
    """LLM 슬롯(용도 common/read/picture × 순위 1~3) 연결 테스트.

    overrides = 설정 화면의 **현재 입력값**: 엔진이 'none'/빈값이 아니면 적용(저장 안 했어도 테스트됨),
    api_key는 비어 있지 않을 때만 적용(빈칸 = 저장된 키 사용 — 저장과 동일 의미), model/base_url은 그대로 반영.
    용도 엔진이 'none'이면 _stage_cfg가 공통 폴백한 실효 설정으로 테스트한다(런타임과 동일 경로).
    picture 용도는 초소형 이미지를 실제로 보내 **비전**을 검증한다 — 모델이 이미지를 미지원하면(예: groq 텍스트 모델 400)
    자동으로 텍스트 ping으로 연결성을 재검증하고 안내(note)를 내려준다. 그 외 용도는 텍스트 ping.
    """
    import os
    import time
    scope = str(payload.get("scope") or "common").lower()
    try:
        rank = int(payload.get("rank") or 1)
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "순위는 1~3이어야 합니다")
    if scope not in ("common", "read", "picture", "eval") or rank not in (1, 2, 3):
        raise HTTPException(400, "scope(common/read/picture/eval)·순위(1~3)가 올바르지 않습니다")
    raw_ov = payload.get("overrides")
    ov: dict = raw_ov if isinstance(raw_ov, dict) else {}
    form_eng = str(ov.get("engine") or "").strip().lower()
    note = ""
    if form_eng == "none" and scope != "common":
        # 용도 엔진 'none' → 런타임은 공통 설정을 사용 — 같은 경로로 테스트
        c = llm._stage_cfg(rank, "common")
        note = "용도 엔진 'none' → 공통 설정으로 폴백해 테스트"
    elif form_eng == "none" and scope == "common":
        c = llm._stage_cfg(rank, scope)
        c["engine"] = "none"   # 공통 'none' = 미설정(폴백 없음) — 화면 그대로 테스트
    else:
        c = llm._stage_cfg(rank, scope)
        if form_eng:
            c["engine"] = form_eng
    if str(ov.get("api_key") or "").strip():
        c["api_key"] = str(ov["api_key"]).strip()
    if "model" in ov:
        c["model"] = str(ov.get("model") or "").strip()
    if "base_url" in ov:
        c["base_url"] = str(ov.get("base_url") or "").strip()
    base = {"scope": scope, "rank": rank, "engine": c["engine"] or "none",
            "model": c["model"] or "", "note": note}
    if c["engine"] in ("none", ""):
        return {**base, "ok": False, "reason": "not_configured",
                "detail": "엔진 미선택 — 용도 엔진이 'none'이면 공통 설정을 사용(공통 탭에서 테스트)"}
    if not llm._stage_usable(c):
        return {**base, "ok": False, "reason": "no_credentials",
                "detail": "API 키 필요(ollama 또는 base_url 지정 서버는 키 면제)"}
    img = _llm_test_image() if scope == "picture" else None
    t0 = time.time()
    try:
        if img:
            # ① 비전 호출(이미지 포함) — 이미지를 지원하지 않는 모델(예: groq 텍스트 모델)은 예외
            try:
                out = llm._call_engine(c, "You are a connectivity test. Answer in one word.",
                                       "What is the dominant color of this image?", image_path=img)
                return {**base, "ok": True, "ms": int((time.time() - t0) * 1000), "vision": True,
                        "reply": (out or "").strip()[:60], "note": note}
            except Exception as ve:  # noqa: BLE001
                verr = f"{type(ve).__name__}: {str(ve)[:110]}"
            # ② 비전 실패 → 텍스트 ping으로 키·모델 연결성 재검증(비전 지원 여부와 별개 — 같은 groq 키/모델이
            #    따라읽기 테스트는 통과하는데 그림 테스트만 실패하는 상황을 연결 실패로 오해하지 않게)
            try:
                out = llm._call_engine(c, "You are a connectivity test. Reply with exactly: OK", "ping")
            except Exception as te:  # noqa: BLE001
                return {**base, "ok": False, "reason": "call_failed", "ms": int((time.time() - t0) * 1000),
                        "vision": True, "detail": f"비전: {verr} / 텍스트: {type(te).__name__}: {str(te)[:110]}"}
            vnote = (f"비전 호출 실패({verr}) — 키·모델 연결은 텍스트로 확인. "
                     f"그림 설명 생성에는 비전 지원 모델/엔진이 필요")
            return {**base, "ok": True, "ms": int((time.time() - t0) * 1000), "vision": False,
                    "reply": (out or "").strip()[:60], "note": (note + " · " + vnote) if note else vnote}
        out = llm._call_engine(c, "You are a connectivity test. Reply with exactly: OK", "ping")
        return {**base, "ok": True, "ms": int((time.time() - t0) * 1000), "vision": False,
                "reply": (out or "").strip()[:60], "note": note}
    except Exception as e:  # noqa: BLE001
        return {**base, "ok": False, "reason": "call_failed", "ms": int((time.time() - t0) * 1000),
                "vision": bool(img), "detail": f"{type(e).__name__}: {str(e)[:150]}"}
    finally:
        if img:
            try:
                os.remove(img)
            except Exception:  # noqa: BLE001
                pass


@router.post("/test-azure")
def test_azure(payload: dict):
    """Azure Speech 키·리전 연결 테스트(TTS 합성 1회 요청). **저장하지 않는다.**

    overrides: region/key = 화면 현재 입력값 — 비어 있으면 저장된 값(settings → secrets 파일) 사용.
    판정: 200 = 키+리전 정상 · 401 = 키 거부 · 기타 = 리전/네트워크 확인.
    """
    region = str(payload.get("region") or "").strip().lower() or azure_region()
    key = str(payload.get("key") or "").strip() or _azure_key()
    if not region:
        return {"ok": False, "reason": "no_region", "detail": "리전 미입력 — 예: koreacentral"}
    if not key:
        return {"ok": False, "reason": "no_key",
                "detail": "Azure Speech 키 없음 — 화면 입력 또는 data/secrets/_cred_key.json(azure_speech.key)"}
    import httpx
    import time
    url = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
    ssml = ('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="ko-KR">'
            '<voice name="ko-KR-SunHiNeural">연결 테스트</voice></speak>')
    t0 = time.time()
    try:
        r = httpx.post(url, content=ssml.encode("utf-8"), timeout=15,
                       headers={"Ocp-Apim-Subscription-Key": key,
                                "Content-Type": "application/ssml+xml",
                                "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm"})
        ms = int((time.time() - t0) * 1000)
        if r.status_code == 200:
            return {"ok": True, "ms": ms, "region": region,
                    "detail": f"키·리전 정상 — 오디오 {len(r.content)}B 수신"}
        if r.status_code == 401:
            return {"ok": False, "ms": ms, "reason": "bad_key", "region": region,
                    "detail": "키가 거부되었습니다(401) — Azure 포털(Cognitive Services → Speech)에서 키 확인"}
        return {"ok": False, "ms": ms, "reason": f"http_{r.status_code}", "region": region,
                "detail": f"응답 {r.status_code} — 리전 확인(예: koreacentral): {r.text[:100]}"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "reason": "network",
                "detail": f"{type(e).__name__}: {str(e)[:120]} — 서버의 네트워크/DNS 확인"}

