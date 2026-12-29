"""OCR — 책 사진에서 영어 텍스트 추출. **PaddleOCR 전용**.

- GPU/CPU는 **설치 시** 선택한다: CPU=`paddlepaddle`, GPU=`paddlepaddle-gpu`(동시 설치 불가).
- 미설치면 OCR 불가(그림만 저장). 설치 안내는 SETUP.md §12 / requirements.txt 참고.
- 모델은 **프로세스당 1회만 로드**(캐시)한다. 매 요청마다 재로딩하지 않는다.
- 참조 구현: snap2read_v2/server.py 의 _ocr_paddle()/ocr_image().
"""
from __future__ import annotations

import os
import re
import textwrap
import threading
import logging

# PaddleOCR 3.x: 매 호출마다 모델 소스 연결 체크로 수 초 지연 → 생략(캐시된 모델 사용)
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")

# PaddleX/PaddleOCR 잡음 로그 억제('Model files already exist ...' 등 INFO).
# 이 메시지는 "다운로드"가 아니라 "이미 있음 → 캐시 사용" 안내일 뿐이다.
# 레벨을 WARNING 으로 올리고, 해당 문구는 필터로도 차단한다.
for _n in ("paddlex", "paddleocr", "ppocr", "paddle"):
    logging.getLogger(_n).setLevel(logging.WARNING)


class _PaddleNoise(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        m = record.getMessage()
        return not ("Model files already exist" in m or "To redownload" in m)


for _n in ("paddlex", "paddleocr", "ppocr"):
    logging.getLogger(_n).addFilter(_PaddleNoise())

# 프로세스당 1회 생성한 PaddleOCR 엔진 캐시((lang,device) 별). 동시 요청 시 중복 로딩 방지 락.
_ENGINES: dict = {}
_LOCK = threading.Lock()
# OCR 실행 장치: 기본 'cpu'(GPU 휠이 최신 GPU와 아키텍처가 안 맞는 경우가 많아 안정적).
# GPU를 쓰려면 env PORTAL_OCR_DEVICE=gpu 로 지정(그래도 실패하면 자동 CPU 폴백).
#   ''/미설정 → cpu, 'gpu' → GPU 시도, 'cpu' → CPU 고정
_DEVICE: str = os.environ.get("PORTAL_OCR_DEVICE", "cpu").strip()
_GPU_OK = None   # None=미확인, False=GPU 실패(CPU 사용)

# 동봉 모델(프로젝트 models/)이 있으면 그걸 쓰고, ~/.paddlex 캐시로 동기화한다(오프라인 대비).
#   snap2read_v2/server.py 의 _sync_local_models_to_cache 와 같은 방식.
_MODELS_BASE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models")
MODEL_DIRS = {
    "det": os.path.join(_MODELS_BASE, "PP-OCRv6_medium_det"),
    "rec": os.path.join(_MODELS_BASE, "PP-OCRv6_medium_rec"),
    "textline": os.path.join(_MODELS_BASE, "PP-LCNet_x1_0_textline_ori"),
    "doc": os.path.join(_MODELS_BASE, "PP-LCNet_x1_0_doc_ori"),
}


def sync_models_to_cache() -> None:
    """프로젝트 models/ 안의 모델 파일을 PaddleX 캐시(~/.paddlex/official_models)로 복사.

    PaddleOCR 3.x 는 model_dir 를 줘도 내부 (name,None,None) 검증에서 캐시를 참조하는 경우가
    있어, 캐시를 미리 채워 두면 자동 다운로드 없이 바로 실행된다(오프라인/폐쇄망 대비).
    없는 파일·크기 다른 파일만 복사하고, 실패는 조용히 무시한다.
    """
    try:
        import shutil
        cache = os.path.join(os.path.expanduser("~"), ".paddlex", "official_models")
        os.makedirs(cache, exist_ok=True)
        for name, src in MODEL_DIRS.items():
            if not os.path.isdir(src):
                continue
            dst = os.path.join(cache, os.path.basename(src))
            os.makedirs(dst, exist_ok=True)
            for fn in os.listdir(src):
                if os.path.splitext(fn)[1].lower() not in (".json", ".yml", ".yaml", ".pdiparams"):
                    continue
                s, t = os.path.join(src, fn), os.path.join(dst, fn)
                try:
                    if (not os.path.exists(t)) or os.path.getsize(t) != os.path.getsize(s):
                        shutil.copy2(s, t)
                except OSError:
                    pass
    except Exception:  # noqa: BLE001
        pass


sync_models_to_cache()


def merge_lines(raw: str, width: int = 88) -> str:
    """OCR이 조각조각 잡은 줄들을 자연스러운 문장으로 병합.

    - 조각들을 공백으로 이어 붙인다.
    - 문장 끝(.!?) 뒤에 따옴표/대문자가 오면 문단을 나눈다.
    - 각 문단을 width(기본 88자)에 맞춰 단어 단위로 줄바꿈.
    """
    lines = [ln.strip() for ln in (raw or "").splitlines() if ln.strip()]
    if not lines:
        return ""
    text = re.sub(r"\s+", " ", " ".join(lines))
    # 문장 경계: .!? (+닫는 따옴표) 뒤에 공백+["'A-Z] → 문단 분리
    text = re.sub(r'([.!?]["\u201d]?)\s+(?=["\'A-Z])', r"\1\n", text)
    out = []
    for para in text.split("\n"):
        para = para.strip()
        if para:
            out.append("\n".join(textwrap.wrap(para, width=width)))
    return "\n".join(out)


def _get_engine(lang: str = "en", device: str | None = None):
    """PaddleOCR 엔진을 (lang, device) 별로 1회만 생성해 재사용(모델 재로딩 방지).

    device: None(기본: Paddle 기본값=GPU) / "cpu" / "gpu".
    """
    key = (lang, device or "default")
    if key in _ENGINES:
        return _ENGINES[key]
    with _LOCK:
        if key in _ENGINES:
            return _ENGINES[key]
        from paddleocr import PaddleOCR
        # 동봉 모델이 있으면 명시 지정(자동 다운로드 방지).
        if os.path.isdir(MODEL_DIRS["det"]) and os.path.isdir(MODEL_DIRS["rec"]):
            # 모델명 지정 시 lang 은 무시되므로 넘기지 않는다(경고 방지).
            kw = dict(enable_mkldnn=False,
                      text_detection_model_name="PP-OCRv6_medium_det",
                      text_detection_model_dir=MODEL_DIRS["det"],
                      text_recognition_model_name="PP-OCRv6_medium_rec",
                      text_recognition_model_dir=MODEL_DIRS["rec"],
                      use_doc_orientation_classify=False,
                      use_doc_unwarping=False,
                      use_textline_orientation=False)
            if os.path.isdir(MODEL_DIRS["textline"]):
                kw["textline_orientation_model_dir"] = MODEL_DIRS["textline"]
            if os.path.isdir(MODEL_DIRS["doc"]):
                kw["doc_orientation_classify_model_dir"] = MODEL_DIRS["doc"]
        else:
            kw = dict(use_textline_orientation=True, lang=lang, use_doc_unwarping=False, enable_mkldnn=False)
        if device:
            kw["device"] = device
        eng = PaddleOCR(**kw)
        _ENGINES[key] = eng
        return eng


def _predict(eng, src):
    try:
        result = eng.predict(src)
        lines = []
        for res in result or []:
            try:
                lines.extend(res["rec_texts"])
            except Exception:  # noqa: BLE001
                pass
        return "\n".join(lines).strip()
    except AttributeError:
        result = eng.ocr(src, cls=True)
        return "\n".join(it[1][0] for page in (result or []) for it in (page or []) if it).strip()


def _to_bgr_array(path: str):
    """이미지를 BGR numpy 배열로 읽는다.

    cv2.imread 는 Windows에서 **한글/비ASCII 경로**를 못 읽어 OCR 결과가 비게 된다.
    PIL로 읽어 배열로 넘기면 경로 문제를 피할 수 있다(PaddleOCR는 ndarray 입력 지원).
    """
    from PIL import Image
    import numpy as np
    im = Image.open(path).convert("RGB")
    arr = np.array(im)
    return arr[:, :, ::-1].copy()   # RGB → BGR(cv2/Paddle 관례)


def _ocr_paddle(src, lang: str = "en") -> str:
    """src: 파일경로(str) 또는 BGR ndarray.

    GPU가 설치돼 있어도 이 GPU 아키텍처를 지원하지 않으면('unsupported gpu architecture')
    자동으로 CPU로 폴백한다.
    """
    global _DEVICE, _GPU_OK
    dev = _DEVICE or (None if _GPU_OK is not False else "cpu")
    try:
        return _predict(_get_engine(lang, dev), src)
    except Exception as e:  # noqa: BLE001
        msg = str(e).lower()
        is_gpu_err = ("gpu" in msg or "cuda" in msg or "cudnn" in msg or "architect" in msg
                      or "not supported" in msg or "no kernel" in msg)
        if _GPU_OK is not False and dev != "cpu" and is_gpu_err:
            print(f"[ocr] GPU 미지원/오류({e}) → CPU 폴백")
            _GPU_OK = False
            _DEVICE = "cpu"
            return _predict(_get_engine(lang, "cpu"), src)
        raise


def available() -> bool:
    """PaddleOCR 사용 가능 여부."""
    try:
        import paddleocr  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def ocr_image(path: str, lang: str = "eng") -> str:
    """사진 → 텍스트(PaddleOCR). 줄들을 자연스러운 문장으로 병합해 반환.

    snap2read 와 동일하게 **가능하면 파일 경로를 그대로** 넘긴다(Paddle 내부 파이프라인과
    가장 잘 맞음). 경로가 비ASCII(한글 등)면 cv2.imread 실패를 피하기 위해 PIL 배열을 낸다.
    """
    lang2 = "en" if lang.startswith("eng") else lang
    src = path
    try:
        if not str(path).isascii():
            src = _to_bgr_array(path)
    except Exception as e:  # noqa: BLE001
        print(f"[ocr] 이미지 읽기 실패({path}): {type(e).__name__}: {e}")
        src = path
    txt = _ocr_paddle(src, lang2)
    out = merge_lines(txt or "")
    print(f"[ocr] {path} → {len(out)}자 추출")
    return out
