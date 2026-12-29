"""영어 — TTS 합성·속도 변형·재합성 (리팩토링 3단계로 english.py에서 분리).

english.py가 동일 이름으로 재export하므로 기존 호출부(english._regen_tts 등)는 그대로 동작한다.
"""
from __future__ import annotations

import asyncio
import os
import uuid
from concurrent.futures import ThreadPoolExecutor

from .. import db, utils
from . import settings

_TTS_TIMEOUT = 60   # edge-tts 네트워크 합성 제한(초) — 초과 시 TimeoutError → False(프론트 브라우저 TTS 폴백)


def _tts_edge_sync(text: str, out_path: str, voice: str = "en-US-AriaNeural", rate: str = "+0%") -> bool:
    """서버 TTS(edge-tts, mp3). 미설치/실패/타임아웃 시 False → 프론트가 브라우저 TTS 로 대체.

    주의: async 엔드포인트(업로드)에서 호출되면 이미 이벤트 루프가 돌고 있어
    asyncio.run() 이 실패한다. 그 경우 별도 스레드의 새 루프에서 실행한다.
    네트워크가 멈춰도 _TTS_TIMEOUT(초) 후 포기한다(무한 대기 방지).
    """
    t = (text or "").strip()
    if not t:
        return False
    try:
        import edge_tts
    except Exception as e:  # noqa: BLE001
        print(f"[tts] edge-tts 없음: {type(e).__name__}: {e} — pip install edge-tts")
        return False

    async def _run():
        await edge_tts.Communicate(t, voice, rate=rate).save(out_path)

    try:
        try:
            asyncio.get_running_loop()                   # 실행 중 루프가 있으면(async 엔드포인트)
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
                ex.submit(lambda: asyncio.run(asyncio.wait_for(_run(), timeout=_TTS_TIMEOUT))).result()
        except RuntimeError:
            asyncio.run(asyncio.wait_for(_run(), timeout=_TTS_TIMEOUT))   # 루프 없음(일반 스레드)
        size = os.path.getsize(out_path)
        return size > 1000
    except asyncio.TimeoutError:
        print(f"[tts] 합성 타임아웃({_TTS_TIMEOUT}s) — 네트워크 상태 확인: {out_path}")
        try:
            os.remove(out_path)
        except OSError:
            pass
        return False
    except Exception as e:  # noqa: BLE001
        print(f"[tts] 합성 실패: {type(e).__name__}: {e}")
        try:
            os.remove(out_path)
        except OSError:
            pass
        return False


def _tts_voice_name() -> str:
    return "en-US-GuyNeural" if settings.en_tts_voice() == "male" else "en-US-AriaNeural"


# ── 속도별 TTS (2026-12-22): 0.5/0.8/1.0/1.25× 4종 mp3를 네이티브 합성 ─────────────
# 구방식: 빠른 속도(+25%)로 합성 → 재생 시 playbackRate(0.6×) 타임스트레칭 → "테이프 늘림" 아티팩트.
# 변경: 화면 속도 옵션마다 edge-tts rate로 직접 합성(신경망이 느린 음성을 자연스럽게 재합성) → 1.0×로 재생.
# 체감 규칙 유지: 1.0× = TTS 자연속도의 75%(25% 느림). rate 클램프 [-50%, +25%] — 자연 발음 유지 범위.
TTS_SPEEDS = (0.5, 0.8, 1.0, 1.25)   # 학습 화면 속도 옵션 — english.js #enRate와 동일해야 함
TTS_BASE_SLOW = 0.75                  # 1.0× = 자연속도 75% (기존 규칙 유지)
TTS_RATE_MIN, TTS_RATE_MAX = -50, 25  # edge-tts rate 클램프(%)


def _tts_rate_for(sel: float) -> str:
    """속도 옵션 → edge-tts rate 문자열. 0.5→-50% / 0.8→-40% / 1.0→-25% / 1.25→-6%."""
    pct = int(round((sel * TTS_BASE_SLOW - 1) * 100))
    return f"{max(TTS_RATE_MIN, min(TTS_RATE_MAX, pct)):+d}%"


def _variant_rel(rel: str, sel: float) -> str | None:
    """기본 mp3 상대경로 → 속도 변형 상대경로(같은 폴더, stem+_050/_080/_125). 1.0× → None(기본 파일)."""
    if abs(sel - 1.0) < 1e-6:
        return None
    stem, ext = os.path.splitext(rel)
    return f"{stem}_{int(round(sel * 100)):03d}{ext}"


def _tts_variant_sync(text: str, dest_abs: str, voice: str, sel: float) -> bool:
    """속도 변형 합성 — 임시 파일 만든 뒤 원자적 교체(os.replace). 동시 요청해도 파일 안전."""
    os.makedirs(os.path.dirname(dest_abs), exist_ok=True)   # 폴더 없으면(온디맨드 경로) 생성
    tmp = f"{dest_abs}.tmp{uuid.uuid4().hex[:8]}"
    ok = _tts_edge_sync(text, tmp, voice=voice, rate=_tts_rate_for(sel))
    if ok:
        os.replace(tmp, dest_abs)
    else:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return ok


def _delete_audio_family(rel: str):
    """기본 mp3 + 속도 변형 전체 삭제 — 재합성 시 고아 파일 방지."""
    for sel in TTS_SPEEDS:
        try:
            utils.delete_file(_variant_rel(rel, sel) or rel)
        except Exception:  # noqa: BLE001
            pass


def _regen_tts(row, en: str) -> bool:
    """기존 영어 텍스트로 페이지 TTS mp3 를 4속도 재생성.

    1.0× → audio_path 기본 파일, 0.5/0.8/1.25× → _050/_080/_125 변형(같은 폴더).
    성공 시 구버전 기본+변형을 함께 삭제(고아 방지). 반환: 1.0× 성공 여부.
    """
    bk = db.query_one("SELECT series_id, kind FROM english_books WHERE id=?", (row["book_id"],))
    k2 = row["kind"] or (bk["kind"] if bk else "read") or "read"
    label = "그림보고말하기" if k2 == "picture" else "따라읽기"
    sid = (bk["series_id"] if bk else 0) or 0
    meta = utils.save_upload("english", f"p{row['id']}.mp3", b"", label, str(sid), str(row["book_id"] or 0), "tts")
    ap = str(utils.abs_path(meta["rel_path"]))
    voice = _tts_voice_name()
    ok = _tts_edge_sync(en, ap, voice=voice, rate=_tts_rate_for(1.0))
    # 4속도 변형은 서로 독립(다른 파일) → 병렬 합성. 실패는 _tts_edge_sync가 로그.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=3) as ex:
        list(ex.map(lambda sel: _tts_variant_sync(en, str(utils.abs_path(_variant_rel(meta["rel_path"], sel))), voice, sel),
                    [s for s in TTS_SPEEDS if s != 1.0]))
    if ok:
        old = row["audio_path"] if "audio_path" in row.keys() else None
        with db.tx() as c:
            c.execute("UPDATE english_pages SET audio_path=? WHERE id=?", (meta["rel_path"], row["id"]))
        if old and str(old) != meta["rel_path"]:
            _delete_audio_family(str(old))
    return ok

