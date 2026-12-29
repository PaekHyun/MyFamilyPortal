"""LLM 클라이언트 — 사전(단어장) 조회용. 설정에서 엔진·키를 읽는다.

- 지원: groq / openai (OpenAI 호환), gemini, ollama(로컬)
- 용도: 한글이면 한→영, 영어면 영→한(+짧은 영영) 사전형 결과를 JSON으로 받는다.
- 키는 settings 테이블에 저장(설정 화면 입력). 없으면 available=False.
"""
from __future__ import annotations

import base64
import json
import re

import httpx

from . import db

_KOR = re.compile(r"[가-힣]")

# LLM 호출 타임아웃(초) — 기본값. 설정(설정→영어→AI 응답 대기시간)에서 10~600초로 변경 가능
LLM_TEXT_TIMEOUT = 60     # 텍스트 호출(번역·설명 등)
LLM_VISION_TIMEOUT = 60   # 비전 호출(이미지 포함)


def _timeouts() -> tuple[int, int]:
    """(텍스트, 비전) 타임아웃 초 — 설정값 우선, 설정 모듈 오류 시 기본 상수."""
    try:
        from .modules import settings as _st   # settings→llm 최상위 상호-import 회피(함수 내부 import)
        return _st.llm_timeout_text(), _st.llm_timeout_vision()
    except Exception:  # noqa: BLE001
        return LLM_TEXT_TIMEOUT, LLM_VISION_TIMEOUT


def _lang_guard() -> str:
    """출력 언어 규칙(한자 방지) — 모든 호출의 시스템 프롬프트 끝에 추가. 설정→영어→AI 출력 언어 규칙."""
    try:
        from .modules import settings as _st
        return (_st.llm_lang_guard() or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def _get(key: str, default: str | None = None) -> str | None:
    row = db.query_one("SELECT value FROM settings WHERE key=?", (key,))
    return row["value"] if row else default


def llm_config() -> dict:
    """1순위 공통 설정(하위호환). 여러 단계·용도는 llm_stages(scope) 사용."""
    return _stage_cfg(1)


def _stage_cfg(n: int, scope: str = "common") -> dict:
    """n단계(1~3) LLM 설정.

    - scope='read'|'picture' 우선: DB `llm_{scope}_*`, 파일 `llm_{scope}`/`llm_{scope}2/3`.
      (용도별 engine이 none/빈값이면 아래 공통으로 폴백)
    - 공통(scope='common'): 기존 키(DB `llm_*`/`english_llm_engine`, 파일 `llm`/`llm2/3`).
    - 우선순위: 설정 화면(DB) > 파일. 단, DB 값이 'none'/빈값이면 파일을 사용한다.
    """
    from . import config
    f = config.load_keys()
    s = "" if n == 1 else str(n)
    if scope in ("read", "picture", "eval", "contest"):
        sec = f.get(f"llm_{scope}{s}") or {}
        dbeng = _get(f"llm_{scope}_engine{s}")
        eng = (dbeng if dbeng and dbeng.lower() != "none" else "") or sec.get("engine") or ""
        if eng and eng.lower() != "none":
            base = (_get(f"llm_{scope}_base_url{s}") or sec.get("base_url")
                    or sec.get("_ollama_base_url") or sec.get("_base_url") or "")
            return {"engine": eng.lower(),
                    "api_key": _get(f"llm_{scope}_api_key{s}") or sec.get("api_key") or "",
                    "base_url": base,
                    "model": _get(f"llm_{scope}_model{s}") or sec.get("model") or ""}
    # 공통(fallback)
    if n == 1:
        lf = f.get("llm") or {}
        dbeng = _get("english_llm_engine")
        eng = (dbeng if dbeng and dbeng.lower() != "none" else "") or lf.get("engine") or "none"
        base = _get("llm_base_url") or lf.get("base_url") or lf.get("_ollama_base_url") or lf.get("_base_url") or ""
        return {"engine": eng.lower(),
                "api_key": _get("llm_api_key") or lf.get("api_key") or "",
                "base_url": base, "model": _get("llm_model") or lf.get("model") or ""}
    lf = f.get("llm" + s) or {}
    dbeng = _get("english_llm_engine" + s)
    eng = (dbeng if dbeng and dbeng.lower() != "none" else "") or lf.get("engine") or "none"
    base = _get("llm_base_url" + s) or lf.get("base_url") or lf.get("_ollama_base_url") or lf.get("_base_url") or ""
    return {"engine": eng.lower(),
            "api_key": _get("llm_api_key" + s) or lf.get("api_key") or "",
            "base_url": base,
            "model": _get("llm_model" + s) or lf.get("model") or ""}


def _stage_usable(c: dict) -> bool:
    if c["engine"] in ("none", ""):
        return False
    if c["engine"] == "ollama":
        return True                     # 로컬은 키 불필요
    if c["base_url"]:
        return True                     # 자체/원격 서버(OpenAI 호환) — 키 없어도 허용
    return bool(c["api_key"])


# 직전 _call 에서 **실제로 사용된** 엔진·단계·base (호출자 로그용).
# llm_config()(공통 1순위)와 용도별 실제 사용 엔진이 다를 수 있어 로그 라벨로 쓰면 오해를 부른다 —
# 예: 공통=none + 따라읽기=자체서버면 "[translate] none OK"로 보였지만 실제론 자체서버로 번역된 것.
_last_call = {"engine": "", "stage": 0, "base": ""}


def llm_stages(scope: str = "common") -> list[dict]:
    """용도별(read/picture/eval/common) 사용 가능한 단계를 1→2→3 순서로 반환(폴백 체인)."""
    out = []
    for n in (1, 2, 3):
        c = _stage_cfg(n, scope)
        if _stage_usable(c):
            out.append(c)
    return out


def is_available(scope: str = "common") -> bool:
    return bool(llm_stages(scope))


def has_korean(text: str) -> bool:
    return bool(_KOR.search(text or ""))


def _prompt(term: str) -> tuple[str, str]:
    """(system, user). 한글(한→여러 영단어) / 영어(영→한). 사전형 JSON."""
    if has_korean(term):
        sys = ("You are a Korean→English dictionary for children. "
               "Given a Korean word, list up to 4 most common English words that express it. "
               "Reply ONLY compact JSON: {\"entries\":[{\"pos\":\"verb\",\"term_en\":\"ask\","
               "\"meaning_ko\":\"묻다, 요청하다\",\"definition_en\":\"say something in order to obtain an answer\","
               "\"example_en\":\"She asked me a question.\",\"example_ko\":\"그녀가 내게 질문을 했다.\"}]} "
               "If the Korean is a verb (e.g. -하다), include the base English verbs (ask, require, ...).")
    else:
        sys = ("You are an English→Korean dictionary for children. "
               "Given an English word, reply ONLY compact JSON: {\"entries\":[{\"pos\":\"noun\","
               "\"meaning_ko\":\"뜻\",\"definition_en\":\"short definition\","
               "\"example_en\":\"I ate an apple.\",\"example_ko\":\"나는 사과를 먹었다.\"}]}")
    return sys, f"word: {term}"


def _extract_json(text: str) -> dict:
    """LLM 응답에서 JSON만 뽑아 파싱. 빈 응답·비JSON이면 원문 일부를 담은 예외로 진단 가능하게 한다."""
    t = (text or "").strip()
    if not t:
        raise ValueError("LLM 응답이 비어 있음(content 없음 — finish_reason·reasoning_content를 서버 로그에서 확인)")
    t = re.sub(r"^```(json)?|```$", "", t).strip()
    i, j = t.find("{"), t.rfind("}")
    if i >= 0 and j > i:
        t = t[i:j + 1]
    try:
        return json.loads(t)
    except Exception as e:
        raise ValueError(f"JSON 파싱 실패: {e} | 원문: {text[:200]!r}") from e


def _image_limits() -> tuple[int, int]:
    """(다운스케일 최대 변 px, JPEG 품질) — 설정에서 매 호출 시 읽음. 최대 변 0 = 다운스케일 끔."""
    try:
        from .modules import settings as _st
        return _st.llm_image_downscale(), _st.llm_image_quality()
    except Exception:  # noqa: BLE001
        return 1280, 85


def _max_tokens(vision: bool) -> int:
    """생성(출력) 토큰 상한 — 설정에서. 비전/텍스트 따로. runaway generation 방지(2026-12-23)."""
    try:
        from .modules import settings as _st
        return _st.llm_max_vision_tokens() if vision else _st.llm_max_text_tokens()
    except Exception:  # noqa: BLE001
        return 512 if vision else 1024


def _data_uri(image_path: str) -> str | None:
    """로컬 이미지 파일 → data URI(base64). 없으면 None.

    다운스케일(설정→영어→이미지 다운스케일, 기본 최대 변 1280px)이 켜져 있으면 큰 이미지를
    줄여 JPEG로 재인코딩한다 — 비전 호출 페이로드와 AI 서버의 이미지 토큰/메모리를 크게 줄인다
    (2026-12-23, llama.cpp 서버 메모리 지속 증가 완화). 최대 변보다 작은 이미지는 원본 그대로.
    """
    try:
        import os
        p = str(image_path)
        if not p or not os.path.isfile(p):
            return None
        ext = os.path.splitext(p)[1].lower().lstrip(".") or "jpeg"
        raw = open(p, "rb").read()
        max_side, quality = _image_limits()
        if max_side and max_side > 0:
            try:
                import io
                from PIL import Image, ImageOps
                im = Image.open(io.BytesIO(raw))
                w, h = im.size
                if max(w, h) > max_side:
                    im = ImageOps.exif_transpose(im)   # EXIF 회전 적용(세로 사진·폰 사진)
                    scale = max_side / float(max(w, h))
                    im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))))
                    buf = io.BytesIO()
                    im.convert("RGB").save(buf, format="JPEG", quality=quality)
                    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
            except Exception:  # noqa: BLE001
                pass   # 다운스케일 실패(PIL 없음 등) → 원본 그대로 전송
        mime = "jpeg" if ext in ("jpg", "jpeg") else ("png" if ext == "png" else "webp" if ext == "webp" else "jpeg")
        return f"data:image/{mime};base64," + base64.b64encode(raw).decode("ascii")
    except Exception:  # noqa: BLE001
        return None


def _call_engine(c: dict, system: str, user: str, image_path: str | None = None, json_mode: bool = False) -> str:
    """단일 단계(설정 c)로 LLM 호출. image_path 가 있으면 비전(이미지 입력)으로 전송.
    json_mode=True면 OpenAI 호환 서버에 response_format=json_object 강제(그림 설명 JSON 전용).
    호출부가 처리한다: 설정 연결 테스트는 비전 실패 시 텍스트 ping으로 연결성을 재검증한다.
    """
    eng = c["engine"]
    model = c["model"]
    uri = _data_uri(image_path) if image_path else None
    t_text, t_vis = _timeouts()
    t = t_vis if uri else t_text
    max_tok = _max_tokens(bool(uri))   # 생성(출력) 상한 — runaway generation 방지(2026-12-23)
    guard = _lang_guard()
    if guard:
        system = f"{system}\n\n{guard}" if (system or "").strip() else guard
    try:
        with httpx.Client(timeout=t) as cli:
            if eng == "groq":
                base = "https://api.groq.com/openai/v1"
                model = model or "llama-3.3-70b-versatile"
            elif eng == "openai":
                base = c["base_url"] or "https://api.openai.com/v1"
                model = model or "gpt-4o-mini"
            if eng in ("groq", "openai"):
                headers = {"Content-Type": "application/json"}
                if c["api_key"]:
                    headers["Authorization"] = f"Bearer {c['api_key']}"
                if uri:
                    content = [{"type": "text", "text": system + "\n\n" + user},
                               {"type": "image_url", "image_url": {"url": uri}}]
                else:
                    content = system + "\n\n" + user
                payload = {"model": model, "temperature": 0.2, "max_tokens": max_tok,
                           "messages": ([{"role": "system", "content": system}] if uri else []) +
                                       [{"role": "user", "content": content}]}
                if json_mode:
                    payload["response_format"] = {"type": "json_object"}   # JSON 강제(그림 설명)
                r = cli.post(f"{base.rstrip('/')}/chat/completions", headers=headers, json=payload)
                if r.status_code == 400 and json_mode:
                    # 서버가 response_format 미지원(llama.cpp 구버전 등)이면 없이 1회 재시도
                    print(f"[llm] response_format 거부(400) → 없이 재시도 ({eng}/{model})")
                    payload.pop("response_format", None)
                    r = cli.post(f"{base.rstrip('/')}/chat/completions", headers=headers, json=payload)
                r.raise_for_status()
                try:
                    data = r.json()
                    choice = data["choices"][0]
                    msg = choice.get("message") or {}
                    content_out = msg.get("content")
                    if not content_out and msg.get("reasoning_content"):
                        # 추론 모델이 본문을 reasoning에만 둔 경우 — 비전 JSON은 본문 필수라 실패로 처리
                        print(f"[llm] content 비어 있음, reasoning_content만 있음 (finish_reason={choice.get('finish_reason')})")
                    return content_out or ""
                except Exception as e:  # noqa: BLE001
                    print(f"[llm] 응답 파싱 실패({eng}/{model}): {type(e).__name__} | 원문: {r.text[:300]!r}")
                    raise
            if eng == "gemini":
                model = model or "gemini-1.5-flash"
                parts = [{"text": system + "\n\n" + user}]
                if uri:
                    mime = uri.split(";")[0].split(":")[1]
                    parts.append({"inline_data": {"mime_type": mime, "data": uri.split(",")[1]}})
                r = cli.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                             params={"key": c["api_key"]},
                             json={"contents": [{"parts": parts}],
                                   "generationConfig": {"maxOutputTokens": max_tok,
                                                        **({"responseMimeType": "application/json"} if json_mode else {})}})
                r.raise_for_status()
                return r.json()["candidates"][0]["content"]["parts"][0]["text"]
            if eng == "ollama":
                base = c["base_url"] or "http://localhost:11434"
                model = model or "qwen2.5:7b"
                msg = {"role": "user", "content": user}
                if uri:
                    msg = {"role": "user", "content": user, "images": [uri.split(",")[1]]}
                r = cli.post(f"{base}/api/chat",
                             json={"model": model, "stream": False,
                                   **({"format": "json"} if json_mode else {}),
                                   "options": {"num_predict": max_tok},
                                   "messages": [{"role": "system", "content": system}, msg]})
                r.raise_for_status()
                return r.json()["message"]["content"]
    except httpx.TimeoutException as e:
        # 타임아웃 오류에 실제 적용된 초를 포함(2026-12-22) — 설정(설정→영어→AI 응답 대기시간)이
        # 반영된 것인지 화면·로그에서 바로 알 수 있다. TimeoutException은 Connect/Read/Write/Pool 모두 커버.
        raise RuntimeError(f"LLM 응답 대기시간 초과({t}초) — 설정→영어→'AI 응답 대기시간'(10~600초)에서 조정") from e
    raise RuntimeError("지원하지 않는 LLM 엔진")


def _call(system: str, user: str, scope: str = "common", image_path: str | None = None, json_mode: bool = False) -> str:
    """사용 가능한 단계를 1→2→3 순서로 시도. 모두 실패하면 마지막 예외를 올린다.

    scope='read'(따라읽기·번역) / 'picture'(그림 설명) — 용도별 설정, 없으면 공통 폴백.
    image_path 가 있으면 비전 모델에 이미지를 함께 전송(비전 미지원이면 무시).
    """
    stages = llm_stages(scope)
    if not stages:
        stages = llm_stages("common")
    if not stages:
        raise RuntimeError("LLM 미설정")
    last = None
    tried: set = set()   # (engine, base_url, model) — 같은 서버 재시도 스톰 방지(2026-12-23)
    for i, c in enumerate(stages, 1):
        sig = (c["engine"], c.get("base_url") or "", c.get("model") or "")
        if sig in tried:
            print(f"[llm] {i}단계({c['engine']}) 스킵 — 앞 순위와 동일 서버(base={sig[1] or '-'})")
            continue
        tried.add(sig)
        try:
            out = _call_engine(c, system, user, image_path=image_path, json_mode=json_mode)
            _last_call.update(engine=c["engine"], stage=i, base=c.get("base_url") or "")
            if i > 1:
                print(f"[llm] {i}단계({c['engine']}) 로 폴백 성공")
            return out
        except Exception as e:  # noqa: BLE001
            last = e
            _last_call.update(engine=c["engine"], stage=i, base=c.get("base_url") or "")
            print(f"[llm] {i}단계({c['engine']}) 실패: {type(e).__name__}: {str(e)[:120]}")
    raise last if last else RuntimeError("LLM 호출 실패")


def lookup(term: str) -> dict:
    """LLM 사전 조회. {ok, source, entries:[...]} 또는 {ok:False, reason}."""
    term = (term or "").strip()
    if not term:
        return {"ok": False, "reason": "empty"}
    if not is_available("read"):
        return {"ok": False, "reason": "no_llm"}
    sys, user = _prompt(term)
    try:
        data = _extract_json(_call(sys, user, "read"))
        entries = data.get("entries") or []
        return {"ok": True, "source": _last_call["engine"] or llm_config()["engine"], "term": term, "entries": entries}
    except Exception as ex:  # noqa: BLE001
        return {"ok": False, "reason": "error", "detail": str(ex)[:200]}


def describe_picture(base: str, level: int, image_path: str | None = None) -> dict:
    """그림을 **비전 모델에 직접 보내** 단계별 영어 설명 + 한국어 번역.

    OCR 텍스트 폴백은 쓰지 않는다(그림 모드는 이미지가 있어야 동작).
    단계 프롬프트는 설정에서 조합(역할 + 단계별 지침 + 공통 규칙). {ok,text_en,text_ko} 또는 {ok:False,reason}.
    """
    if not image_path:
        print("[describe] 이미지 없음 → 단계 생성 불가")
        return {"ok": False, "reason": "no_image"}
    if not is_available("picture"):
        c0 = llm_config()
        print(f"[describe] LLM 미설정/불가(engine={c0['engine'] or 'none'}) → 단계 생성 건너뜀")
        return {"ok": False, "reason": "no_llm"}
    from .modules import settings as _st   # settings는 app.modules에 있음(app.settings 아님). settings→llm 최상위 상호-import 회피 → 함수 내부 import
    sys = _st.picture_prompt(level)   # 역할 + 단계별 지침 + 공통 규칙(설정→영어→그림 단계 프롬프트)
    try:
        data = _extract_json(_call(sys, "Describe this picture.", "picture", image_path=image_path, json_mode=True))
        print(f"[describe] level={level} OK ({_last_call['engine']}, vision)")
        return {"ok": True, "text_en": data.get("text_en", ""), "text_ko": data.get("text_ko", "")}
    except Exception as ex:  # noqa: BLE001
        print(f"[describe] 비전 실패({type(ex).__name__}): {str(ex)[:150]}")
        return {"ok": False, "reason": "vision_error", "detail": str(ex)[:200]}


TRANS_SYSTEM_DEFAULT = ("You translate English children's book text into natural Korean. "
                        "Return ONLY the Korean translation. No notes, no English, no quoting.")


def translate_en_to_ko(text: str, prompt: str | None = None) -> str:
    """영어 → 한국어 번역(영어Learner 책 문장). prompt: 시스템 프롬프트 overrides(설정→영어→번역 프롬프트).
    LLM 없으면 빈 문자열."""
    t = (text or "").strip()
    if not t:
        return ""
    c = llm_config()
    if not is_available("read"):
        print(f"[translate] LLM 미설정/불가(engine={c['engine'] or 'none'}, base={c['base_url'] or '-'}) → 번역 건너뜀")
        return ""
    sys = (prompt or "").strip() or TRANS_SYSTEM_DEFAULT
    try:
        out = (_call(sys, t, "read") or "").strip()
        print(f"[translate] {_last_call['engine']}({_last_call['stage']}순위, base={_last_call['base'] or '-'}) OK ({len(t)}→{len(out)}자)")
        return out
    except Exception as e:  # noqa: BLE001
        print(f"[translate] 실패 엔진={_last_call['engine']}({_last_call['stage']}순위, base={_last_call['base'] or '-'}) : {type(e).__name__}: {e}")
        return ""
