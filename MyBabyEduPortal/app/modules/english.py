"""모듈 6 — 영어 수업 도구 (snap2read_v2 재사용 + 채점·게이미피케이션).

MVP: 시리즈>책>페이지 트리 저장 + 텍스트/번역 + 단어장 + 게이미피케이션.
OCR/TTS/STT/LLM 실제 연동은 후속 단계(여기서는 저장/조회 골격 + LLM 설정).
"""
from __future__ import annotations

import asyncio
import difflib
import json
import threading
import uuid
from pathlib import Path
import os
import re

import httpx
from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from .. import config, db, llm, ocr, pa, utils
from . import settings

router = APIRouter(prefix="/api/v1/english", tags=["english"])


# ── 트리: 시리즈/책/페이지 ────────────────────────
@router.get("/series")
def list_series(kind: str | None = None):
    sql = "SELECT * FROM english_series"; params: list = []
    if kind:
        sql += " WHERE COALESCE(kind,'read')=?"; params.append(kind)
    return {"series": [dict(r) for r in db.query(sql + " ORDER BY name", tuple(params))]}


@router.post("/series")
def create_series(payload: dict):
    """시리즈 추가 — 빈 이름·같은 kind 내 중복 이름은 400으로 차단."""
    kind = str(payload.get("kind") or "read").lower()
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "이름을 입력하세요")
    if db.query_one("SELECT id FROM english_series WHERE name=? AND COALESCE(kind,'read')=?", (name, kind)):
        raise HTTPException(400, f"'{name}' 시리즈는 이미 있어요")
    with db.tx() as c:
        cur = c.execute("INSERT INTO english_series(name, kind) VALUES (?,?)", (name, kind))
        return {"id": cur.lastrowid}


def _delete_book(book_id: int) -> None:
    """책과 그 페이지(이미지·TTS·캐시) + 책 폴더까지 삭제."""
    b = db.query_one("SELECT series_id, kind FROM english_books WHERE id=?", (book_id,))
    for pg in db.query("SELECT id, image_path, audio_path FROM english_pages WHERE book_id=?", (book_id,)):
        for rel in (pg["image_path"], pg["audio_path"]):
            if rel:
                try:
                    utils.delete_file(rel)
                except Exception:  # noqa: BLE001
                    pass
        for ph in db.query("SELECT audio_path FROM english_phrase_cache WHERE page_id=?", (pg["id"],)):
            if ph["audio_path"]:
                try:
                    utils.delete_file(ph["audio_path"])
                except Exception:  # noqa: BLE001
                    pass
        with db.tx() as c:
            c.execute("DELETE FROM english_phrase_cache WHERE page_id=?", (pg["id"],))
            c.execute("UPDATE english_vocabulary SET page_id=NULL WHERE page_id=?", (pg["id"],))
    with db.tx() as c:
        c.execute("DELETE FROM english_pages WHERE book_id=?", (book_id,))
        c.execute("DELETE FROM english_books WHERE id=?", (book_id,))
    # 책 폴더 통째 삭제(data/files/english/{따라읽기|그림보고말하기}/{시리즈ID}/{책ID})
    if b:
        label = "그림보고말하기" if (b["kind"] == "picture") else "따라읽기"
        try:
            utils.delete_dir(utils.rel_dir("english", label, str(b["series_id"] or 0), str(book_id)))
        except Exception:  # noqa: BLE001
            pass


@router.delete("/books/{book_id}")
def delete_book(book_id: int):
    if not db.query_one("SELECT id FROM english_books WHERE id=?", (book_id,)):
        raise HTTPException(404, "book not found")
    _delete_book(book_id)
    return {"ok": True}


@router.delete("/series/{sid}")
def delete_series(sid: int):
    """시리즈와 그 책·페이지를 모두 삭제."""
    for b in db.query("SELECT id FROM english_books WHERE series_id=?", (sid,)):
        _delete_book(b["id"])
    with db.tx() as c:
        c.execute("DELETE FROM english_series WHERE id=?", (sid,))
    return {"ok": True}


@router.get("/books")
def list_books(series_id: int | None = None, kind: str | None = None):
    sql = "SELECT * FROM english_books"; params: list = []
    if series_id:
        sql += " WHERE series_id=?"; params.append(series_id)
    if kind:
        sql += (" AND" if series_id else " WHERE") + " kind=?"; params.append(kind)
    return {"books": [dict(r) for r in db.query(sql + " ORDER BY name", tuple(params))]}


@router.post("/books")
def create_book(payload: dict):
    """책 추가 — 빈 이름·같은 시리즈 내 중복 이름·없는 시리즈는 400으로 차단."""
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "이름을 입력하세요")
    raw_sid = payload.get("series_id")
    if raw_sid is None:
        raise HTTPException(400, "시리즈를 선택하세요")
    try:
        sid = int(raw_sid)
    except (TypeError, ValueError):
        raise HTTPException(400, "시리즈를 선택하세요")
    if not db.query_one("SELECT id FROM english_series WHERE id=?", (sid,)):
        raise HTTPException(400, "시리즈가 없습니다 — 시리즈를 먼저 추가하세요")
    if db.query_one("SELECT id FROM english_books WHERE series_id=? AND name=?", (sid, name)):
        raise HTTPException(400, f"'{name}' 책은 같은 시리즈에 이미 있어요")
    kind = str(payload.get("kind") or "read").lower()
    with db.tx() as c:
        cur = c.execute("INSERT INTO english_books(series_id, name, kind) VALUES (?,?,?)",
                        (sid, name, kind))
        return {"id": cur.lastrowid}


@router.patch("/books/{book_id}")
def rename_book(book_id: int, payload: dict):
    """책 이름 수정 — 같은 시리즈 내 중복 이름은 400(자기 자신으로의 변경은 허용)."""
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "이름을 입력하세요")
    row = db.query_one("SELECT series_id FROM english_books WHERE id=?", (book_id,))
    if not row:
        raise HTTPException(404, "book not found")
    if db.query_one("SELECT id FROM english_books WHERE series_id=? AND name=? AND id<>?",
                    (row["series_id"], name, book_id)):
        raise HTTPException(400, f"'{name}' 책은 같은 시리즈에 이미 있어요")
    with db.tx() as c:
        c.execute("UPDATE english_books SET name=? WHERE id=?", (name, book_id))
    return {"ok": True}


@router.patch("/series/{sid}")
def rename_series(sid: int, payload: dict):
    """시리즈 이름 수정 — 같은 kind 내 중복 이름은 400(자기 자신으로의 변경은 허용)."""
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "이름을 입력하세요")
    row = db.query_one("SELECT kind FROM english_series WHERE id=?", (sid,))
    if not row:
        raise HTTPException(404, "series not found")
    if db.query_one("SELECT id FROM english_series WHERE name=? AND COALESCE(kind,'read')=? AND id<>?",
                    (name, row["kind"] or "read", sid)):
        raise HTTPException(400, f"'{name}' 시리즈는 이미 있어요")
    with db.tx() as c:
        c.execute("UPDATE english_series SET name=? WHERE id=?", (name, sid))
    return {"ok": True}


from .english_tts import (  # noqa: F401  (재export — tts_regen·기존 호출부 호환)
    TTS_SPEEDS, _delete_audio_family, _regen_tts, _tts_edge_sync,
    _tts_rate_for, _tts_variant_sync, _tts_voice_name, _variant_rel,
)


@router.post("/books/{book_id}/images")
async def upload_book_images(book_id: int, files: list[UploadFile] = File(...), describe: bool = False):
    """책에 그림 여러 장을 업로드 → 페이지로 추가. **파일명 순서대로** page_no 부여.

    그림 보고 말하기(picture) 자료용. 학습 트리에는 원본 파일명으로 표시된다.
    describe=true 이면 업로드 후 각 페이지의 단계를(설정된 사용 단계 수만큼) LLM으로 미리 생성·저장.
    """
    b = db.query_one("SELECT * FROM english_books WHERE id=?", (book_id,))
    if not b:
        raise HTTPException(404, "book not found")
    kind = b["kind"] or "read"
    label = "그림보고말하기" if kind == "picture" else "따라읽기"
    sid = b["series_id"] or 0
    # 파일명 순 정렬(대소문자 무시)
    parts = []
    for uf in files:
        data = await uf.read()
        parts.append((uf.filename or "img.jpg", data))
    parts.sort(key=lambda x: x[0].lower())
    base = db.query_one("SELECT MAX(page_no) AS m FROM english_pages WHERE book_id=?", (book_id,))
    n = (base["m"] or 0) if base else 0
    saved = []
    for fname, data in parts:
        n += 1
        meta = utils.save_upload("english", fname, data, label, str(sid), str(book_id), "img")
        with db.tx() as c:
            cur = c.execute(
                "INSERT INTO english_pages(book_id, page_no, orig_name, image_path, kind, created_at) "
                "VALUES (?,?,?,?,?,?)",
                (book_id, n, utils.safe_name(fname), meta["rel_path"], kind, utils.now_iso()))
            saved.append({"id": cur.lastrowid, "page_no": n, "orig_name": utils.safe_name(fname)})
    # 무거운 처리(OCR·LLM·TTS)는 별도 스레드에서 실행 — 이벤트 루프가 비어 있어 서버 전체가 멈추지 않는다
    for s in saved:
        s.update(await asyncio.to_thread(_process_page, int(s["id"]), kind, describe))
    return {"ok": True, "added": len(saved), "pages": saved, "described": bool(describe), "kind": kind}


@router.get("/pages")
def list_pages(book_id: int | None = None, kind: str | None = None):
    sql = "SELECT * FROM english_pages"; params: list = []
    if book_id:
        sql += " WHERE book_id=?"; params.append(book_id)
    if kind:
        sql += (" AND" if book_id else " WHERE") + " kind=?"; params.append(kind)
    return {"pages": [dict(r) for r in db.query(sql + " ORDER BY page_no, id", tuple(params))]}


def _merged_cover_png(names: list[str]) -> bytes:
    """합친 페이지 표지: 원본 파일명을 줄 단위로 적은 그림(PIL)."""
    import io as _io
    from PIL import Image, ImageDraw, ImageFont
    W, H = 640, max(200, 90 + 56 * max(1, len(names)))
    img = Image.new("RGB", (W, H), (245, 249, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 58], fill=(77, 166, 232))
    font = ImageFont.load_default()
    for cand in (Path(__file__).resolve().parents[2] / "fonts" / "Paperlogy-5-Medium.ttf",
                 Path("C:/Windows/Fonts/malgun.ttf")):
        try:
            font = ImageFont.truetype(str(cand), 30)
            break
        except Exception:  # noqa: BLE001
            pass
    d.text((24, 14), "🔗 합친 페이지", fill=(255, 255, 255), font=font)
    y = 84
    for n in names:
        d.text((32, y), n, fill=(51, 51, 51), font=font)
        y += 56
    buf = _io.BytesIO(); img.save(buf, format="PNG"); return buf.getvalue()


def _do_merge(page_ids, title, step):
    """합치기 본 작업. step(msg) 콜백으로 진행 단계 보고."""
    rows = []
    for pid in page_ids:
        r = db.query_one("SELECT * FROM english_pages WHERE id=?", (pid,))
        if not r:
            raise HTTPException(404, f"페이지 {pid}를 찾을 수 없습니다")
        if r["kind"] != "read":
            raise HTTPException(400, "따라 읽기 페이지끼리만 합칠 수 있습니다")
        if rows and r["book_id"] != rows[0]["book_id"]:
            raise HTTPException(400, "같은 책의 페이지끼리만 합칠 수 있습니다")
        rows.append(r)
    texts = [(r["ocr_text"] or r["text_en"] or "").strip() for r in rows]
    if any(not x for x in texts):
        raise HTTPException(400, "영어 텍스트가 없는 페이지가 있습니다(OCR 먼저 확인)")
    en = " ".join(texts)
    book_id = rows[0]["book_id"]
    step("번역 중…")
    ko = ""
    try:
        from .. import llm
        ko = (llm.translate_en_to_ko(en) or "").strip()
    except Exception:  # noqa: BLE001
        ko = ""
    if not ko:
        parts = [(r["translation"] or "").strip() for r in rows]
        ko = " ".join(p for p in parts if p)
    base_title = (title or "").strip() or f"합친 페이지 ({len(rows)}페이지)"
    # 같은 책 안에 같은 제목이 있으면 (2), (3)… 접미사로 자동 구분
    final_title, suffix = base_title, 2
    while db.query_one("SELECT id FROM english_pages WHERE book_id=? AND orig_name=?", (book_id, final_title)):
        final_title, suffix = f"{base_title} ({suffix})", suffix + 1
    max_no = db.query_one("SELECT MAX(page_no) AS m FROM english_pages WHERE book_id=?", (book_id,))["m"] or 0
    step("페이지 만드는 중…")
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO english_pages(book_id, page_no, orig_name, ocr_text, translation, kind, text_en, merged_from, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (book_id, max_no + 1, final_title, en, ko, "read", en,
             json.dumps(page_ids), utils.now_iso()))
        pid = cur.lastrowid
    step("표지 그림 만드는 중…")
    names = [(r["orig_name"] or f"페이지 {r['page_no']}") for r in rows]
    try:
        meta = utils.save_upload("english", f"merged-{pid}.png", _merged_cover_png(names), "merged", str(pid))
        with db.tx() as c:
            c.execute("UPDATE english_pages SET image_path=? WHERE id=?", (meta["rel_path"], pid))
    except Exception:  # noqa: BLE001
        pass  # 표지 실패해도 합치기는 성공으로 본다
    step("TTS 생성 중…")
    row = db.query_one("SELECT * FROM english_pages WHERE id=?", (pid,))
    audio_ok = _regen_tts(dict(row), en)
    return {"id": pid, "ok": True, "ocr_text": en, "translation": ko, "audio": audio_ok,
            "merged_from": page_ids, "title": final_title}


_MERGE_JOBS: dict = {}
_MERGE_LOCK = threading.Lock()


def _merge_worker(job_id: str, page_ids, title):
    import traceback as _tb
    def set_step(msg):
        with _MERGE_LOCK:
            if job_id in _MERGE_JOBS:
                _MERGE_JOBS[job_id]["step"] = msg
    try:
        result = _do_merge(page_ids, title, set_step)
        with _MERGE_LOCK:
            _MERGE_JOBS[job_id].update(state="done", step="완료", result=result)
    except Exception as e:  # noqa: BLE001
        with _MERGE_LOCK:
            _MERGE_JOBS[job_id].update(state="error", step=str(e)[:200] or type(e).__name__)


@router.post("/pages/merge")
def merge_pages(payload: dict):
    """따라 읽기 페이지 합치기(백그라운드). job_id를 반환하고 상태를 폴링한다."""
    page_ids = [int(x) for x in (payload.get("page_ids") or [])]
    if len(page_ids) < 2:
        raise HTTPException(400, "2개 이상 페이지를 선택하세요")
    if len(page_ids) > 10:
        raise HTTPException(400, "한 번에 합칠 수 있는 페이지는 최대 10개입니다")
    job_id = uuid.uuid4().hex[:12]
    with _MERGE_LOCK:
        _MERGE_JOBS[job_id] = {"state": "running", "step": "시작 중…", "result": None}
    threading.Thread(target=_merge_worker, args=(job_id, page_ids, payload.get("title")),
                     daemon=True).start()
    return {"job_id": job_id}


@router.get("/pages/merge/{job_id}")
def merge_status(job_id: str):
    with _MERGE_LOCK:
        job = _MERGE_JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "작업이 없습니다(서버 재시작됐을 수 있음)")
    return {"state": job["state"], "step": job["step"], "result": job.get("result")}


@router.post("/pages")
def create_page(payload: dict):
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO english_pages(book_id, page_no, ocr_text, translation, audio_path, kind, text_en, text_ko, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (payload.get("book_id"), payload.get("page_no"), payload.get("ocr_text", ""),
             payload.get("translation", ""), payload.get("audio_path"), payload.get("kind", "read"),
             payload.get("text_en", ""), payload.get("text_ko", ""), utils.now_iso()))
        pid = cur.lastrowid
    _bump_gamification(payload.get("profile_id"))
    return {"id": pid}


def _gen_level(page_id: int, level: int, step: str = "all", force: bool = False) -> dict | None:
    """한 단계 생성·저장. step: all(텍스트+mp3) | text(텍스트만) | tts(기존 텍스트로 mp3 재합성)
    | trans(기존 텍스트를 한국어로 번역 — 비전/TTS 호출 없음).
    force=True: 이미 있는 단계도 다시 생성해 덮어씀(tts·trans는 해당 단계만 재정비). 실패 시 기존 값 유지."""
    row = db.query_one("SELECT * FROM english_pages WHERE id=?", (page_id,))
    if not row:
        return None
    cached = db.query_one("SELECT * FROM english_phrase_cache WHERE page_id=? AND level=?", (page_id, level))
    has_cached_text = bool(cached and cached["text_en"])
    if step == "trans":
        # 번역 단계: 기존 text_en을 한국어로 번역해 저장 (비전·TTS 호출 없음, mp3 불변)
        if not has_cached_text:
            return {"level": level, "ok": False, "reason": "단계 텍스트 없음 — '글자로 읽어주기' 먼저 실행"}
        txt_en, audio = cached["text_en"], cached["audio_path"]
        if cached["text_ko"] and not force:
            return {"level": level, "text_en": txt_en, "text_ko": cached["text_ko"],
                    "audio": bool(audio), "cached": True, "trans": True}
        ko = llm.translate_en_to_ko(txt_en, prompt=settings.pic_trans_prompt())
        if ko:
            with db.tx() as c:
                c.execute("UPDATE english_phrase_cache SET text_ko=? WHERE page_id=? AND level=?",
                          (ko, page_id, level))
                c.execute("UPDATE english_pages SET text_ko=? WHERE id=?", (ko, page_id))
            return {"level": level, "text_en": txt_en, "text_ko": ko,
                    "audio": bool(audio), "cached": False, "trans": True}
        return {"level": level, "text_en": txt_en, "text_ko": cached["text_ko"] or "",
                "audio": bool(audio), "cached": True, "ok": False,
                "reason": "번역 실패(LLM 미설정/오류) — 기존 값 유지"}
    if step in ("all", "text") and (force or not has_cached_text):
        img_abs = None
        if row["image_path"]:
            try:
                img_abs = str(utils.abs_path(row["image_path"]))
            except Exception:  # noqa: BLE001
                img_abs = None
        r = llm.describe_picture("", level, image_path=img_abs)
        if not r.get("ok"):
            return {"level": level, "ok": False, "reason": r.get("reason", "error")}
        txt_en, txt_ko, audio, cached_flag = r["text_en"], r["text_ko"], None, False
        with db.tx() as c:
            c.execute("INSERT INTO english_phrase_cache(page_id, level, text_en, text_ko, created_at) "
                      "VALUES (?,?,?,?,?) ON CONFLICT(page_id, level) DO UPDATE SET text_en=excluded.text_en, "
                      "text_ko=excluded.text_ko",
                      (page_id, level, txt_en, txt_ko, utils.now_iso()))
            c.execute("UPDATE english_pages SET text_en=?, text_ko=? WHERE id=?", (txt_en, txt_ko, page_id))
    elif has_cached_text:
        txt_en, txt_ko, audio = cached["text_en"], cached["text_ko"], cached["audio_path"]
        cached_flag = True
    else:
        return {"level": level, "ok": False, "reason": "단계 텍스트 없음 — '글자로 읽어주기' 먼저 실행"}
    # ── 단계별 TTS mp3 — 4속도(0.5/0.8/1.0/1.25×) 네이티브 합성(2026-12-22). tts step: 기존 mp3 있어도 재합성 ──
    if step != "text" and txt_en and (step == "tts" or not audio):
        bk = db.query_one("SELECT series_id, kind FROM english_books WHERE id=?", (row["book_id"],))
        sid = (bk["series_id"] if bk else 0) or 0
        meta = utils.save_upload("english", f"p{page_id}_L{level}.mp3", b"",
                                 "그림보고말하기", str(sid), str(row["book_id"] or 0), "tts")
        voice = _tts_voice_name()
        if _tts_edge_sync(txt_en, str(utils.abs_path(meta["rel_path"])),
                          voice=voice, rate=_tts_rate_for(1.0)):
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=3) as ex:
                list(ex.map(lambda sel: _tts_variant_sync(txt_en, str(utils.abs_path(_variant_rel(meta["rel_path"], sel))), voice, sel),
                            [s for s in TTS_SPEEDS if s != 1.0]))
            old = cached["audio_path"] if cached is not None else None
            with db.tx() as c:
                c.execute("UPDATE english_phrase_cache SET audio_path=? WHERE page_id=? AND level=?",
                          (meta["rel_path"], page_id, level))
            audio = meta["rel_path"]
            if old and str(old) != meta["rel_path"]:
                _delete_audio_family(str(old))
        elif force and not audio:
            # force로 텍스트가 새로 만들어졌는데 합성 실패 → 오래된 mp3는 새 텍스트와 불일치 → 비운다
            with db.tx() as c:
                c.execute("UPDATE english_phrase_cache SET audio_path=NULL WHERE page_id=? AND level=?",
                          (page_id, level))
    return {"level": level, "text_en": txt_en, "text_ko": txt_ko, "audio": bool(audio), "cached": cached_flag}


def _gen_levels(page_id: int, levels=None, step: str = "all", force: bool = False) -> list:
    """단계별 생성. levels=None → 설정된 사용 단계 수만큼(설정→영어→그림 단계 프롬프트)."""
    if levels is None:
        levels = range(1, settings.pic_level_count() + 1)
    return [x for x in (_gen_level(page_id, lv, step, force) for lv in levels) if x]


@router.post("/pages/{pid}/describe-all")
def describe_all(pid: int, step: str = "all", force: bool = False):
    """AI로 읽어주기: step=all(통합 텍스트+mp3) | text(글자만) | tts(기존 텍스트로 mp3 재합성)
    | trans(기존 텍스트를 한국어로 번역).
    force=true: 이미 있는 단계도 다시 생성해 덮어쓰기(LLM/TTS 실패 시 기존 값 유지)."""
    if not db.query_one("SELECT id FROM english_pages WHERE id=?", (pid,)):
        raise HTTPException(404, "page not found")
    step = step if step in ("all", "text", "tts", "trans") else "all"
    out = _gen_levels(pid, step=step, force=force)
    ok = sum(1 for x in out if x.get("text_en"))
    aud = sum(1 for x in out if x.get("audio"))
    tr = sum(1 for x in out if x.get("trans"))
    return {"ok": True, "step": step, "force": force, "levels": out, "done": ok, "audio": aud, "trans": tr}



def _process_page(pid: int, kind: str = "read", describe: bool = False, force: bool = False, step: str = "all") -> dict:
    """페이지 후처리.

    - read(따라 읽기): OCR(영어 추출) → LLM 번역(영→한) → TTS 서버 생성(있으면).
      force=True 면 번역·TTS를 다시 생성(텍스트 수정 후).
      step: "all"(전체) | "ocr"(이미지에서 영어 재추출만 — 번역·TTS는 그대로, 그 이후는 번역/TTS 재처리나 'all'로)
            | "translate"(기존 영어로 번역만 재생성) | "tts"(기존 영어로 mp3만 재생성).
      번역·TTS 실패 시 기존 값은 지우지 않는다. OCR 실패·빈 결과도 기존 값 유지(비파괴).
    - picture(그림): describe=true 면 1~5단계 AI 설명 생성.
    """
    row = db.query_one("SELECT * FROM english_pages WHERE id=?", (pid,))
    if not row:
        return {"id": pid, "ok": False}
    out: dict = {"id": pid}
    print(f"[proc] 페이지 {pid} 처리 시작 (kind={kind}, step={step})")
    if step == "ocr" and kind != "read":
        return {"id": pid, "ok": False, "reason": "OCR 재처리는 따라 읽기 페이지 전용입니다"}
    if kind == "read":
        en_all = (row["ocr_text"] or row["text_en"] or "").strip()
        if step == "ocr":
            # OCR 재처리: 이미지에서 영어만 재추출 — 번역·TTS는 건드리지 않는다(비파괴).
            img = row["image_path"]
            if not img:
                return {"id": pid, "ok": False, "reason": "이미지 없음 — OCR 불가"}
            try:
                en = (ocr.ocr_image(str(utils.abs_path(img))) or "").strip()
            except Exception as e:  # noqa: BLE001
                return {"id": pid, "ok": False,
                        "reason": f"OCR 실패({type(e).__name__}) — 기존 값 유지",
                        "ocr_error": f"{type(e).__name__}: {e}"}
            if not en:
                return {"id": pid, "ok": False, "reason": "OCR 결과 없음 — 기존 값 유지"}
            with db.tx() as c:
                c.execute("UPDATE english_pages SET ocr_text=?, text_en=? WHERE id=?", (en, en, pid))
            return {"id": pid, "ok": True, "ocr_text": en}
        if step == "translate":
            if not en_all:
                return {"id": pid, "ok": False, "reason": "영어 텍스트 없음(OCR 먼저)"}
            ko = llm.translate_en_to_ko(en_all, prompt=settings.read_trans_prompt())
            if not ko:
                return {"id": pid, "ok": False, "reason": "번역 실패(LLM 설정 확인) — 기존 번역 유지"}
            with db.tx() as c:
                c.execute("UPDATE english_pages SET translation=?, text_en=? WHERE id=?", (ko, en_all, pid))
            return {"id": pid, "ok": True, "translation": ko}
        if step == "tts":
            if not en_all:
                return {"id": pid, "ok": False, "reason": "영어 텍스트 없음(OCR 먼저)"}
            ok = _regen_tts(row, en_all)
            return {"id": pid, "ok": ok, **({} if ok else {"reason": "TTS 합성 실패(edge-tts 설치/네트워크 확인)"})}
        img = row["image_path"]
        en = "" if force else (row["ocr_text"] or "")
        if img and not en:
            print(f"[proc] p{pid} OCR 중…")
            try:
                en = ocr.ocr_image(str(utils.abs_path(img))) or ""
            except Exception as e:  # noqa: BLE001
                en = ""
                out["ocr_error"] = f"{type(e).__name__}: {e}"
                print(f"[ocr] 실패 page={pid}: {out['ocr_error']}")
        en = en or (row["ocr_text"] or "")
        ko = "" if force else (row["translation"] or "")
        # 번역과 TTS는 둘 다 영어 텍스트(en)만 의존 → OCR 이후 병렬 실행.
        # (OCR은 앞 단계에서 끝난 뒤에야 병렬이 가능 — OCR→번역/TTS 순서는 유지)
        need_trans = bool(en) and not ko
        need_tts = bool(en) and (force or not row["audio_path"])
        if need_trans or need_tts:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=2) as ex:
                f_trans = ex.submit(llm.translate_en_to_ko, en,
                                    prompt=settings.read_trans_prompt()) if need_trans else None
                f_tts = ex.submit(_regen_tts, row, en) if need_tts else None
            if f_trans is not None:
                ko = f_trans.result() or ""
                if force and not ko:
                    ko = row["translation"] or ""   # 번역 실패 시 기존 번역 유지(지우지 않음)
            if f_tts is not None:
                out["audio"] = f_tts.result()
        with db.tx() as c:
            c.execute("UPDATE english_pages SET ocr_text=?, text_en=?, translation=? WHERE id=?", (en, en, ko, pid))
        out.update({"ocr_text": en, "translation": ko})
        out["ok"] = bool(en)
        if not en:
            out["reason"] = "영어 텍스트 없음(이미지 업로드·OCR 확인)"
    elif describe:
        _gen_levels(pid)
        out["described"] = True
    return out


@router.get("/describe")
def describe(page_id: int, level: int = 3):
    """그림 보고 말하기: (페이지×단계) AI 설명 + TTS mp3. 캐시 있으면 재사용."""
    row = db.query_one("SELECT * FROM english_pages WHERE id=?", (page_id,))
    if not row:
        raise HTTPException(404, "page not found")
    level = max(1, min(5, int(level)))
    res = _gen_level(page_id, level) or {}
    if not res.get("text_en"):
        return {"cached": False, "ok": False, "reason": res.get("reason", "error")}
    return {"cached": res.get("cached", False), "ok": True, "level": level,
            "text_en": res["text_en"], "text_ko": res["text_ko"], "audio": res.get("audio", False)}


@router.get("/pages/{pid}/levels")
def list_levels(pid: int):
    """그림 모드: 페이지의 1~5단계 설명·오디오 유무 목록."""
    rows = db.query("SELECT level, text_en, text_ko, audio_path FROM english_phrase_cache WHERE page_id=? ORDER BY level", (pid,))
    return {"levels": [
        {"level": r["level"], "text_en": r["text_en"], "text_ko": r["text_ko"],
         "has_audio": bool(r["audio_path"] and str(r["audio_path"]).strip())}
        for r in rows
    ]}


@router.get("/pic-status")
def pic_status(book_id: int):
    """그림 트리 상태 배지: 페이지별 텍스트/mp3 보유 단계 수(●◐○ 3단계 표시용)."""
    rows = db.query(
        "SELECT c.page_id AS page_id, "
        "SUM(CASE WHEN c.text_en IS NOT NULL AND TRIM(c.text_en) <> '' THEN 1 ELSE 0 END) AS n_text, "
        "SUM(CASE WHEN c.audio_path IS NOT NULL AND TRIM(c.audio_path) <> '' THEN 1 ELSE 0 END) AS n_audio "
        "FROM english_phrase_cache c JOIN english_pages p ON p.id = c.page_id "
        "WHERE p.book_id = ? GROUP BY c.page_id", (book_id,))
    return {"status": {str(r["page_id"]): {"text": r["n_text"] or 0, "audio": r["n_audio"] or 0} for r in rows}}


def _rate_slot(rate: float) -> float:
    """?rate= 값 → 지원 속도 중 하나. 그 외 400."""
    for s in TTS_SPEEDS:
        if abs(rate - s) < 0.01:
            return s
    raise HTTPException(400, "rate는 0.5/0.8/1/1.25 중 하나여야 합니다")


def _audio_response(rel: str, text: str, sel: float):
    """선택 속도의 mp3 서빙 — 변형 파일이 없으면 그때 합성(원자적 교체, 2026-12-22).

    텍스트 없거나 합성 실패 → 404: 프론트는 브라우저 TTS 폴백(speakText)으로 이어간다.
    """
    if sel == 1.0:
        try:
            return utils.file_response(rel, "audio/mpeg")
        except FileNotFoundError:
            raise HTTPException(404, "file missing")
    vrel = _variant_rel(rel, sel)
    vabs = str(utils.abs_path(vrel))
    if not os.path.exists(vabs):
        t = (text or "").strip()
        if not t:
            raise HTTPException(404, "audio not found")
        if not _tts_variant_sync(t, vabs, _tts_voice_name(), sel):
            raise HTTPException(404, "synthesis failed")
    return utils.file_response(vrel, "audio/mpeg")


@router.get("/pages/{pid}/audio-level/{level}")
def get_level_audio(pid: int, level: int, rate: float = 1.0):
    """그림 단계별 TTS mp3 서빙 — ?rate=0.5|0.8|1|1.25 (속도별 네이티브 합성 변형, 없으면 온디맨드 합성)."""
    sel = _rate_slot(rate)
    row = db.query_one("SELECT audio_path, text_en FROM english_phrase_cache WHERE page_id=? AND level=?", (pid, level))
    if not row or not row["audio_path"]:
        raise HTTPException(404, "audio not found")
    return _audio_response(row["audio_path"], row["text_en"] or "", sel)


@router.get("/pages/{pid}/audio")
def get_page_audio(pid: int, rate: float = 1.0):
    """페이지 TTS 음성 서빙 — ?rate=0.5|0.8|1|1.25 (속도별 네이티브 합성 변형, 없으면 온디맨드 합성).

    아직 오디오가 없으면 404(프론트에서 비활성/브라우저 TTS 폴백).
    """
    sel = _rate_slot(rate)
    row = db.query_one("SELECT audio_path, ocr_text, text_en FROM english_pages WHERE id=?", (pid,))
    if not row or not row["audio_path"]:
        raise HTTPException(404, "audio not found")
    return _audio_response(row["audio_path"], row["ocr_text"] or row["text_en"] or "", sel)


@router.get("/pages/{pid}/image")
def get_page_image(pid: int):
    """페이지 대표 이미지(썬네일·본문). 아직 없으면 404."""
    row = db.query_one("SELECT image_path FROM english_pages WHERE id=?", (pid,))
    if not row or not row["image_path"]:
        raise HTTPException(404, "image not found")
    try:
        return utils.file_response(row["image_path"])
    except FileNotFoundError:
        raise HTTPException(404, "file missing")


@router.post("/pages/{pid}/process")
def process_page(pid: int, force: bool = False, step: str = "all"):
    """페이지 수동 재처리 — read: OCR→번역→TTS / picture: 1~5단계 설명.

    force=텍스트 수정 후 재생성. step: all(전체) | ocr(이미지에서 영어 재추출만) | translate(번역만) | tts(TTS만).
    """
    row = db.query_one("SELECT kind FROM english_pages WHERE id=?", (pid,))
    if not row:
        raise HTTPException(404, "page not found")
    if step not in ("all", "ocr", "translate", "tts"):
        raise HTTPException(400, "step은 all|ocr|translate|tts 중 하나여야 합니다")
    return {"ok": True, "result": _process_page(pid, kind=row["kind"] or "read", describe=(row["kind"] == "picture"), force=force, step=step)}


@router.get("/pages/{pid}")
def get_page(pid: int):
    row = db.query_one("SELECT * FROM english_pages WHERE id=?", (pid,))
    if not row:
        raise HTTPException(404, "page not found")
    return {"page": dict(row)}


@router.delete("/pages/{pid}")
def delete_page(pid: int):
    """페이지(그림) 삭제 — 이미지·페이지 TTS(4속도 변형 포함)·단계(1~5) TTS 파일 + DB 행."""
    row = db.query_one("SELECT image_path, audio_path FROM english_pages WHERE id=?", (pid,))
    if not row:
        raise HTTPException(404, "page not found")
    if row["image_path"]:
        try:
            utils.delete_file(row["image_path"])
        except Exception:  # noqa: BLE001
            pass
    audio_rels = [row["audio_path"]] + [ph["audio_path"] for ph in
                    db.query("SELECT audio_path FROM english_phrase_cache WHERE page_id=?", (pid,))]
    for rel in audio_rels:
        if rel:
            _delete_audio_family(str(rel))   # 기본 + _050/_080/_125 변형 함께 삭제(고아 방지)
    with db.tx() as c:
        c.execute("DELETE FROM english_phrase_cache WHERE page_id=?", (pid,))
        c.execute("UPDATE english_vocabulary SET page_id=NULL WHERE page_id=?", (pid,))
        c.execute("DELETE FROM english_pages WHERE id=?", (pid,))
    return {"ok": True}


@router.post("/pages/move")
def move_pages(payload: dict):
    """선택한 페이지들을 한 번에 다른 책으로 이동 — 종류 불일치·없는 페이지가 있으면 전체 중단."""
    try:
        target = int(payload.get("book_id"))
    except (TypeError, ValueError):
        raise HTTPException(400, "대상 책을 선택하세요")
    ids = []
    for v in payload.get("page_ids") or []:
        try: ids.append(int(v))
        except (TypeError, ValueError): pass
    ids = list(dict.fromkeys(ids))
    if not ids:
        raise HTTPException(400, "이동할 페이지를 선택하세요")
    bk = db.query_one("SELECT kind FROM english_books WHERE id=?", (target,))
    if not bk:
        raise HTTPException(400, "대상 책을 찾을 수 없어요")
    rows = db.query("SELECT id, kind, book_id FROM english_pages WHERE id IN (%s)" % ",".join("?" * len(ids)), tuple(ids))
    if len(rows) != len(ids):
        raise HTTPException(404, "일부 페이지를 찾을 수 없어요 — 이동을 취소했습니다")
    for pg in rows:
        if pg["book_id"] == target: continue
        if (bk["kind"] or "read") != (pg["kind"] or "read"):
            raise HTTPException(400, "다른 종류(따라 읽기/그림 보고 말하기)의 책으로는 옮길 수 없어요")
    with db.tx() as c:
        c.executemany("UPDATE english_pages SET book_id=? WHERE id=?", [(target, i) for i in ids])
    return {"ok": True, "moved": len(ids)}


@router.patch("/pages/{pid}")
def update_page(pid: int, payload: dict):
    # 책 이동: 대상 책이 있어야 하고, 책 종류(kind)와 페이지 종류가 같아야 한다
    if "book_id" in payload:
        try:
            target = int(payload["book_id"])
        except (TypeError, ValueError):
            raise HTTPException(400, "book_id가 올바르지 않아요")
        pg = db.query_one("SELECT kind FROM english_pages WHERE id=?", (pid,))
        bk = db.query_one("SELECT kind FROM english_books WHERE id=?", (target,))
        if not pg:
            raise HTTPException(404, "페이지를 찾을 수 없어요")
        if not bk:
            raise HTTPException(400, "대상 책을 찾을 수 없어요")
        if (bk["kind"] or "read") != (pg["kind"] or "read"):
            raise HTTPException(400, "다른 종류(따라 읽기/그림 보고 말하기)의 책으로는 옮길 수 없어요")
        payload = dict(payload); payload["book_id"] = target
    sets, params = [], []
    for f in ["ocr_text", "translation", "page_no", "book_id"]:
        if f in payload:
            sets.append(f"{f} = ?"); params.append(payload[f])
    if sets:
        params.append(pid)
        with db.tx() as c:
            c.execute(f"UPDATE english_pages SET {', '.join(sets)} WHERE id = ?", tuple(params))
    return {"ok": True}


# ── 단어 사전 검색(한글→한영 / 영어→영한·영영) ────
@router.get("/dict")
def dict_lookup(q: str = ""):
    """단어 사전. 한글이면 LLM(한→영), 영어면 LLM(영→한) + dictionaryapi.dev(영영 보강)."""
    q = (q or "").strip()
    if not q:
        raise HTTPException(400, "검색어를 입력하세요")
    out = {"term": q, "entries": [], "en_defs": [], "source": []}
    if llm.has_korean(q):
        # 한글 → 한영(LLM)
        r = llm.lookup(q)
        if r.get("ok"):
            out["entries"] = r.get("entries", [])
            out["source"].append("llm")
        else:
            out["llm_reason"] = r.get("reason")
    else:
        # 영어 → 영한(LLM)
        r = llm.lookup(q)
        if r.get("ok"):
            out["entries"] = r.get("entries", [])
            out["source"].append("llm")
        else:
            out["llm_reason"] = r.get("reason")
        # 영어 → 영영(무료 사전 API, 보강)
        out["en_defs"] = _en_dict(q)
        if out["en_defs"]:
            out["source"].append("dictionaryapi")
    return out


def _en_dict(word: str) -> list:
    """dictionaryapi.dev 영영 정의·발음. 실패하면 빈 목록."""
    import httpx
    try:
        with httpx.Client(timeout=httpx.Timeout(6.0, connect=4.0)) as c:
            r = c.get(f"https://api.dictionaryapi.dev/api/v2/entries/en/{word}")
            if r.status_code != 200:
                return []
            data = r.json()
        defs = []
        for item in data[:2]:
            for m in item.get("meanings", [])[:3]:
                defs.append({
                    "pos": m.get("partOfSpeech", ""),
                    "definition": (m.get("definitions") or [{}])[0].get("definition", ""),
                    "example": (m.get("definitions") or [{}])[0].get("example", ""),
                })
        return defs
    except Exception:  # noqa: BLE001
        return []


@router.get("/vocabulary/{vid}/detail")
def vocab_detail(vid: int, refresh: int = 0):
    """단어장 항목의 영영·영한 상세. 없으면 지금 수집해 저장한다(캐시)."""
    row = db.query_one("SELECT * FROM english_vocabulary WHERE id=?", (vid,))
    if not row:
        raise HTTPException(404, "not found")
    word = row["word"] or ""
    meanings = json.loads(row["meanings"] or "[]")
    en_defs = json.loads(row["en_defs"] or "[]")
    if (not en_defs) or refresh:
        en = _en_dict(word)          # 영영(dictionaryapi, 보강)
        if en:
            en_defs = en
    if (not meanings) or refresh:
        r = llm.lookup(word)         # 영한(LLM)
        if r.get("ok"):
            for e in r.get("entries", []):
                meanings.append({"meaning": e.get("meaning_ko", ""),
                                 "example_en": e.get("example_en", ""),
                                 "example_ko": e.get("example_ko", ""),
                                 "pos": e.get("pos", "")})
    with db.tx() as c:
        c.execute("UPDATE english_vocabulary SET meanings=?, en_defs=? WHERE id=?",
                  (json.dumps(meanings, ensure_ascii=False), json.dumps(en_defs, ensure_ascii=False), vid))
    return {"word": word, "meanings": meanings, "en_defs": en_defs}


# ── 단어장(모듈 8 연동은 노트 쪽 append로) ─────────
@router.get("/vocabulary")
def list_vocab(profile_id: int | None = None):
    if profile_id:
        rows = db.query("SELECT * FROM english_vocabulary WHERE profile_id=? ORDER BY created_at DESC", (profile_id,))
    else:
        rows = db.query("SELECT * FROM english_vocabulary ORDER BY created_at DESC")
    return {"vocabulary": [dict(r) for r in rows]}


@router.post("/vocabulary")
def add_vocab(payload: dict):
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO english_vocabulary(profile_id, word, meaning, meanings, en_defs, page_id, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (payload.get("profile_id"), payload.get("word", ""), payload.get("meaning", ""),
             json.dumps(payload.get("meanings") or [], ensure_ascii=False),
             json.dumps(payload.get("en_defs") or [], ensure_ascii=False),
             payload.get("page_id"), utils.now_iso()))
    return {"id": cur.lastrowid}


# ── 게이미피케이션 ───────────────────────────────
def _bump_gamification(profile_id):
    if not profile_id:
        return
    with db.tx() as c:
        row = c.execute("SELECT * FROM gamification WHERE profile_id=?", (profile_id,)).fetchone()
        if row is None:
            c.execute("INSERT INTO gamification(profile_id, streak_current, streak_best, level, points, updated_at) "
                      "VALUES (?,?,?,?,?,?)", (profile_id, 1, 1, 1, 10, utils.now_iso()))
        else:
            pts = (row["points"] or 0) + 10
            level = 1 + pts // 100
            c.execute("UPDATE gamification SET points=?, level=?, updated_at=? WHERE profile_id=?",
                      (pts, level, utils.now_iso(), profile_id))


@router.get("/gamification")
def gamification(profile: int | None = None):
    if profile:
        row = db.query_one("SELECT * FROM gamification WHERE profile_id=?", (profile,))
        return dict(row) if row else {"profile_id": profile, "streak_current": 0, "level": 1, "points": 0}
    return {"all": [dict(r) for r in db.query("SELECT * FROM gamification")]}


# ── 녹음 & 채점 (2026-12-16) ─────────────────────────────────────────
# 흐름: 브라우저 WAV 녹음(제자리 3버튼) → POST /assess
#   → Azure PA(발음평가 엔진=azure + 키) → 실패/미설정 시 Groq Whisper STT + 유사도 "참조 점수"
#   → LLM(read 스코프) 한국어 피드백(발음 + 인식 문장의 문법·표현 평가, 실패 시 템플릿)
#   → english_attempts 저장 + 게이미피케이션 점수
# 이력: GET /attempts(목록) · GET /attempts/{id}/audio(다시 듣기) · DELETE /attempts/{id}(삭제)
# 그림 모드 참고 텍스트: AI 설명 전문 / 짧은 목표 문장(english_targets 캐시) / 자유 말하기(unscripted)


def _groq_stt_cfg(scope: str = "read") -> dict | None:
    """STT(Whisper)용 Groq 설정 — 용도 스코프 1~3 → common 1~3 순으로 탐색.

    대회(scope="contest")는 대회 전용 Groq 설정을 먼저 보고, 비어 있으면 공통으로 폴백한다.
    (따라읽기/그림 스코프와 섞지 않음 — 대회 STT는 별개 설정으로 관리.)
    """
    for sc in ((scope, "common") if scope != "common" else ("common",)):
        for n in (1, 2, 3):
            c = llm._stage_cfg(n, scope)
            if c["engine"] == "groq" and c["api_key"]:
                return c
    return None


def _stt_whisper(wav_path: str, scope: str = "read") -> tuple:
    """Groq Whisper STT — (인식 텍스트|None, 오류사유)."""
    cfg = _groq_stt_cfg(scope)
    if not cfg:
        return None, "Groq 키 없음 — STT 폴백 불가"
    try:
        with open(wav_path, "rb") as f:
            r = httpx.post("https://api.groq.com/openai/v1/audio/transcriptions",
                           headers={"Authorization": "Bearer " + cfg["api_key"]},
                           files={"file": ("audio.wav", f.read(), "audio/wav")},
                           data={"model": "whisper-large-v3"},
                           timeout=60)
        if r.status_code != 200:
            return None, f"Whisper {r.status_code}: {r.text[:120]}"
        return (r.json().get("text") or "").strip(), ""
    except Exception as e:
        return None, f"{type(e).__name__}: {str(e)[:120]}"


def _similar_score(reference: str, recognized: str):
    """참조 점수(0~100) — 참고 텍스트 vs 인식 텍스트 단어 유사도(difflib). Azure 검증 점수 아님."""
    a = (reference or "").lower().split()
    b = (recognized or "").lower().split()
    if not a or not b:
        return None
    return round(difflib.SequenceMatcher(None, a, b).ratio() * 100)


def _feedback_template(scores: dict, bad_words: list, source: str) -> str:
    """LLM 실패 시 템플릿 피드백 — 점수·나쁜 단어로 한국어 문장 조립."""
    parts = []
    pron = scores.get("pron")
    if pron is not None:
        parts.append(f"전체 {pron}점" + (" (참조 점수 — 대략적인 추정이에요)" if source != "azure" else "") + "!")
    dims = [("발음 정확도", scores.get("accuracy")), ("유창함", scores.get("fluency")),
            ("완전성", scores.get("completeness")), ("억양·리듬", scores.get("prosody"))]
    got = [f"{lab} {v}" for lab, v in dims if v is not None]
    if got:
        parts.append(", ".join(got) + "가 나왔어요.")
    if bad_words:
        parts.append("연습해볼 단어: " + ", ".join(bad_words[:3]) + ".")
    parts.append("오늘도 최고야! 💪")
    return " ".join(parts)


def _sanitize_feedback(text: str) -> str:
    """LLM 피드백 후처리 — qwen이 섞는 한자·자기 수정 초안을 제거(2026-12-23).

    프롬프트 규칙만으로 한자가 안 막혀(예: 没有出现 반복) 서버에서 직접 정제한다:
    ① 구분선(---)으로 나눈 여러 초안이 있으면 마지막(최종) 버전만 유지
    ② 한자(CJK 통합·확장·호환) 문자 제거 — 한글·영어·숫자는 그대로
    ③ 남은 빈 줄·공백 정리
    """
    t = (text or "").strip()
    if not t:
        return t
    # 구분선으로 나눈 초안 중 마지막 버전만
    parts = [p.strip() for p in re.split(r"^\s*-{3,}\s*$", t, flags=re.MULTILINE) if p.strip()]
    if parts:
        t = parts[-1]
    # 깨진 문자(�) 제거
    t = t.replace("\ufffd", "")
    # 앞부분에 붙은 지시사항 에코 괄호("(점수 없음이므로 ... 담는다.)") 제거
    t = re.sub(r"^\s*\([^)]*\)\s*", "", t)
    # 한자 제거(한글·영어는 유지)
    t = re.sub(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]", "", t)
    # 자기 수정·메타 발언("다시 써 볼게요", "죄송해요, 다시 정리해 줄게요", "(다시 ...)")이
    # 섞인 문장은 제거 — 초안 반복 생성 시 첫 완성본을 남긴다.
    meta = ("다시 써", "다시 정리", "다시 작성", "다시 고쳐", "죄송해요", "다시 써볼게요",
            "(다시", "다시 쓸게요", "점수 자료가", "한 번 더 써", "이번에는 점수")
    sentences = re.split(r"(?<=[.!?。])\s+", t)
    kept = [s for s in sentences if not any(m in s for m in meta)]
    # 초안 반복 생성 시 같은 문장이 여러 번 나오면 첫 등장만 남긴다(유사도 0.75+)
    deduped = []
    for s in kept:
        if any(difflib.SequenceMatcher(None, s, k).ratio() > 0.75 for k in deduped):
            continue
        deduped.append(s)
    if deduped:
        t = " ".join(deduped)
    # 마지막이 마침표·느낌표·물음표로 끝나지 않으면 미완성 꼬리 문장은 버린다
    if t and t[-1] not in ".!?。":
        cut = max(t.rfind("."), t.rfind("!"), t.rfind("?"), t.rfind("。"))
        if cut > 0:
            t = t[:cut + 1]
    # 한자 제거로 생긴 이중 공백·빈 줄 정리
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t


def _llm_feedback(mode: str, reference: str, recognized: str, scores: dict, bad_words: list, source: str) -> tuple[str, str]:
    """아이 눈높이 한국어 피드백 — LLM(read 스코프) 생성, 실패 시 템플릿 폴백.

    반환: (피드백 텍스트, 생성 주체) — 주체: "llm"(AI 엔진 이름) 또는 "template"(폴백).
    프롬프트: 설정→영어→말하기 피드백 프롬프트(speak_fb_prompt, 빈값 → 기본=발음+문법·표현 평가).
    """
    bad = ", ".join(bad_words[:5]) if bad_words else "(없음)"
    sc = ", ".join(f"{k}={v}" for k, v in scores.items() if v is not None) or "없음"
    user = (f"[모드] {'그림 보고 말하기' if mode == 'picture' else '따라 읽기'}\n"
            f"[참고 텍스트] {reference or '(자유 말하기 — 참고 없음)'}\n"
            f"[아이가 말한 것(인식)] {recognized or '(인식 실패)'}\n"
            f"[점수] {sc} (출처: {'Azure 발음 평가' if source == 'azure' else '참조 점수(STT 비교)'})\n"
            f"[연습 단어] {bad}")
    sys = settings.speak_feedback_prompt(mode)
    try:
        out = _sanitize_feedback((llm._call(sys, user, "read") or "").strip())
        if out:
            return out[:600], (llm._last_call.get("engine") or "llm")
    except Exception as e:
        print(f"[assess] LLM 피드백 실패: {type(e).__name__}: {str(e)[:120]}")
    return _feedback_template(scores, bad_words, source), "template"


def _award_attempt(profile_id, score) -> int:
    """시도시 게이미피케이션 점수 — 90+:20 / 70+:10 / 기타·무점수:5(참여). 부여 포인트 반환(프로필 없으면 0)."""
    if not profile_id:
        return 0
    try:
        s = int(score) if score is not None else 0
    except (TypeError, ValueError):
        s = 0
    pts = 20 if s >= 90 else 10 if s >= 70 else 5
    with db.tx() as c:
        row = c.execute("SELECT * FROM gamification WHERE profile_id=?", (profile_id,)).fetchone()
        if row is None:
            c.execute("INSERT INTO gamification(profile_id, streak_current, streak_best, level, points, updated_at) "
                      "VALUES (?,?,?,?,?,?)", (profile_id, 1, 1, 1, pts, utils.now_iso()))
        else:
            new_pts = (row["points"] or 0) + pts
            c.execute("UPDATE gamification SET points=?, level=?, updated_at=? WHERE profile_id=?",
                      (new_pts, 1 + new_pts // 100, utils.now_iso(), profile_id))
    return pts


def _run_assess(abs_path: str, reference: str) -> dict:
    """채점 파이프라인(동기 — 호출부는 asyncio.to_thread). Azure PA → Whisper 폴백, 정규화 결과 반환."""
    out = {"source": "none", "recognized": "", "scores": {}, "words": [], "pa_reason": "", "stt_error": ""}
    if settings.speaking_available():
        res = pa.assess_file(abs_path, reference, settings._azure_key(),
                             settings.azure_region() or "koreacentral")
        if res.get("ok"):
            out.update(source="azure", recognized=res.get("recognized") or "",
                       scores=res.get("scores") or {}, words=res.get("words") or [])
            return out
        out["pa_reason"] = res.get("reason") or "알 수 없음"
        print(f"[assess] Azure PA 실패({out['pa_reason']}) → STT 폴백")
    else:
        out["pa_reason"] = "발음평가 엔진 미설정(none)"
    rec, err = _stt_whisper(abs_path)
    out["stt_error"] = err
    if rec is not None:
        out.update(source="llm", recognized=rec,
                   scores={"pron": _similar_score(reference, rec)} if reference.strip() else {})
    return out


def _wav_duration_sec(path: str):
    """WAV 길이(초) — 헤더만 읽음. 비WAV·손상·파일없음이면 None. 성장 탭 '영어 말하기' 자동 합산용."""
    try:
        import wave
        with wave.open(path, "rb") as w:
            fr = w.getframerate()
            if not fr:
                return None
            return round(w.getnframes() / fr, 1)
    except Exception:  # noqa: BLE001
        return None


def backfill_attempt_durations() -> int:
    """duration_sec가 없는 시도 행을 WAV 헤더로 채움 — 파일 없음·손상은 NULL 유지(합산에서는 단순 제외)."""
    rows = db.query("SELECT id, audio_path FROM english_attempts "
                    "WHERE duration_sec IS NULL AND audio_path IS NOT NULL AND audio_path != ''")
    n = 0
    with db.tx() as c:
        for r in rows:
            d = _wav_duration_sec(str(config.FILES_DIR / r["audio_path"]))
            if d is not None:
                c.execute("UPDATE english_attempts SET duration_sec=? WHERE id=?", (d, r["id"]))
                n += 1
    return n


@router.post("/assess")
async def assess(file: UploadFile = File(...), reference_text: str = Form(""),
                 mode: str = Form("read"), page_id: int = Form(0),
                 profile_id: int | None = Form(None), level: int = Form(0)):
    """녹음 업로드 & 채점 — WAV + 참고 텍스트. Azure PA → Whisper/LLM 폴백 체인, 이력 저장 + 점수 부여."""
    data = await file.read()
    if len(data) < 2000:
        raise HTTPException(400, "녹음이 너무 짧아요 — 조금 더 길게 말해볼까?")
    meta = utils.save_upload("english-attempts", file.filename or "rec.wav", data, str(page_id or 0))
    abs_path = str(config.FILES_DIR / meta["rel_path"])
    dur_sec = _wav_duration_sec(abs_path)
    reference = (reference_text or "").strip()
    res = await asyncio.to_thread(_run_assess, abs_path, reference)
    bad_words = [w["word"] for w in res.get("words", [])
                 if (w.get("error") or "None") != "None"
                 or (w.get("accuracy") is not None and w["accuracy"] < 70)][:6]
    scores = res.get("scores") or {}
    score_val = int(scores["pron"]) if scores.get("pron") is not None else None
    feedback, fb_engine = await asyncio.to_thread(_llm_feedback, mode, reference,
                                                  res.get("recognized") or "", scores, bad_words, res.get("source") or "none")
    detail = json.dumps({"scores": scores, "words": res.get("words") or [], "bad_words": bad_words,
                         "pa_reason": res.get("pa_reason") or "", "stt_error": res.get("stt_error") or "",
                         "feedback_source": fb_engine},
                        ensure_ascii=False)
    awarded = _award_attempt(profile_id, score_val)
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO english_attempts(profile_id, prompt_text, recognized_text, correction, score, created_at, "
            "mode, page_id, audio_path, detail, reference_text, source, duration_sec) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (profile_id, reference, res.get("recognized") or "", feedback, score_val, utils.now_iso(),
             mode, page_id or None, meta["rel_path"], detail, reference, res.get("source") or "none", dur_sec))
        aid = cur.lastrowid
    return {"ok": True, "id": aid, "source": res.get("source") or "none", "score": score_val,
            "recognized": res.get("recognized") or "", "scores": scores, "words": res.get("words") or [],
            "bad_words": bad_words, "feedback": feedback, "fb_engine": fb_engine, "awarded": awarded,
            "note": res.get("pa_reason") or res.get("stt_error") or ""}


@router.get("/attempts")
def list_attempts(page_id: int | None = None, mode: str | None = None, limit: int = 20):
    sql = ("SELECT id, profile_id, mode, page_id, recognized_text, correction, score, source, audio_path, "
           "detail, reference_text, created_at "
           "FROM english_attempts")
    where, params = [], []
    if page_id:
        where.append("page_id=?"); params.append(page_id)
    if mode:
        where.append("mode=?"); params.append(mode)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(max(1, min(int(limit), 100)))
    rows = [dict(r) for r in db.query(sql, tuple(params))]
    for r in rows:
        ap = r.pop("audio_path", None)
        r["has_audio"] = bool(ap) and (config.FILES_DIR / ap).exists()
        d = r.pop("detail", None)
        try:
            r["detail"] = json.loads(d) if d else None   # Azure 상세(scores/words/bad_words…) — 낡은 행 NULL/깨진 JSON → None
        except (TypeError, ValueError):
            r["detail"] = None
    return {"attempts": rows}


@router.get("/attempts/{aid}/audio")
def attempt_audio(aid: int):
    row = db.query_one("SELECT audio_path FROM english_attempts WHERE id=?", (aid,))
    if not row or not row["audio_path"]:
        raise HTTPException(404, "오디오 없음")
    try:
        return utils.file_response(row["audio_path"], "audio/wav")
    except FileNotFoundError:
        raise HTTPException(404, "오디오 파일 없음")


@router.delete("/attempts/{aid}")
def delete_attempt(aid: int):
    row = db.query_one("SELECT audio_path FROM english_attempts WHERE id=?", (aid,))
    if not row:
        raise HTTPException(404, "시도시 이력이 없습니다")
    with db.tx() as c:
        c.execute("DELETE FROM english_attempts WHERE id=?", (aid,))
    if row["audio_path"]:
        try:
            fp = config.FILES_DIR / row["audio_path"]
            fp.unlink(missing_ok=True)
            fp.parent.rmdir()  # 빈 페이지 폴더 제거(남은 녹음이 있으면 OSError로 유지)
        except OSError:
            pass
    return {"ok": True, "deleted": aid}


@router.post("/target-sentence")
def target_sentence(payload: dict):
    """그림 모드 짧은 목표 문장 — LLM 생성 + 캐시(english_targets, 페이지×단계). 이미 있으면 캐시 반환."""
    page_id = int(payload.get("page_id") or 0)
    level = int(payload.get("level") or 1)
    if not page_id:
        raise HTTPException(400, "page_id 필요")
    row = db.query_one("SELECT sentence FROM english_targets WHERE page_id=? AND level=?", (page_id, level))
    if row and row["sentence"]:
        return {"sentence": row["sentence"], "cached": True}
    desc = db.query_one("SELECT text_en FROM english_phrase_cache WHERE page_id=? AND level=?", (page_id, level))
    text_en = (desc["text_en"] if desc else "") or ""
    if not text_en.strip():
        raise HTTPException(400, "AI 설명이 아직 없어요 — 먼저 '🔊 AI가 읽어주기'로 설명을 생성하세요")
    sys = ("아래 그림 설명에서 아이가 말할 수 있는 짧은 영어 목표 문장 하나(5~12단어, 초등학교 수준)를 만들어. "
           "문장만 출력하고(인용부호·설명 없이) 끝내.")
    try:
        s = (llm._call(sys, text_en, "read") or "").strip()
    except Exception as e:
        raise HTTPException(502, f"목표 문장 생성 실패: {type(e).__name__}: {str(e)[:100]}")
    s = s.strip().strip('"').strip("'").splitlines()[0][:200] if s else ""
    if not s:
        raise HTTPException(502, "목표 문장 생성 실패(빈 응답)")
    with db.tx() as c:
        c.execute("INSERT INTO english_targets(page_id, level, sentence, created_at) VALUES (?,?,?,?) "
                  "ON CONFLICT(page_id, level) DO UPDATE SET sentence=excluded.sentence, created_at=excluded.created_at",
                  (page_id, level, s, utils.now_iso()))
    return {"sentence": s, "cached": False}
