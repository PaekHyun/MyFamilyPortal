# ── 모듈 6 확장: 말하기 대회 ──────────────────────
# 주제 → 참여자(아빠/엄마/시연)별 대본(수준 자유) → 촬영(영상 기록 + WAV 평가용)
# → 저장만(pending) → 나중에 평가: Azure(발음) ∥ STT(Whisper, 항상 병행) → LLM 피드백
# (대회 전용 LLM scope 'contest' · 대회 전용 피드백 프롬프트 · 대회 전용 Azure 키/리전)
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from .. import db, llm, pa, utils
from ..modules import english as en_mod
from ..modules import settings

router = APIRouter(prefix="/api/v1/contest", tags=["contest"])

PARTICIPANTS = {"dad": "아빠", "mom": "엄마", "siyeon": "시연"}


def _require_participant(v):
    if v not in PARTICIPANTS:
        raise HTTPException(400, "참여자는 아빠·엄마·시연 중 하나여야 해요")
    return v


def _del_rel(rel_path: str | None):
    if not rel_path:
        return
    try:
        from .. import config
        p = config.FILES_DIR / rel_path
        if p.exists():
            p.unlink()
    except Exception:  # noqa: BLE001
        pass


def _attempt_dict(r):
    d = dict(r)
    for k in ("azure_scores", "detail"):
        try:
            d[k] = json.loads(d[k]) if d.get(k) else None
        except Exception:  # noqa: BLE001
            d[k] = None
    return d


# ── 주제 ──────────────────────────────────────────
@router.get("/topics")
def list_topics():
    return {"topics": [dict(r) for r in db.query("SELECT * FROM contest_topics ORDER BY id")]}


@router.post("/topics")
def create_topic(payload: dict):
    title = str(payload.get("title") or "").strip()
    if not title:
        raise HTTPException(400, "주제 이름을 입력하세요")
    if db.query_one("SELECT id FROM contest_topics WHERE title=?", (title,)):
        raise HTTPException(400, f"'{title}' 주제는 이미 있어요")
    with db.tx() as c:
        cur = c.execute("INSERT INTO contest_topics(title, note, created_at) VALUES (?,?,?)",
                        (title, str(payload.get("note") or "").strip(), utils.now_iso()))
    return {"id": cur.lastrowid}


@router.patch("/topics/{tid}")
def update_topic(tid: int, payload: dict):
    sets, params = [], []
    for f in ("title", "note"):
        if f in payload:
            sets.append(f"{f} = ?"); params.append(str(payload[f]).strip())
    if sets:
        params.append(tid)
        with db.tx() as c:
            c.execute(f"UPDATE contest_topics SET {', '.join(sets)} WHERE id = ?", tuple(params))
    return {"ok": True}


@router.delete("/topics/{tid}")
def delete_topic(tid: int):
    """주제 삭제 — 대본과 그 시도의 영상·음성 파일까지 정리한다."""
    for s in db.query("SELECT id FROM contest_scripts WHERE topic_id=?", (tid,)):
        _delete_script_files(s["id"])
    with db.tx() as c:
        c.execute("DELETE FROM contest_scripts WHERE topic_id=?", (tid,))
        c.execute("DELETE FROM contest_topics WHERE id=?", (tid,))
    return {"ok": True}


# ── 대본 ──────────────────────────────────────────
@router.get("/scripts")
def list_scripts(topic_id: int | None = None):
    sql = "SELECT * FROM contest_scripts"
    params: list = []
    if topic_id:
        sql += " WHERE topic_id=?"; params.append(topic_id)
    return {"scripts": [dict(r) for r in db.query(sql + " ORDER BY participant, level, id", tuple(params))]}


@router.post("/scripts")
def create_script(payload: dict):
    if not payload.get("topic_id") or not db.query_one("SELECT id FROM contest_topics WHERE id=?", (payload["topic_id"],)):
        raise HTTPException(400, "주제를 먼저 선택하세요")
    if not str(payload.get("script_en") or "").strip():
        raise HTTPException(400, "영어 대본을 입력하세요")
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO contest_scripts(topic_id, participant, level, script_en, script_ko, created_at) VALUES (?,?,?,?,?,?)",
            (int(payload["topic_id"]), _require_participant(payload.get("participant")),
             str(payload.get("level") or "").strip(), str(payload["script_en"]).strip(),
             str(payload.get("script_ko") or "").strip(), utils.now_iso()))
    return {"id": cur.lastrowid}


# ── 대본 자동 제작(LLM — 매번 새로 만든다) ───────
_LEVEL_GUIDE = {
    "초급 1": "3~5문장, 아주 짧고 쉬운 단어와 단순한 문장 구조(현재형 위주)",
    "초급 2": "4~6문장, 쉬운 일상 표현, 현재형·단순 과거 위주",
    "초급 3": "6~8문장, 일상 표현, 과거·현재·미래 기본형 포함",
    "중급 1": "8~10문장, 연결어(and, but, because, so) 사용, 과거·미래 표현",
    "중급 2": "9~12문장, 관용 표현 1~2개, 접속사·관계 표현 포함",
    "중급 3": "10~12문장, 자연스러운 말투, 감정·이유·계획을 구체적으로",
    "고급 1": "12~15문장, 관용 표현·비유 포함, 다양한 시제와 문장 구조",
    "고급 2": "13~17문장, 자연스럽고 풍부한 표현, 의견·이유를 논리적으로",
    "고급 3": "15~20문장, 고급 어휘·관용 표현·문학적 표현, 설득력 있는 구성",
}


@router.post("/scripts/generate")
def generate_script(payload: dict):
    """주제·참여자·수준에 맞는 영어 대본을 LLM으로 새로 작성한다(저장하지 않음)."""
    if not payload.get("topic_id") or not db.query_one("SELECT id FROM contest_topics WHERE id=?", (payload["topic_id"],)):
        raise HTTPException(400, "주제를 먼저 선택하세요")
    participant = _require_participant(payload.get("participant"))
    level = str(payload.get("level") or "").strip()
    topic = db.query_one("SELECT title FROM contest_topics WHERE id=?", (payload["topic_id"],))
    guide = _LEVEL_GUIDE.get(level, "주제와 수준에 어울리는 자연스러운 영어 대본")
    try:
        out = (llm._call(
            f"너는 말하기 대회 대본을 만드는 영어 선생님이야. 주제 '{topic['title']}'에 대해 "
            f"'{PARTICIPANTS[participant]}'가 말할 영어 대본을 새로 써줘. 수준: {level} — {guide}. "
            "대본만 출력하고 설명·따옴표·제목 없이 대본 본문만 쓴다.",
            "대본을 만들어줘.", "contest") or "").strip()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"대본 제작 실패: {type(e).__name__}: {str(e)[:120]}")
    if not out:
        raise HTTPException(502, "대본 결과가 비어 있어요")
    return {"script_en": out}


@router.patch("/scripts/{sid}")
def update_script(sid: int, payload: dict):
    sets, params = [], []
    if "participant" in payload:
        sets.append("participant = ?"); params.append(_require_participant(payload["participant"]))
    for f in ("level", "script_en", "script_ko"):
        if f in payload:
            sets.append(f"{f} = ?"); params.append(str(payload[f]).strip())
    if sets:
        params.append(sid)
        with db.tx() as c:
            c.execute(f"UPDATE contest_scripts SET {', '.join(sets)} WHERE id = ?", tuple(params))
    return {"ok": True}


def _delete_script_files(sid: int):
    for a in db.query("SELECT video_path, audio_path FROM contest_attempts WHERE script_id=?", (sid,)):
        _del_rel(a["video_path"]); _del_rel(a["audio_path"])


@router.delete("/scripts/{sid}")
def delete_script(sid: int):
    _delete_script_files(sid)
    with db.tx() as c:
        c.execute("DELETE FROM contest_attempts WHERE script_id=?", (sid,))
        c.execute("DELETE FROM contest_scripts WHERE id=?", (sid,))
    return {"ok": True}


@router.post("/scripts/{sid}/translate")
def translate_script(sid: int):
    """대본 한국어 번역 — 대회 LLM scope. 실패하면 기존 번역 유지."""
    row = db.query_one("SELECT script_en, script_ko FROM contest_scripts WHERE id=?", (sid,))
    if not row or not (row["script_en"] or "").strip():
        raise HTTPException(400, "번역할 영어 대본이 없어요")
    try:
        out = (llm._call("다음 영어 대본을 자연스러운 한국어 문장으로 번역해줘. "
                         "대본만 번역하고 설명·따옴표 없이 번역문만 출력해.",
                         row["script_en"], "contest") or "").strip()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"번역 실패: {type(e).__name__}: {str(e)[:120]}")
    if not out:
        raise HTTPException(502, "번역 결과가 비어 있어요")
    with db.tx() as c:
        c.execute("UPDATE contest_scripts SET script_ko=? WHERE id=?", (out, sid))
    return {"script_ko": out}


# ── 촬영 시도(저장만 — 평가는 나중에) ─────────────
@router.post("/attempts/upload")
async def upload_attempt(script_id: int = Form(...), participant: str = Form(...),
                         video: UploadFile = File(...), audio: UploadFile = File(...)):
    """촬영 저장 — 평가를 하지 않고 pending으로 남긴다."""
    _require_participant(participant)
    if not db.query_one("SELECT id FROM contest_scripts WHERE id=?", (script_id,)):
        raise HTTPException(400, "대본을 찾을 수 없어요")
    with db.tx() as c:
        cur = c.execute("INSERT INTO contest_attempts(script_id, participant, status, created_at) VALUES (?,?, 'pending', ?)",
                        (script_id, participant, utils.now_iso()))
    aid = cur.lastrowid
    try:
        v = await utils.save_upload_stream("english", video.filename or "contest.webm", video,
                                           "contest", str(script_id), str(aid))
        a = utils.save_upload("english", audio.filename or "contest.wav",
                              await audio.read(), "contest", str(script_id), str(aid))
    except Exception:  # noqa: BLE001
        with db.tx() as c:
            c.execute("DELETE FROM contest_attempts WHERE id=?", (aid,))
        raise
    with db.tx() as c:
        c.execute("UPDATE contest_attempts SET video_path=?, audio_path=? WHERE id=?",
                  (v["rel_path"], a["rel_path"], aid))
    return {"id": aid, "status": "pending"}


@router.get("/attempts")
def list_attempts(script_id: int | None = None, participant: str | None = None):
    sql = "SELECT * FROM contest_attempts"
    params: list = []
    if script_id:
        sql += " WHERE script_id=?"; params.append(script_id)
    if participant:
        sql += (" AND" if params else " WHERE") + " participant=?"; params.append(participant)
    return {"attempts": [_attempt_dict(r) for r in db.query(sql + " ORDER BY id DESC", tuple(params))]}


@router.get("/attempts/{aid}/video")
def get_attempt_video(aid: int):
    row = db.query_one("SELECT video_path FROM contest_attempts WHERE id=?", (aid,))
    if not row or not row["video_path"]:
        raise HTTPException(404, "video not found")
    try:
        return utils.file_response(row["video_path"])
    except FileNotFoundError:
        raise HTTPException(404, "file missing")


@router.delete("/attempts/{aid}")
def delete_attempt(aid: int):
    row = db.query_one("SELECT video_path, audio_path FROM contest_attempts WHERE id=?", (aid,))
    if row:
        _del_rel(row["video_path"]); _del_rel(row["audio_path"])
    with db.tx() as c:
        c.execute("DELETE FROM contest_attempts WHERE id=?", (aid,))
    return {"ok": True}


# ── 평가(나중에 — Azure ∥ STT 병행 후 LLM 피드백) ──
def _contest_llm_feedback(script_en: str, recognized: str, scores: dict,
                          bad_words: list, azure_ok: bool, stt_ok: bool) -> tuple[str, str]:
    bad = ", ".join(bad_words[:5]) if bad_words else "(없음)"
    sc = ", ".join(f"{k}={v}" for k, v in scores.items() if v is not None) or "없음"
    user = (f"[모드] 말하기 대회\n[참고 대본] {script_en or '(없음)'}\n"
            f"[인식 문장] {recognized or '(인식 실패)'}\n"
            f"[발음 점수] {sc} (Azure: {'있음' if azure_ok else '없음'}, STT 인식: {'있음' if stt_ok else '없음'})\n"
            f"[연습 단어] {bad}")
    try:
        out = en_mod._sanitize_feedback((llm._call(settings.speak_feedback_prompt("contest"), user, "contest") or "").strip())
        if out:
            return out[:800], (llm._last_call.get("engine") or "llm")
    except Exception as e:  # noqa: BLE001
        print(f"[contest] LLM 피드백 실패: {type(e).__name__}: {str(e)[:120]}")
    return en_mod._feedback_template(scores, bad_words, "azure" if azure_ok else "llm"), "template"


@router.post("/attempts/{aid}/evaluate")
def evaluate_attempt(aid: int):
    """저장된 시도 평가 — Azure(발음)와 STT(Whisper)를 병행 실행하고 LLM 피드백을 만든다."""
    from .. import config
    row = db.query_one("SELECT * FROM contest_attempts WHERE id=?", (aid,))
    if not row:
        raise HTTPException(404, "시도를 찾을 수 없어요")
    scr = db.query_one("SELECT * FROM contest_scripts WHERE id=?", (row["script_id"],))
    if not scr or not row["audio_path"]:
        raise HTTPException(400, "대본 또는 음성이 없어 평가할 수 없어요")
    wav = str(config.FILES_DIR / row["audio_path"])
    reference = scr["script_en"] or ""

    def _run_azure():
        key = settings.contest_azure_key()
        if not key:
            return {"ok": False, "reason": "대회 전용 Azure 키 없음(설정→영어에서 대회 Azure 키 입력 또는 전역 키 사용)"}
        return pa.assess_file(wav, reference, key, settings.contest_azure_region())

    def _run_stt():
        return en_mod._stt_whisper(wav, scope="contest")

    with ThreadPoolExecutor(max_workers=2) as ex:
        fut_az = ex.submit(_run_azure)
        fut_stt = ex.submit(_run_stt)
        az = fut_az.result()
        stt_text, stt_err = fut_stt.result()

    scores, words = {}, []
    if az.get("ok"):
        scores = dict(az.get("scores") or {})
        words = az.get("words") or []
    recognized = (az.get("recognized") or "") if az.get("ok") else ""
    if not recognized:
        recognized = stt_text or ""
    if not az.get("ok") and stt_text:
        sim = en_mod._similar_score(reference, stt_text)
        if sim is not None:
            scores = {"pron": sim}   # Azure 없으면 STT 유사도로 점수 대신
    bad_words = [w.get("word", "") for w in words
                 if str(w.get("error") or "") not in ("", "None")][:5]
    feedback, fb_src = _contest_llm_feedback(reference, recognized, scores, bad_words,
                                             bool(az.get("ok")), bool(stt_text))
    detail = {"azure_ok": bool(az.get("ok")), "azure_reason": az.get("reason", ""),
              "stt_ok": bool(stt_text), "stt_reason": stt_err or "",
              "participant": row["participant"], "level": scr["level"] or ""}
    status = "evaluated" if (az.get("ok") or stt_text or feedback) else "failed"
    with db.tx() as c:
        c.execute(
            "UPDATE contest_attempts SET status=?, azure_scores=?, stt_text=?, recognized_text=?, "
            "feedback=?, feedback_source=?, score=?, detail=?, evaluated_at=? WHERE id=?",
            (status, json.dumps({"scores": scores, "words": words}, ensure_ascii=False),
             stt_text or "", recognized, feedback, fb_src, scores.get("pron"),
             json.dumps(detail, ensure_ascii=False), utils.now_iso(), aid))
    return {"id": aid, "status": status, "score": scores.get("pron"),
            "feedback": feedback, "feedback_source": fb_src}
