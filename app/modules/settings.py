"""설정 모듈 — 모듈별 옵션.

- 캘린더: 구글 동기화 주기 `sync_minutes`(google_calendar.json). 5~120분, 5분 단위.
- 게시판: 작성자 이름 목록 `board_authors`(JSON). 게시판 글쓰기 드롭다운에 사용.
"""
from __future__ import annotations

import json
import re
from datetime import datetime

from fastapi import APIRouter, HTTPException

from .. import config, db, gcal, llm, ocr, storage

router = APIRouter(prefix="/api/v1/settings", tags=["settings"])

DEFAULT_BOARD_AUTHORS = ["엄마", "아빠", "시연"]


def _get(key: str, default: str | None = None) -> str | None:
    row = db.query_one("SELECT value FROM settings WHERE key=?", (key,))
    return row["value"] if row else default


# 여행 PDF 간격·섹션 순서
TRIP_PDF_SECTION_KEYS = ("schedule", "food", "stay", "checklist")
TRIP_PDF_SECTION_LABELS = {"schedule": "📅 일정", "food": "🍽 맛집", "stay": "🏨 숙소", "checklist": "🎒 준비물 체크리스트"}


def _trip_pdf_mm(key: str, default: int) -> int:
    try:
        v = int(float(_get(key, str(default)) or default))
    except Exception:  # noqa: BLE001
        return default
    return max(0, min(40, v))


def trip_pdf_date_gap_before() -> int:
    """날짜 헤더 위 여백(mm) — 전날 마지막 일정 → 날짜 헤더."""
    return _trip_pdf_mm("trip_pdf_date_gap_before", 10)


def trip_pdf_date_gap_after() -> int:
    """날짜 헤더 아래 여백(mm) — 날짜 헤더 → 그날 첫 일정."""
    return _trip_pdf_mm("trip_pdf_date_gap_after", 5)


def trip_pdf_header_gap(key: str, which: str) -> int:
    """섹션 제목(밴드) 헤더 간격(mm) — before: 이전 내용 → 밴드 위, after: 밴드 아래 → 첫 내용."""
    default = 12 if which == "before" else 8
    if key not in TRIP_PDF_SECTION_KEYS or which not in ("before", "after"):
        return default
    return _trip_pdf_mm(f"trip_pdf_hdr_{key}_{which}", default)


def trip_pdf_header_gaps() -> dict:
    return {k: {"before": trip_pdf_header_gap(k, "before"), "after": trip_pdf_header_gap(k, "after")}
            for k in TRIP_PDF_SECTION_KEYS}


def trip_pdf_section_order() -> list[str]:
    """PDF·인쇄 섹션 순서 — 유효한 4개 키 전체가 아니면 기본값."""
    raw = _get("trip_pdf_section_order", "")
    keys = [k.strip() for k in (raw or "").split(",") if k.strip() in TRIP_PDF_SECTION_KEYS]
    if sorted(keys) != sorted(TRIP_PDF_SECTION_KEYS):
        return list(TRIP_PDF_SECTION_KEYS)
    return keys


def _set(key: str, value: str) -> None:
    with db.tx() as c:
        c.execute("INSERT INTO settings(key,value) VALUES(?,?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def en_tts_voice() -> str:
    return _get("en_tts_voice", "female") or "female"


def en_tts_rate() -> float:
    """TTS **기준속도**(mp3 생성 속도). 학습 화면 기본 재생은 이보다 느린 1.0× = (1.0/기준)."""
    try:
        return float(_get("en_tts_rate", "1.25"))
    except Exception:  # noqa: BLE001
        return 1.25


def _timeout(key: str, default: int = 60) -> int:
    """LLM 호출 타임아웃(초) — 10~600 클램프, 빈값·깨진값 → 기본 60."""
    try:
        v = int(float(_get(key) or ""))
    except Exception:  # noqa: BLE001
        return default
    return max(10, min(600, v))


def llm_timeout_text() -> int:
    """LLM 텍스트 호출 타임아웃(초) — 번역·평가·피드백 등. 기본 60."""
    return _timeout("llm_timeout_text")


def llm_timeout_vision() -> int:
    """LLM 비전 호출 타임아웃(초) — 그림 설명 등. 기본 60."""
    return _timeout("llm_timeout_vision")


def _int_opt(key: str, default: int, lo: int, hi: int) -> int:
    """정수 옵션 — lo~hi 클램프, 빈값·깨진값 → default."""
    try:
        v = int(float(_get(key) or ""))
    except Exception:  # noqa: BLE001
        return default
    return max(lo, min(hi, v))


# ── LLM 생성 토큰 상한 + 비전 이미지 다운스케일 (2026-12-23) ────────────────────────────
# llama.cpp 등 로컬 AI 서버의 메모리 지속 증가 완화: ① max_tokens로 runaway generation 차단
# ② 비전 이미지를 최대 변으로 줄여 페이로드·이미지 토큰·프리필 메모리 감소. llm.py가 매 호출 시 읽음.
def llm_max_text_tokens() -> int:
    """LLM 텍스트 호출 max_tokens(생성 상한). 기본 1024 — 번역·평가·피드백·단어장은 모두 1024 이내."""
    return _int_opt("llm_max_text_tokens", 1024, 128, 8192)


def llm_max_vision_tokens() -> int:
    """LLM 비전 호출 max_tokens(생성 상한). 기본 512 — 그림 설명은 한 문장(~80토큰)이라 6배 여유."""
    return _int_opt("llm_max_vision_tokens", 512, 64, 8192)


def llm_image_downscale() -> int:
    """비전 이미지 다운스케일 최대 변(px). 기본 1280 — 0이면 다운스케일 끔(원본 전송)."""
    return _int_opt("llm_image_downscale", 1280, 0, 4096)


def llm_image_quality() -> int:
    """다운스케일 시 JPEG 품질(50~95). 기본 85 — 낮출수록 페이로드·서버 메모리 감소."""
    return _int_opt("llm_image_quality", 85, 50, 95)


# ── AI 출력 언어 규칙(한자 방지) + 말하기 피드백 프롬프트 (2026-12-22) ──────────────
LANG_GUARD_DEFAULT = ("[출력 언어 규칙] 한국어로 쓸 때는 한글만 사용한다. "
                      "한자(중국어 문자, 간체·번체 포함)는 절대 섞지 않는다 — "
                      "한자가 떠오르면 반드시 한글로 다시 쓴다. "
                      "작업이 영어를 요구할 때만 영어로 쓴다.")


def llm_lang_guard() -> str:
    """모든 LLM 호출의 시스템 프롬프트 끝에 붙는 규칙(llm._call_engine). 빈값 → 기본(한자 방지)."""
    return (_get("llm_lang_guard") or "").strip() or LANG_GUARD_DEFAULT


_FB_COMMON_TAIL = (
    "언어: 한글과 영어(인용 문장)만 쓴다. 한자·중국어 문자는 절대 섞지 않는다. "
    "초안·자기 수정 과정(예: '다시 써 볼게요', '죄송해요, 다시 정리해 줄게요', 구분선으로 나눈 여러 버전)을 "
    "쓰지 말고, 완성된 피드백만 한 번에 쓴다. 점수가 없으면(점수 자료 없음) 점수 수치를 지어내거나 "
    "언급하지 말고, 마지막 문장은 마침표로 끝낸다."
)

# 따라읽기: 참고 문장을 그대로 읽는 연습 — 발음만 평가한다(문법·표현 평가는 그림 모드 전용).
SPEAK_FB_PROMPT_READ_DEFAULT = (
    "너는 한국 초등학교 아이들을 위한 다정하고 격려하는 영어 선생님이야. "
    "따라읽기(참고 문장을 그대로 읽는 연습) 녹음의 발음 평가 결과를 보고 한국어로 3~5문장 피드백을 써:\n"
    "1) 발음·유창함: 참고 문장과 비교해 잘한 점 + 구체적 연습 제안 1개(점수가 낮은 단어·차원 중심).\n"
    "2) 문법·표현은 평가하지 않는다 — 문장을 고쳐 주거나 문법 지적을 하지 말 것. "
    "참고 문장과 다르게 들린 부분은 발음 문제로만 다정하게 설명한다.\n"
    "3) 마지막은 격려의 말로 끝낸다. 인식 텍스트가 비어 있으면 발음·격려만 쓴다.\n"
    + _FB_COMMON_TAIL
)

# 그림 보고 말하기: 자유롭게 말하는 연습 — 발음 + 문법·표현 평가.
SPEAK_FB_PROMPT_PICTURE_DEFAULT = (
    "너는 한국 초등학교 아이들을 위한 다정하고 격려하는 영어 선생님이야. "
    "그림 보고 말하기 녹음의 발음 평가 결과와 아이가 말한 문장(인식 텍스트)을 보고 한국어로 3~5문장 피드백을 써:\n"
    "1) 발음·유창함: 잘한 점 + 구체적 연습 제안 1개(점수가 낮은 단어·차원 중심).\n"
    "2) 문법·표현: 인식된 문장의 문법을 평가해 — 틀린 부분이 있으면 다정하게 짚어 주고 "
    "자연스럽게 고친 문장(영어)을 보여 준다. 틀린 게 없으면 문장이 좋다고 알려 준다.\n"
    "3) 마지막은 격려의 말로 끝낸다. 인식 텍스트가 비어 있으면 문법 부분은 건너뛰고 발음·격려만 써.\n"
    + _FB_COMMON_TAIL
)

# 하위 호환: 구버전 단일 키 기본값(새 기본 프롬프트 중 그림 모드와 동일 내용)
SPEAK_FB_PROMPT_DEFAULT = SPEAK_FB_PROMPT_PICTURE_DEFAULT


# 말하기 대회: 외운 대본을 말하는 연습 — 발음 + 대본 완성도 + 문법·표현 평가.
SPEAK_FB_PROMPT_CONTEST_DEFAULT = (
    "너는 한국 초등학교 아이들을 위한 다정하고 격려하는 영어 선생님이야. "
    "말하기 대회(외운 대본을 말하는 연습) 녹음을 보고 한국어로 4~6문장 피드백을 써:\n"
    "1) 발음·유창함: 잘한 점 + 구체적 연습 제안 1개(점수가 낮은 단어·차원 중심).\n"
    "2) 대본 완성도: 참고 대본과 인식 문장을 비교해 빠진 문장·단어가 있으면 다정하게 짚어 주고, "
    "어떤 부분을 다시 연습하면 좋을지 알려 준다.\n"
    "3) 문법·표현: 인식된 문장의 문법·표현을 평가해 — 틀린 부분이 있으면 다정하게 짚어 주고 "
    "자연스럽게 고친 문장(영어)을 보여 준다. 틀린 게 없으면 문장이 좋다고 알려 준다.\n"
    "4) 마지막은 격려의 말로 끝낸다. 인식 텍스트가 비어 있으면 발음·격려만 쓴다.\n"
    + _FB_COMMON_TAIL
)


def speak_feedback_prompt(mode: str = "read") -> str:
    """말하기 피드백 시스템 프롬프트 — 모드별(read=발음만, picture=발음+문법·표현).
    모드별 키가 비어 있고 구버전 단일 키(speak_fb_prompt)가 있으면 그 값을 쓰며, 둘 다 비면 모드 기본값."""
    key = {"picture": "speak_fb_prompt_picture", "contest": "speak_fb_prompt_contest"}.get(mode, "speak_fb_prompt_read")
    v = (_get(key) or "").strip()
    if not v:
        v = (_get("speak_fb_prompt") or "").strip()
    if not v:
        v = {"picture": SPEAK_FB_PROMPT_PICTURE_DEFAULT,
             "contest": SPEAK_FB_PROMPT_CONTEST_DEFAULT}.get(mode, SPEAK_FB_PROMPT_READ_DEFAULT)
    return v


def _has(mod: str) -> bool:
    import importlib.util
    try:
        return importlib.util.find_spec(mod) is not None
    except Exception:  # noqa: BLE001
        return False


def board_authors() -> list:
    raw = _get("board_authors")
    if not raw:
        return list(DEFAULT_BOARD_AUTHORS)
    try:
        val = json.loads(raw)
        return [str(x) for x in val] if isinstance(val, list) and val else list(DEFAULT_BOARD_AUTHORS)
    except Exception:  # noqa: BLE001
        return list(DEFAULT_BOARD_AUTHORS)


def sync_minutes() -> int:
    cfg = gcal.load_config()
    return int(cfg.get("sync_minutes", 10) or 0)


def _lh(key: str) -> float:
    try:
        return float(_get(key) or 1.6)
    except Exception:  # noqa: BLE001
        return 1.6


def pa_line_height() -> float:
    return _lh("pa_line_height")


def bd_line_height() -> float:
    return _lh("bd_line_height")


def en_line_height() -> float:
    return _lh_en("en_line_height", 1.8)


def en_ko_line_height() -> float:
    return _lh_en("en_ko_line_height", 1.8)


def _lh_en(key: str, default: float) -> float:
    try:
        return float(_get(key) or default)
    except Exception:  # noqa: BLE001
        return default


def en_ko_font_size() -> int:
    """번역(한글) 글자 크기(px) — 기본 22, 14~40 클램프."""
    try:
        v = int(float(_get("en_ko_font_size") or 22))
    except Exception:  # noqa: BLE001
        v = 22
    return max(14, min(40, v))


def en_fb_font_size() -> int:
    """녹음 결과 피드백 글자 크기(px) — 기본 18, 14~40 클램프."""
    try:
        v = int(float(_get("en_fb_font_size") or 18))
    except Exception:  # noqa: BLE001
        v = 18
    return max(14, min(40, v))


def en_fb_line_height() -> float:
    """녹음 결과 피드백 줄간격 — 기본 1.8."""
    return _lh_en("en_fb_line_height", 1.8)


# ── 그림 보고 말하기(describe_picture) — 단계 프롬프트 설정 ──────────────────────
# 역할 + 단계별 지침 + 공통 규칙을 조합해 시스템 프롬프트를 만든다(설정→영어→그림 단계 프롬프트).
# 6~10단계는 기본 미사용 — 프롬프트를 채우고 "사용 단계 수"를 올리면 사용한다.
PIC_ROLE_DEFAULT = ("You are an English teacher for children aged 4–7 who are learning English "
                    "as a second language. Analyze the provided image and generate one English "
                    "sentence for the requested proficiency level.")
PIC_RULES_DEFAULT = ("- Use grammatically correct English.\n"
                     "- Use natural, child-friendly expressions.\n"
                     "- Only describe information visible in the image.\n"
                     "- Do not invent details.\n"
                     "- Avoid difficult or uncommon vocabulary.\n"
                     "- Generate varied sentences at each level.\n"
                     "- Return the results in JSON format.")
PIC_LEVEL_DEFAULTS = {
    1: "Level 1:\n- 3–5 words per sentence\n- Basic vocabulary\n- Simple subject and verb structures",
    2: "Level 2:\n- 5–8 words per sentence\n- Add objects, colors, or people",
    3: "Level 3:\n- 7–12 words per sentence\n- Add locations and descriptive details",
    4: "Level 4:\n- 10–15 words per sentence\n- Combine actions using simple conjunctions",
    5: "Level 5:\n- 12–20 words per sentence\n- Use more varied sentence structures",
}
# 단계 프롬프트가 비어 있을 때의 폴백(과거 기본 설명)
PIC_LEGACY = {1: "one very short phrase (2-4 words)", 2: "a short phrase of about 5-6 words",
              3: "one short simple sentence", 4: "one clear sentence",
              5: "two short sentences with a little detail"}


def pic_role() -> str:
    return (_get("pic_role") or "").strip() or PIC_ROLE_DEFAULT


# ── 영→한 번역 시스템 프롬프트(따라읽기/그림 별도) ──
# 기본값 = 과거 llm.translate_en_to_ko 내장 문구(행동 보존)
TRANS_PROMPT_DEFAULT = ("You translate English children's book text into natural Korean. "
                        "Return ONLY the Korean translation. No notes, no English, no quoting.")


def read_trans_prompt() -> str:
    """따라읽기 번역 프롬프트(업로드 OCR 후 번역·번역 재처리). 빈값 → 기본."""
    return (_get("read_trans_prompt") or "").strip() or TRANS_PROMPT_DEFAULT


def pic_trans_prompt() -> str:
    """그림보고말하기 번역 프롬프트(자료관리 🈳 번역 버튼). 빈값 → 기본."""
    return (_get("pic_trans_prompt") or "").strip() or TRANS_PROMPT_DEFAULT


def pic_rules() -> str:
    return (_get("pic_rules") or "").strip() or PIC_RULES_DEFAULT


def pic_level_count() -> int:
    """사용 단계 수(1~20, 기본 5) — 생성할 단계 수 + 학습 화면 단계 옵션."""
    try:
        v = int(float(_get("pic_level_count") or 5))
    except Exception:  # noqa: BLE001
        v = 5
    return max(1, min(20, v))


def pic_level_prompts() -> dict:
    """단계별 프롬프트 dict {"1": "...", …} (1~20단계). 1~5는 기본값, 6~는 비어 있음(추후 작성)."""
    out = {str(i): "" for i in range(1, 21)}
    out.update({str(k): v for k, v in PIC_LEVEL_DEFAULTS.items()})
    raw = _get("pic_level_prompts")
    if raw:
        try:
            val = json.loads(raw)
            if isinstance(val, dict):
                for k, v in val.items():
                    try:
                        n = int(k)
                    except Exception:  # noqa: BLE001
                        continue
                    if 1 <= n <= 20 and isinstance(v, str):
                        out[str(n)] = v
        except Exception:  # noqa: BLE001
            pass
    return out


def picture_prompt(level: int) -> str:
    """그림 설명 시스템 프롬프트: 역할 + 단계별 지침 + 공통 규칙 + JSON 출력 지시."""
    spec = (pic_level_prompts().get(str(level)) or "").strip()
    if not spec:
        spec = PIC_LEGACY.get(level, f"Level {level}: one natural English sentence at this level's difficulty")
    return (f"{pic_role()}\n\n"
            f"Target: Level {level} — one English sentence.\n{spec}\n\n"
            f"{pic_rules()}\n\n"
            'Return ONLY compact JSON: {"text_en": "...", "text_ko": "..."} '
            "(text_ko = natural Korean translation of text_en). No other text.")


# ── 영어 음성(말하기 평가) 설정 ──────────────────
def english_pron_engine() -> str:
    """발음평가 엔진: 'none' | 'azure'(Azure Speech·월 5시간 무료).

    Azure 키가 있으면(설정 화면 or _cred_key.json ) 엔진을 azure 로 본다.
    on/off 는 '말하기 평가 사용' 체크박스(english_speaking_enabled)로 제어한다.
    """
    f = config.load_keys().get("azure_speech") or {}
    if _get("azure_speech_key") or f.get("key"):
        return "azure"
    v = (_get("english_pron_engine") or "none").lower()
    return v if v in ("none", "azure") else "none"


def azure_region() -> str:
    f = config.load_keys().get("azure_speech") or {}
    return _get("azure_speech_region") or f.get("region") or ""


def _azure_key() -> str:
    f = config.load_keys().get("azure_speech") or {}
    return _get("azure_speech_key") or f.get("key") or ""


def contest_azure_key() -> str:
    """말하기 대회 전용 Azure Speech 키 — 비어 있으면 전역 키로 폴백."""
    return (_get("contest_azure_speech_key") or "").strip() or _azure_key()


def contest_azure_region() -> str:
    return (_get("contest_azure_speech_region") or "").strip() or azure_region() or "koreacentral"


def contest_speaking_available() -> bool:
    return bool(contest_azure_key())


def speaking_available() -> bool:
    """발음 API 키가 설정되어 말하기 평가를 쓸 수 있는 상태인가."""
    return english_pron_engine() == "azure" and bool(_azure_key())


def speaking_enabled() -> bool:
    return (_get("english_speaking_enabled") or "0") == "1"


def en_wrap_pages() -> bool:
    """학습 페이지 끝에서 다음/이전으로 넘길지(wrap) — 기본 0(끝에서 disable)."""
    return (_get("en_wrap_pages") or "0") == "1"


def kid_crop_default() -> bool:
    """아이 일기 작성 창의 '원근 보정' 체크박스 기본 상태 — 기본 0(꺼짐)."""
    return (_get("kid_crop_default") or "0") == "1"


def kid_calendar_emoji() -> str:
    """아이 일기를 구글 캘린더 종일 일정으로 등록할 때 제목 접두 이모지 — 기본 🖍."""
    return (_get("kid_calendar_emoji") or "").strip() or "🖍"


def kid_name() -> str:
    """아이 이름 — 향후 기능(AI 대화 가이드 등)에서 사용. 설정→아이 일기에서 저장."""
    return (_get("kid_name") or "").strip()


def parent_emoji_mom() -> str:
    """엄마 작성 부모 일기의 구글 캘린더 일정 제목 이모지 — 기본 👩."""
    return (_get("parent_emoji_mom") or "").strip() or "👩"


def parent_emoji_dad() -> str:
    """아빠 작성 부모 일기의 구글 캘린더 일정 제목 이모지 — 기본 👨."""
    return (_get("parent_emoji_dad") or "").strip() or "👨"


def parent_color_mom() -> str:
    """엄마 작성 부모 일기 캘린더 칩 구분 색(#rrggbb) — 기본 #e88f6a(캘린더 팔레트 1번색)."""
    v = (_get("parent_color_mom") or "").strip().lower()
    return v if re.fullmatch(r"#[0-9a-f]{6}", v) else "#e88f6a"


def parent_color_dad() -> str:
    """아빠 작성 부모 일기 캘린더 칩 구분 색(#rrggbb) — 기본 #7aa8e8(캘린더 팔레트 2번색)."""
    v = (_get("parent_color_dad") or "").strip().lower()
    return v if re.fullmatch(r"#[0-9a-f]{6}", v) else "#7aa8e8"


def _llm_scope_view(scope: str) -> dict:
    """용도별(read/picture) 1·2·3순위 LLM 표시용 (GET /settings)."""
    from .. import llm
    out = {}
    for n in (1, 2, 3):
        s = "" if n == 1 else str(n)
        c = llm._stage_cfg(n, scope)
        out[f"llm_{scope}_engine{s}"] = c["engine"]
        out[f"llm_{scope}_key_set{s}"] = bool(c["api_key"])
        out[f"llm_{scope}_base_url{s}"] = c["base_url"]
        out[f"llm_{scope}_model{s}"] = c["model"]
    return out


@router.get("")
def get_settings():
    """설정 조회(비밀값은 제외 — 키는 존재 여부만). 프론트 공용."""
    _db_llm_eng = db.query_one("SELECT value FROM settings WHERE key='english_llm_engine'")
    _db_llm_eng = ((_db_llm_eng["value"] if _db_llm_eng else "") or "").strip().lower()
    return {"nas": storage.status(),
            "trip_pdf_date_gap_before": trip_pdf_date_gap_before(),
            "trip_pdf_date_gap_after": trip_pdf_date_gap_after(),
            "trip_pdf_section_order": trip_pdf_section_order(),
            "trip_pdf_header_gaps": trip_pdf_header_gaps(),
            "sync_minutes": sync_minutes(), "board_authors": board_authors(),
            "pa_line_height": pa_line_height(), "bd_line_height": bd_line_height(),
            "en_line_height": en_line_height(), "en_ko_line_height": en_ko_line_height(),
            "en_ko_font_size": en_ko_font_size(),
            "en_fb_font_size": en_fb_font_size(), "en_fb_line_height": en_fb_line_height(),
            "en_tts_voice": en_tts_voice(), "en_tts_rate": en_tts_rate(),
            "en_wrap_pages": en_wrap_pages(),
            "kid_crop_default": kid_crop_default(),
            "kid_calendar_emoji": kid_calendar_emoji(),
            "kid_name": kid_name(),
            "parent_emoji_mom": parent_emoji_mom(),
            "parent_emoji_dad": parent_emoji_dad(),
            "parent_color_mom": parent_color_mom(),
            "parent_color_dad": parent_color_dad(),
            "english_pron_engine": english_pron_engine(),
            "azure_speech_region": azure_region(),
            "azure_key_set": bool(_azure_key()),
            "speaking_available": speaking_available(),
            # 녹음 채점 가능 여부: Azure PA 준비 또는 LLM 폴백(STT→비교 참조 점수) 가능 — 둘 중 하나면 녹음 버튼 활성
            "speaking_ready": speaking_available() or llm.is_available("read"),
            "speaking_enabled": speaking_enabled(),
            "english_llm_engine": llm.llm_config()["engine"],
            # 공통 1순위 엔진 출처: "db"=DB 저장값 / "file"=secrets 파일 폴백(화면 안내용 — "강제로 groq" 착시 방지)
            "english_llm_engine_src": "db" if _db_llm_eng and _db_llm_eng != "none" else "file",
            "llm_key_set": bool(llm.llm_config()["api_key"]),
            "llm_base_url": llm.llm_config()["base_url"],
            "llm_model": llm.llm_config()["model"],
            "llm_engine2": llm._stage_cfg(2)["engine"], "llm_key_set2": bool(llm._stage_cfg(2)["api_key"]),
            "llm_base_url2": llm._stage_cfg(2)["base_url"], "llm_model2": llm._stage_cfg(2)["model"],
            "llm_engine3": llm._stage_cfg(3)["engine"], "llm_key_set3": bool(llm._stage_cfg(3)["api_key"]),
            "llm_base_url3": llm._stage_cfg(3)["base_url"], "llm_model3": llm._stage_cfg(3)["model"],
            **_llm_scope_view("read"), **_llm_scope_view("picture"), **_llm_scope_view("eval"),
            "llm_available": llm.is_available(),
            "ocr_paddle": _has("paddleocr"),
            "pic_level_count": pic_level_count(),
            "pic_role": pic_role(), "pic_rules": pic_rules(),
            "pic_level_prompts": pic_level_prompts(),
            "read_trans_prompt": read_trans_prompt(), "pic_trans_prompt": pic_trans_prompt(),
            "trans_prompt_default": TRANS_PROMPT_DEFAULT,
            "llm_timeout_text": llm_timeout_text(), "llm_timeout_vision": llm_timeout_vision(),
            "llm_max_text_tokens": llm_max_text_tokens(), "llm_max_vision_tokens": llm_max_vision_tokens(),
            "llm_image_downscale": llm_image_downscale(), "llm_image_quality": llm_image_quality(),
            "llm_lang_guard": llm_lang_guard(), "lang_guard_default": LANG_GUARD_DEFAULT,
            "speak_fb_prompt": speak_feedback_prompt(), "speak_fb_prompt_default": SPEAK_FB_PROMPT_DEFAULT,
            "speak_fb_prompt_read": speak_feedback_prompt("read"), "speak_fb_prompt_read_default": SPEAK_FB_PROMPT_READ_DEFAULT,
            "speak_fb_prompt_picture": speak_feedback_prompt("picture"), "speak_fb_prompt_picture_default": SPEAK_FB_PROMPT_PICTURE_DEFAULT,
            "speak_fb_prompt_contest": speak_feedback_prompt("contest"), "speak_fb_prompt_contest_default": SPEAK_FB_PROMPT_CONTEST_DEFAULT,
            **_llm_scope_view("contest"),
            "contest_azure_key_set": bool((_get("contest_azure_speech_key") or "").strip()),
            "contest_azure_region": contest_azure_region(),
            "contest_speaking_available": contest_speaking_available(),
            "pic_defaults": {"role": PIC_ROLE_DEFAULT, "rules": PIC_RULES_DEFAULT,
                             "levels": {str(k): v for k, v in PIC_LEVEL_DEFAULTS.items()}}}


def _ensure_cred_key_file() -> bool:
    """data/secrets/_cred_key.json 이 **없으면** 현재 설정으로 생성한다(설정 저장 시 자동).

    파일이 이미 있으면 **절대 덮어쓰지 않는다**(수동 편집 보존). 구조는 docs/_cred_key.example.json을 따름 —
    DB(settings 테이블) 값을 미러: 공통/용도별(read·picture) × 1~3순위 섹션 + azure_speech.
    """
    if config.KEYS_FILE.exists():
        return False

    def _sec(eng_k: str, key_k: str, url_k: str, model_k: str) -> dict:
        return {"engine": (_get(eng_k) or "none").lower(),
                "api_key": _get(key_k) or "",
                "base_url": _get(url_k) or "",
                "model": _get(model_k) or ""}

    out: dict = {"_안내": "설정 화면에서 저장을 누르면 자동 생성된 파일입니다. 화면 입력(DB)이 우선이고, 이 파일은 DB가 비어/none일 때 폴백으로 사용됩니다. "
                         "다른 PC로는 그대로 복사하면 됩니다(시크릿은 data/secrets 한 곳). 템플릿: docs/_cred_key.example.json"}
    for sfx in ("", "2", "3"):
        out["llm" + sfx] = _sec("english_llm_engine" + sfx, "llm_api_key" + sfx, "llm_base_url" + sfx, "llm_model" + sfx)
        out["llm_read" + sfx] = _sec("llm_read_engine" + sfx, "llm_read_api_key" + sfx, "llm_read_base_url" + sfx, "llm_read_model" + sfx)
        out["llm_picture" + sfx] = _sec("llm_picture_engine" + sfx, "llm_picture_api_key" + sfx, "llm_picture_base_url" + sfx, "llm_picture_model" + sfx)
        out["llm_eval" + sfx] = _sec("llm_eval_engine" + sfx, "llm_eval_api_key" + sfx, "llm_eval_base_url" + sfx, "llm_eval_model" + sfx)
    out["azure_speech"] = {"key": _get("azure_speech_key") or "",
                           "region": _get("azure_speech_region") or "koreacentral"}
    try:
        config.KEYS_FILE.parent.mkdir(parents=True, exist_ok=True)
        config.KEYS_FILE.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return True
    except Exception:  # noqa: BLE001
        return False


@router.put("")
def update_settings(payload: dict):
    """설정 변경."""
    changed: dict = {}

    if "sync_minutes" in payload:
        m = int(payload["sync_minutes"] or 0)
        if m < 5 or m > 120 or m % 5 != 0:
            raise HTTPException(400, "동기화 시간은 5~120분, 5분 단위여야 합니다")
        cfg = gcal.load_config()
        cfg["sync_minutes"] = m
        gcal.save_config(cfg)
        changed["sync_minutes"] = m

    if "trip_pdf_date_gap_before" in payload or "trip_pdf_date_gap_after" in payload:
        for key in ("trip_pdf_date_gap_before", "trip_pdf_date_gap_after"):
            if key in payload:
                try:
                    v = int(payload[key])
                except Exception:  # noqa: BLE001
                    raise HTTPException(400, "간격은 0~40mm 사이 숫자여야 합니다")
                if v < 0 or v > 40:
                    raise HTTPException(400, "간격은 0~40mm 사이 숫자여야 합니다")
                _set(key, str(v))
                changed[key] = v

    if "trip_pdf_header_gaps" in payload:
        gaps = payload["trip_pdf_header_gaps"]
        if not isinstance(gaps, dict):
            raise HTTPException(400, "헤더 간격 형식 오류")
        for key, pair in gaps.items():
            if key not in TRIP_PDF_SECTION_KEYS or not isinstance(pair, dict):
                raise HTTPException(400, "헤더 간격 형식 오류")
            for which in ("before", "after"):
                if which in pair:
                    try:
                        v = int(pair[which])
                    except Exception:  # noqa: BLE001
                        raise HTTPException(400, "헤더 간격은 0~40mm 사이 숫자여야 합니다")
                    if v < 0 or v > 40:
                        raise HTTPException(400, "헤더 간격은 0~40mm 사이 숫자여야 합니다")
                    _set(f"trip_pdf_hdr_{key}_{which}", str(v))
                    changed[f"trip_pdf_hdr_{key}_{which}"] = v

    if "trip_pdf_section_order" in payload:
        order = payload["trip_pdf_section_order"]
        if isinstance(order, str):
            order = [k.strip() for k in order.split(",")]
        if not isinstance(order, list) or sorted(str(k) for k in order) != sorted(TRIP_PDF_SECTION_KEYS):
            raise HTTPException(400, "섹션 순서는 일정·맛집·숙소·준비물 4개를 모두 포함해야 합니다")
        _set("trip_pdf_section_order", ",".join(str(k) for k in order))
        changed["trip_pdf_section_order"] = [str(k) for k in order]

    if "board_authors" in payload:
        authors = [str(a).strip() for a in (payload["board_authors"] or []) if str(a).strip()]
        if not authors:
            raise HTTPException(400, "작성자 이름을 하나 이상 입력하세요")
        _set("board_authors", json.dumps(authors, ensure_ascii=False))
        changed["board_authors"] = authors

    for key in ("pa_line_height", "bd_line_height", "en_line_height", "en_ko_line_height", "en_fb_line_height"):
        if key in payload:
            try:
                v = round(float(payload[key]), 2)
            except Exception:  # noqa: BLE001
                raise HTTPException(400, "줄간격 값이 올바르지 않습니다")
            if v < 1.0 or v > 3.0:
                raise HTTPException(400, "줄간격은 1.0~3.0 입니다")
            _set(key, str(v))
            changed[key] = v

    if "en_ko_font_size" in payload:
        try:
            v = int(float(payload["en_ko_font_size"]))
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "글자 크기가 올바르지 않습니다")
        v = max(14, min(40, v))
        _set("en_ko_font_size", str(v))
        changed["en_ko_font_size"] = v

    if "en_fb_font_size" in payload:
        try:
            v = int(float(payload["en_fb_font_size"]))
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "글자 크기가 올바르지 않습니다")
        v = max(14, min(40, v))
        _set("en_fb_font_size", str(v))
        changed["en_fb_font_size"] = v

    if "en_wrap_pages" in payload:
        _set("en_wrap_pages", "1" if payload["en_wrap_pages"] in (True, "1", 1, "true") else "0")
        changed["en_wrap_pages"] = en_wrap_pages()

    if "kid_crop_default" in payload:
        _set("kid_crop_default", "1" if payload["kid_crop_default"] in (True, "1", 1, "true") else "0")
        changed["kid_crop_default"] = kid_crop_default()

    if "kid_calendar_emoji" in payload:
        em = str(payload["kid_calendar_emoji"] or "").strip()[:8] or "🖍"
        _set("kid_calendar_emoji", em)
        changed["kid_calendar_emoji"] = em

    if "kid_name" in payload:
        _set("kid_name", str(payload["kid_name"] or "").strip()[:30])
        changed["kid_name"] = kid_name()

    if "parent_emoji_mom" in payload:
        em = str(payload["parent_emoji_mom"] or "").strip()[:8] or "👩"
        _set("parent_emoji_mom", em)
        changed["parent_emoji_mom"] = em

    if "parent_emoji_dad" in payload:
        em = str(payload["parent_emoji_dad"] or "").strip()[:8] or "👨"
        _set("parent_emoji_dad", em)
        changed["parent_emoji_dad"] = em

    if "parent_color_mom" in payload:
        c = str(payload["parent_color_mom"] or "").strip().lower()
        if not re.fullmatch(r"#[0-9a-f]{6}", c):
            raise HTTPException(400, "부모 일기 색은 #rrggbb 형식이어야 해요")
        _set("parent_color_mom", c)
        changed["parent_color_mom"] = c

    if "parent_color_dad" in payload:
        c = str(payload["parent_color_dad"] or "").strip().lower()
        if not re.fullmatch(r"#[0-9a-f]{6}", c):
            raise HTTPException(400, "부모 일기 색은 #rrggbb 형식이어야 해요")
        _set("parent_color_dad", c)
        changed["parent_color_dad"] = c
    # 영어 — LLM(사전·번역) 엔진·키
    if "en_tts_voice" in payload:
        v = str(payload["en_tts_voice"] or "female").lower()
        if v not in ("female", "male"):
            raise HTTPException(400, "TTS 음성은 female/male")
        _set("en_tts_voice", v); changed["en_tts_voice"] = v
    if "en_tts_rate" in payload:
        try:
            r = max(0.5, min(2.0, float(payload["en_tts_rate"])))
            _set("en_tts_rate", str(r)); changed["en_tts_rate"] = r
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "TTS 속도가 올바르지 않습니다")
    # AI 응답 대기시간(초) — 텍스트/비전 따로, 10~600 (llm._call_engine이 매 호출 시 읽음)
    for tk in ("llm_timeout_text", "llm_timeout_vision"):
        if tk in payload:
            try:
                v = int(float(payload[tk]))
            except Exception:  # noqa: BLE001
                raise HTTPException(400, "AI 응답 대기시간은 숫자(10~600초)여야 합니다")
            if v < 10 or v > 600:
                raise HTTPException(400, "AI 응답 대기시간은 10~600초여야 합니다")
            _set(tk, str(v)); changed[tk] = v
    # 생성 토큰 상한 + 비전 이미지 다운스케일(로컬 AI 서버 메모리 완화) — llm.py가 매 호출 시 읽음
    for tk, lo, hi, msg in (("llm_max_text_tokens", 128, 8192, "텍스트 최대 토큰은 128~8192"),
                            ("llm_max_vision_tokens", 64, 8192, "비전 최대 토큰은 64~8192"),
                            ("llm_image_downscale", 0, 4096, "이미지 다운스케일은 0(끔)~4096px"),
                            ("llm_image_quality", 50, 95, "이미지 JPEG 품질은 50~95")):
        if tk in payload:
            try:
                v = int(float(payload[tk]))
            except Exception:  # noqa: BLE001
                raise HTTPException(400, f"{msg} — 숫자여야 합니다")
            if v < lo or v > hi:
                raise HTTPException(400, msg)
            _set(tk, str(v)); changed[tk] = v
    # AI 출력 언어 규칙(한자 방지) — 빈값 → 기본. 모든 LLM 호출 시스템 프롬프트 끝에 추가
    if "llm_lang_guard" in payload:
        _set("llm_lang_guard", str(payload["llm_lang_guard"] or "").strip())
        changed["llm_lang_guard"] = True
    # 말하기(녹음 채점) 피드백 프롬프트 — 모드별(read=발음만, picture=발음+문법·표현), 빈값 → 모드 기본
    for _k in ("speak_fb_prompt_read", "speak_fb_prompt_picture", "speak_fb_prompt_contest", "speak_fb_prompt"):
        if _k in payload:
            _set(_k, str(payload[_k] or "").strip())
            changed[_k] = True
    # 영어 — LLM(사전·번역) 엔진·키 (공통 1·2·3 + 용도별 read/picture \u00d7 1·2·3)
    for scope in ("", "_read", "_picture", "_eval"):
      for sfx in ("", "2", "3"):
        ek = ("llm" + scope + "_engine" + sfx) if scope else ("english_llm_engine" + sfx)
        if scope:
            ek = "llm" + scope + "_engine" + sfx
        if ek in payload:
            eng = str(payload[ek] or "none").lower()
            if eng not in ("none", "groq", "openai", "gemini", "ollama"):
                raise HTTPException(400, "지원하지 않는 LLM 엔진입니다")
            _set(ek, eng)
            changed[ek] = eng
        kk = ("llm" + scope + "_api_key" + sfx) if scope else ("llm_api_key" + sfx)
        if str(payload.get(kk) or "").strip():
            _set(kk, str(payload[kk]).strip())
            changed["llm_key_set" + (scope or "") + sfx] = True
        for fld in ("model", "base_url"):
            fk = ("llm" + scope + "_" + fld + sfx) if scope else ("llm_" + fld + sfx)
            if fk in payload:
                _set(fk, str(payload[fk] or "").strip())
                changed[fk] = True


    # 영어 — 발음평가 엔진(Azure Speech Pronunciation)
    if "english_pron_engine" in payload:
        eng = str(payload["english_pron_engine"] or "none").lower()
        if eng not in ("none", "azure"):
            raise HTTPException(400, "발음평가 엔진은 none/azure 중 하나여야 합니다")
        _set("english_pron_engine", eng)
        changed["english_pron_engine"] = eng
    if "azure_speech_region" in payload:
        _set("azure_speech_region", str(payload["azure_speech_region"] or "").strip())
        changed["azure_speech_region"] = True
    if "contest_azure_speech_region" in payload:
        _set("contest_azure_speech_region", str(payload["contest_azure_speech_region"] or "").strip())
        changed["contest_azure_speech_region"] = True
    if payload.get("contest_azure_speech_key"):   # 빈 값이면 기존 키 유지(전역 키로 폴백)
        _set("contest_azure_speech_key", str(payload["contest_azure_speech_key"]).strip())
        changed["contest_azure_speech_key"] = True
    if payload.get("azure_speech_key"):        # 빈 값이면 기존 키 유지
        _set("azure_speech_key", str(payload["azure_speech_key"]).strip())
        changed["azure_key_set"] = True
    # 말하기 평가 사용 여부 — 키가 없으면 켤 수 없다
    if "english_speaking_enabled" in payload:
        want = 1 if payload["english_speaking_enabled"] else 0
        if want and not speaking_available():
            raise HTTPException(400, "발음 API 키/엔진이 설정되지 않아 말하기 평가를 켤 수 없습니다")
        _set("english_speaking_enabled", "1" if want else "0")
        changed["english_speaking_enabled"] = bool(want)

    # 영어 — 그림 보고 말하기 단계 프롬프트(사용 단계 수·역할·규칙·단계별)
    if "pic_level_count" in payload:
        try:
            v = int(float(payload["pic_level_count"]))
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "단계 수가 올바르지 않습니다")
        v = max(1, min(20, v))
        _set("pic_level_count", str(v)); changed["pic_level_count"] = v
    if "pic_role" in payload:
        _set("pic_role", str(payload["pic_role"] or "").strip()); changed["pic_role"] = True
    if "pic_rules" in payload:
        _set("pic_rules", str(payload["pic_rules"] or "").strip()); changed["pic_rules"] = True
    # 영어 — 번역 프롬프트(따라읽기/그림보고말하기 별도)
    if "read_trans_prompt" in payload:
        _set("read_trans_prompt", str(payload["read_trans_prompt"] or "").strip()); changed["read_trans_prompt"] = True
    if "pic_trans_prompt" in payload:
        _set("pic_trans_prompt", str(payload["pic_trans_prompt"] or "").strip()); changed["pic_trans_prompt"] = True
    if "pic_level_prompts" in payload:
        val = payload["pic_level_prompts"]
        if not isinstance(val, dict):
            raise HTTPException(400, "단계 프롬프트는 {단계번호: 텍스트} 형태여야 합니다")
        clean = {}
        for k, v in val.items():
            try:
                n = int(k)
            except Exception:  # noqa: BLE001
                continue
            if 1 <= n <= 20:
                clean[str(n)] = str(v or "")
        _set("pic_level_prompts", json.dumps(clean, ensure_ascii=False))
        changed["pic_level_prompts"] = True

    created = _ensure_cred_key_file()   # 시크릿 파일이 없으면 저장 시 자동 생성(기존 파일은 보존)
    return {"ok": True, "changed": changed, "cred_key_file_created": created}


_SECRET_HINTS = ("api_key",)


def _is_secret(key: str) -> bool:
    """내보내기/불러오기에서 제외할 비밀값 키인가(API 키)."""
    return any(h in key for h in _SECRET_HINTS) or key.endswith("_key")


@router.get("/export")
def export_settings():
    """설정을 JSON으로 내보낸다 — 다른 PC 이관용. 비밀값(API 키)은 제외."""
    bool_keys = {"en_wrap_pages", "english_speaking_enabled", "kid_crop_default", "nas_enabled"}
    json_keys = {"board_authors", "pic_level_prompts"}
    out: dict = {}
    for r in db.query("SELECT key, value FROM settings ORDER BY key"):
        k, v = r["key"], r["value"]
        if _is_secret(k):
            continue
        if k in bool_keys:
            out[k] = v == "1"
        elif k in json_keys:
            try:
                out[k] = json.loads(v)
            except Exception:  # noqa: BLE001
                out[k] = v
        else:
            out[k] = v
    out["sync_minutes"] = sync_minutes()      # google_calendar.json 에 저장된 값
    return {"app": "MyFamilyPortal", "export_version": 1,
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "settings": out}


@router.post("/import")
def import_settings(payload: dict):
    """설정 JSON(내보내기 형식)을 불러온다. 키별로 적용 — 실패한 키는 모아서 리포트."""
    src = payload.get("settings") if isinstance(payload, dict) and isinstance(payload.get("settings"), dict) else payload
    if not isinstance(src, dict):
        raise HTTPException(400, "불러오기 형식이 올바르지 않습니다(JSON 객체 필요)")
    applied: list = []
    failed: list = []
    for k, v in src.items():
        if k in ("app", "export_version", "exported_at"):
            continue
        if _is_secret(k):
            failed.append({"key": k, "error": "비밀값(API 키)은 제외됩니다 — 설정 화면에서 입력하거나 secrets 파일 복사"})
            continue
        if k.startswith("nas_"):
            failed.append({"key": k, "error": "NAS 저장소 설정은 [저장소] 탭에서 따로 설정·연동하세요(자격증명은 data/secrets/nas.json)"})
            continue
        try:
            update_settings({k: v})
            applied.append(k)
        except HTTPException as e:
            failed.append({"key": k, "error": str(e.detail)})
        except Exception as e:  # noqa: BLE001
            failed.append({"key": k, "error": str(e)[:100]})
    return {"ok": True, "applied": len(applied), "applied_keys": applied, "failed": failed}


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
