"""Azure Speech 발음 평가(Pronunciation Assessment) 헬퍼 — 모듈 6 녹음 채점.

- SDK(azure-cognitiveservices-speech)는 **lazy import** — 미설치라도 앱 기동·폴백 체인은 동작한다.
  (프로덕션 설치: `pip install azure-cognitiveservices-speech`)
- 입력: 16bit PCM WAV(브라우저가 PCM 직접 캡처) + 참고 텍스트(빈 값 = 자유 말하기/unscripted).
- 채점: HundredMark(0~100) · Granularity=Phoneme · EnableMiscue=True · Prosody 활성화(en-US 전용 — 영어 학습이라 해당).
- 출력(정규화): {ok, recognized, scores{accuracy,fluency,completeness,prosody,pron},
                words[{word,error,accuracy,phonemes[{phoneme,accuracy}]}], reason, detail}
  ok=False면 호출부(english.py)가 폴백(Groq Whisper STT → LLM 참조 점수)으로 진행.
- 요금: Speech-to-Text Standard과 동일 할당량(무료 티어 5시간/월에서 차감).
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutTimeout

PA_TIMEOUT = 60   # 초 — 인식 1회 최대 대기(그 사이 HTTP 응답은 블로킹되지 않게 호출부는 to_thread 사용)


def sdk_available() -> bool:
    """Speech SDK 설치 여부(import 가능?)."""
    try:
        import azure.cognitiveservices.speech  # noqa: F401
        return True
    except Exception:
        return False


def parse_pa_json(js: str) -> dict:
    """Azure PA JSON 결과 → 정규화 dict. 순수 함수(피처스트 단위 테스트 가능)."""
    data = json.loads(js)
    status = data.get("RecognitionStatus") or ""
    if status != "Success":
        return {"ok": False, "reason": f"인식 실패(RecognitionStatus={status or '?'})", "detail": js[:200]}
    nbest = (data.get("NBest") or [{}])[0]
    detached = nbest.get("DetachedPronunciationAssessment") or {}
    scores = {
        "accuracy": detached.get("AccuracyScore"),
        "fluency": detached.get("FluencyScore"),
        "completeness": detached.get("CompletenessScore"),
        "prosody": detached.get("ProsodyScore"),
        "pron": detached.get("PronScore"),
    }
    words = []
    for w in nbest.get("Words") or []:
        pa = w.get("PronunciationAssessment") or {}
        words.append({
            "word": w.get("Word") or "",
            "error": pa.get("ErrorType") or "None",
            "accuracy": pa.get("AccuracyScore"),
            "phonemes": [{"phoneme": ph.get("Phoneme") or "", "accuracy": ph.get("AccuracyScore")}
                         for ph in (pa.get("Phonemes") or [])],
        })
    recognized = nbest.get("Display") or nbest.get("Normalized") or nbest.get("Lexical") or ""
    return {"ok": True, "recognized": recognized, "scores": scores, "words": words}


def assess_file(wav_path: str, reference_text: str, key: str, region: str,
                timeout: int = PA_TIMEOUT) -> dict:
    """WAV 파일 1건 채점. 실패해도 예외를 던지지 않고 {ok:False, reason} 반환(폴백용)."""
    if not key:
        return {"ok": False, "reason": "Azure 키 없음"}
    try:
        import azure.cognitiveservices.speech as speechsdk
    except Exception as e:
        return {"ok": False, "reason": "Speech SDK 미설치", "detail": f"{type(e).__name__}: {e} — pip install azure-cognitiveservices-speech"}
    try:
        cfg = speechsdk.SpeechConfig(subscription=key, region=region or "koreacentral")
        audio = speechsdk.audio.AudioConfig(filename=wav_path)
        rec = speechsdk.SpeechRecognizer(speech_config=cfg, language="en-US", audio_config=audio)
        pc = speechsdk.PronunciationAssessmentConfig(
            reference_text=reference_text or "",
            grading_system=speechsdk.PronunciationAssessmentGradingSystem.HundredMark,
            granularity=speechsdk.PronunciationAssessmentGranularity.Phoneme,
            enable_miscue=True)
        pc.enable_prosody_assessment()
        pc.apply_to(rec)
        with ThreadPoolExecutor(max_workers=1) as ex:
            fut = ex.submit(rec.recognize_once)
            try:
                result = fut.result(timeout=timeout)
            except FutTimeout:
                return {"ok": False, "reason": f"인식 타임아웃({timeout}초)"}
        # 취소(인증 실패 등)면 사유를 구체적으로 — "Canceled"만 보이면 원인을 알 수 없음
        try:
            if result.reason == speechsdk.ResultReason.Canceled:
                cd = getattr(result, "cancellation_details", None)
                err = ""
                if cd is not None:
                    err = f"{getattr(cd, 'reason', '')} {getattr(cd, 'error_details', '')}".strip()
                return {"ok": False, "reason": f"인식 취소({err[:180] or '사유 없음'})"}
        except Exception:
            pass
        js = result.properties.get(speechsdk.PropertyId.SpeechServiceResponse_JsonResult)
        if not js:
            return {"ok": False, "reason": f"결과 JSON 없음({result.reason})"}
        return parse_pa_json(js)
    except Exception as e:
        return {"ok": False, "reason": f"{type(e).__name__}", "detail": str(e)[:300]}
