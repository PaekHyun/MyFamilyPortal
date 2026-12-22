"""TTS 4속도(0.5/0.8/1.0/1.25×) mp3 일괄 재생성 — 마이그레이션/유지보수 CLI (2026-12-22).

배경: 기존에는 빠른 속도(+25%)로 mp3를 합성하고 재생 시 playbackRate(0.6×) 타임스트레칭으로
느리게 만들었음 → "테이프를 늘릴 때" 같은 아티팩트. 속도 옵션마다 edge-tts rate로
네이티브 합성(4종)하는 방식으로 바뀌면서 기존 mp3(빠른 합성본)를 1회 재생성할 필요가 있음.

사용법(서버에서, 프로젝트 루트):
    python -m app.tts_regen                    # 전체(따라읽기 페이지 + 그림 단계), worker 3
    python -m app.tts_regen --workers 4
    python -m app.tts_regen --kind read        # 따라읽기만
    python -m app.tts_regen --kind picture     # 그림 보고 말하기 단계만
    python -m app.tts_regen --limit 20         # 앞의 20개만(테스트)

- 현재 설정 목소리(설정→영어→목소리) 사용.
- 따라읽기: ocr_text(또는 text_en) → english._regen_tts(기본+3변형, 구버전 파일 삭제).
- 그림: english_phrase_cache의 text_en → _gen_level(step="tts", force=True)(단계별 4종).
- 텍스트 없는 페이지는 건너뜀. 실패해도 전체를 멈추지 않고 로그만 남김(기존 값 유지).
- 재생성 후 학습 화면 speeds는 즉시 새 mp3를 사용한다(?t= 캐시버스트).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import sys
import time

from . import db


def _regen_read(ids_and_texts: list, workers: int) -> tuple[int, int]:
    from .modules import english
    ok = fail = 0

    def work(item):
        pid, text = item
        row = db.query_one("SELECT * FROM english_pages WHERE id=?", (pid,))
        if not row:
            return False
        return english._regen_tts(row, text)

    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        for i, r in enumerate(ex.map(work, ids_and_texts), 1):
            if r:
                ok += 1
            else:
                fail += 1
            if i % 20 == 0 or i == len(ids_and_texts):
                print(f"[tts_regen] 따라읽기 {i}/{len(ids_and_texts)} (성공 {ok} · 실패 {fail})", flush=True)
    return ok, fail


def _regen_picture(pairs: list, workers: int) -> tuple[int, int]:
    from .modules import english
    ok = fail = 0

    def work(pair):
        pid, level = pair
        res = english._gen_level(pid, level, step="tts", force=True) or {}
        return bool(res.get("audio"))

    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        for i, r in enumerate(ex.map(work, pairs), 1):
            if r:
                ok += 1
            else:
                fail += 1
            if i % 20 == 0 or i == len(pairs):
                print(f"[tts_regen] 그림 단계 {i}/{len(pairs)} (성공 {ok} · 실패 {fail})", flush=True)
    return ok, fail


def main() -> int:
    ap = argparse.ArgumentParser(description="TTS 4속도 mp3 일괄 재생성 (0.5/0.8/1.0/1.25× 네이티브 합성)")
    ap.add_argument("--workers", type=int, default=3, help="동시 합성 워커 수(기본 3)")
    ap.add_argument("--kind", choices=["read", "picture", "all"], default="all")
    ap.add_argument("--limit", type=int, default=0, help="종류별 최대 개수(0=전체)")
    a = ap.parse_args()

    t0 = time.time()
    ok = fail = 0

    if a.kind in ("read", "all"):
        rows = db.query("SELECT id, ocr_text, text_en FROM english_pages "
                        "WHERE COALESCE(kind,'read')='read' ORDER BY id")
        jobs = [(r["id"], (r["ocr_text"] or r["text_en"] or "").strip()) for r in rows]
        jobs = [j for j in jobs if j[1]]
        if a.limit:
            jobs = jobs[: a.limit]
        print(f"[tts_regen] 따라읽기 페이지 {len(jobs)}개 (텍스트 없음 {len(rows) - len(jobs)}개 제외)", flush=True)
        o, f = _regen_read(jobs, a.workers)
        ok += o
        fail += f

    if a.kind in ("picture", "all"):
        rows = db.query("SELECT c.page_id, c.level FROM english_phrase_cache c "
                        "JOIN english_pages p ON p.id = c.page_id "
                        "WHERE COALESCE(p.kind,'read')='picture' "
                        "AND COALESCE(c.text_en,'') <> '' ORDER BY c.page_id, c.level")
        jobs = [(r["page_id"], r["level"]) for r in rows]
        if a.limit:
            jobs = jobs[: a.limit]
        print(f"[tts_regen] 그림 단계 {len(jobs)}개", flush=True)
        o, f = _regen_picture(jobs, a.workers)
        ok += o
        fail += f

    print(f"[tts_regen] 완료 — 성공 {ok} · 실패 {fail} · {time.time() - t0:.0f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())