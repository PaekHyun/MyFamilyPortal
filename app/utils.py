"""공통 유틸 — 파일 저장(경로 안전), 한글 초성, 이미지 썸네일, 시간."""
from __future__ import annotations

import hashlib
import re
import shutil
import unicodedata
import uuid
from datetime import datetime
from pathlib import Path

from fastapi.responses import Response

from . import config

# ── 시간 ──────────────────────────────────────
def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


# ── 기념일 D-Day 계산 ──────────────────────────
def dday_info(date_str: str, recurring: bool, today: "date | None" = None) -> dict:
    """기념일 D-Day 계산.

    반환: {"dday": 표시문자열, "days": 정수(부호포함), "next_date": 다음(또는 해당) 날짜 ISO,
           "diff": today→날짜 일수(과거면 음수), "recurring": bool}

    - recurring(매년): 오늘과 같은 월/일이면 'D-Day', 이전이면 'D-{n}', 지난 뒤에는 다음 해까지
      세어 다시 'D-{n}'(예: 다음날 D-365). 항상 다음 기념일까지 카운트다운.
    - 1회성: 미래면 'D-{n}', 과거면 지난 날수만큼 'D+{n}'(예: 태어난 날 D+2351).
    """
    from datetime import date as _date, timedelta as _td
    today = today or _date.today()
    try:
        base = _date.fromisoformat((date_str or "")[:10])
    except Exception:
        return {"dday": "", "days": None, "next_date": None, "diff": None, "recurring": bool(recurring)}

    def _safe_ymd(y, m, d):
        # 2/29 등 존재하지 않는 날짜는 그 달 마지막 날로 보정
        import calendar as _cal
        last = _cal.monthrange(y, m)[1]
        return _date(y, m, min(d, last))

    if recurring:
        occ = _safe_ymd(today.year, base.month, base.day)
        if occ < today:
            occ = _safe_ymd(today.year + 1, base.month, base.day)
        diff = (occ - today).days
        label = "D-Day" if diff == 0 else f"D-{diff}"
        return {"dday": label, "days": diff, "next_date": occ.isoformat(),
                "diff": (base - today).days, "recurring": True}
    else:
        diff = (base - today).days
        if diff >= 0:
            label = "D-Day" if diff == 0 else f"D-{diff}"
        else:
            label = f"D+{-diff}"
        return {"dday": label, "days": diff, "next_date": base.isoformat(),
                "diff": diff, "recurring": False}


# ── 경로 안전 ─────────────────────────────────
_SAFE = re.compile(r"[^0-9A-Za-z가-힣._-]+")


def safe_name(name: str) -> str:
    """파일명 정리(NFC + 위험문자 제거). 경로 이탈 차단."""
    name = unicodedata.normalize("NFC", name or "file")
    name = _SAFE.sub("_", Path(name).name).strip("._") or "file"
    return name[:120]


def rel_dir(module: str, *parts: str) -> str:
    """data/files 기준 상대 폴더(모듈별). parts는 안전화 후 결합."""
    seg = [module] + [safe_name(str(p)) for p in parts if p is not None and str(p) != ""]
    return "/".join(seg)


def abs_path(rel: str) -> Path:
    """상대경로 → 절대경로. data/files 밖으로 나가면 예외."""
    p = (config.FILES_DIR / rel).resolve()
    base = config.FILES_DIR.resolve()
    if base not in p.parents and p != base:
        raise ValueError("경로 이탈 차단")
    return p


def save_upload(module: str, filename: str, data: bytes, *parts: str) -> dict:
    """업로드 바이트를 data/files/<module>/... 에 저장. 메타 반환."""
    d = rel_dir(module, *parts)
    folder = config.FILES_DIR / d
    folder.mkdir(parents=True, exist_ok=True)
    uid = uuid.uuid4().hex[:8]
    fname = f"{uid}_{safe_name(filename)}"
    fp = folder / fname
    fp.write_bytes(data)
    rel = f"{d}/{fname}"
    return {
        "rel_path": rel,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "mime": guess_mime(filename),
    }


_VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".m4v", ".3gp", ".3g2",
               ".flv", ".wmv", ".mpg", ".mpeg", ".ogv"}


def is_video(filename: str, content_type: str | None = None) -> bool:
    """영상 파일 판별 — content_type 우선, 없으면 확장자. (.webm은 음성으로 간주)"""
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct.startswith("video/"):
        return True
    return Path(filename or "").suffix.lower() in _VIDEO_EXTS


async def save_upload_stream(module: str, filename: str, uf, *parts,
                             mime: str | None = None, chunk: int = 1 << 20) -> dict:
    """대용량 파일(영상 등)을 청크 단위로 디스크에 저장 — 메모리에 통째로 올리지 않는다.

    save_upload과 동일한 메타(rel_path/bytes/sha256/mime)를 반환. 용량 제한 없는
    업로드(2026-12-16 일기 영상 첨부)에서 RAM 안전을 위해 사용.
    """
    d = rel_dir(module, *parts)
    folder = config.FILES_DIR / d
    folder.mkdir(parents=True, exist_ok=True)
    uid = uuid.uuid4().hex[:8]
    fname = f"{uid}_{safe_name(filename)}"
    fp = folder / fname
    h = hashlib.sha256()
    n = 0
    try:
        await uf.seek(0)
    except Exception:  # noqa: BLE001
        pass
    with open(fp, "wb") as out:
        while True:
            buf = await uf.read(chunk)
            if not buf:
                break
            out.write(buf)
            h.update(buf)
            n += len(buf)
    return {"rel_path": f"{d}/{fname}", "bytes": n,
            "sha256": h.hexdigest(), "mime": mime or guess_mime(fname)}


_AUDIO_EXTS = {".webm", ".m4a", ".wav", ".mp3", ".ogg", ".opus", ".aac", ".flac"}


def is_audio(filename: str, content_type: str | None = None) -> bool:
    """음성 파일 판별 — content_type 우선, 없으면 확장자."""
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct.startswith("audio/"):
        return True
    return Path(filename or "").suffix.lower() in _AUDIO_EXTS


def guess_mime(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    return {
        ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
        ".webp": "image/webp", ".gif": "image/gif", ".heic": "image/heic",
        ".webm": "audio/webm", ".m4a": "audio/mp4", ".wav": "audio/wav",
        ".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".opus": "audio/opus",
        ".aac": "audio/aac", ".flac": "audio/flac", ".pdf": "application/pdf",
        # 영상(2026-12-16 일기 영상 첨부): .webm은 녹음 음성(audio/webm) 유지
        ".mp4": "video/mp4", ".mov": "video/quicktime", ".avi": "video/x-msvideo",
        ".mkv": "video/x-matroska", ".m4v": "video/x-m4v", ".3gp": "video/3gpp",
        ".3g2": "video/3gpp2", ".flv": "video/x-flv", ".wmv": "video/x-ms-wmv",
        ".mpg": "video/mpeg", ".mpeg": "video/mpeg", ".ogv": "video/ogg",
    }.get(ext, "application/octet-stream")


_HEIF_OPENER = False   # pillow-heif 등록 1회 시도(미설치면 매 호출 무시 — import 실패는 저비용)


def _ensure_heif() -> None:
    """HEIC(아이폰·삼성 고효율 사진) 디코딩 지원 — pillow-heif가 있을 때만 등록(2026-12-23).

    미설치여도 예외를 던지지 않는다: 썸네일/크롭만 실패하고 원본 저장은 정상(구동과 동일).
    """
    global _HEIF_OPENER
    if _HEIF_OPENER:
        return
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
        _HEIF_OPENER = True
    except Exception:  # noqa: BLE001
        pass


def make_thumb(data: bytes, max_side: int = 480) -> bytes | None:
    try:
        import io
        from PIL import Image, ImageOps
        _ensure_heif()
        img = Image.open(io.BytesIO(data))
        # 휴대폰 사진 EXIF 회전 적용 — 그리드 썸네일이 원본 대신 쓰이면서 필수(2026-12-23):
        # 브라우저는 <img> 원본을 EXIF대로 자동 회전하지만 PIL은 아니어서, 썸네일이 옆으로 눕는다.
        img = ImageOps.exif_transpose(img)
        img = img.convert("RGB")
        img.thumbnail((max_side, max_side))
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=82)
        return out.getvalue()
    except Exception:
        return None


def delete_file(rel: str) -> bool:
    """상대경로 파일을 삭제(data/files 밖이면 예외). 성공 여부 반환."""
    try:
        fp = abs_path(rel)
    except ValueError:
        return False
    try:
        if fp.exists():
            fp.unlink()
        return True
    except OSError:
        return False


def delete_dir(rel: str) -> bool:
    """상대경로 **폴더**를 재귀 삭제(data/files 밖이면 예외). 성공 여부 반환."""
    try:
        fp = abs_path(rel)
    except ValueError:
        return False
    try:
        if fp.is_dir():
            shutil.rmtree(fp)
        return True
    except OSError:
        return False


# ── 한글 초성(모듈 9 통합 검색) ───────────────────
_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"


def to_chosung(text: str) -> str:
    """한글 음절 → 초성 문자열. 비한글은 그대로."""
    out = []
    for ch in text or "":
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7A3:
            out.append(_CHO[(code - 0xAC00) // 588])
        else:
            out.append(ch)
    return "".join(out)


def match_query(text: str, q: str) -> bool:
    """본문 text가 질의 q와 매칭(일반 부분일치 + 초성 일치)."""
    if not q:
        return True
    t = unicodedata.normalize("NFC", text or "")
    qn = unicodedata.normalize("NFC", q)
    if qn.lower() in t.lower():
        return True
    # 초성 매칭: 질의가 초성/자모이거나, 초성 변환 결과에 포함
    return qn in to_chosung(t)


# ── 파일 응답(바이트 기반) ─────────────────────
def file_response(rel: str, mime: str | None = None, filename: str | None = None) -> Response:
    """파일 바이트를 읽어 명시적 Content-Length로 응답한다.

    FileResponse(stat 기반)는 일부 파일시스템에서 크기를 잘못 보고해
    다운로드가 깨질 수 있어, 실제 바이트 길이를 명시한다.
    """
    fp = abs_path(rel)
    if not fp.exists():
        raise FileNotFoundError(rel)
    data = fp.read_bytes()
    headers = {"Content-Length": str(len(data))}
    if filename:
        try:
            filename.encode("ascii")
            headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        except UnicodeEncodeError:
            # RFC 5987: 비아스키(한글) 파일명은 filename*(UTF-8 percent-encoding) + ASCII fallback
            from urllib.parse import quote
            fallback = filename.encode("ascii", "ignore").decode().strip(' "_') or "download"
            headers["Content-Disposition"] = f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename)}"
    return Response(content=data, media_type=mime or guess_mime(fp.name), headers=headers)
