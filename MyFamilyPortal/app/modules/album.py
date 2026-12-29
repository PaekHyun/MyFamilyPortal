"""모듈 10 — 연간 앨범 내보내기 (지정 기간 → PDF).

reportlab로 표지 + 섹션별 2단 레이아웃(왼쪽 사진·오른쪽 내용, Paperlogy 폰트) 생성.
음성 QR·테마·미리보기는 후속 단계(여기선 기본 테마).
"""
from __future__ import annotations

import io
import os
import textwrap
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from .. import config, db, utils

router = APIRouter(prefix="/api/v1/album", tags=["album"])

# 한글 폰트 — Paperlogy(프로젝트 fonts/) 우선 → 시스템 한글 폰트 폴백
_PAPERLOGY_WEIGHTS = [("R", "Paperlogy-4Regular.ttf"), ("M", "Paperlogy-5Medium.ttf"), ("B", "Paperlogy-7Bold.ttf")]
_FONT_DIRS = ["fonts", "app/static/fonts"]


def _register_fonts():
    """Paperlogy weight 등록 → (본문, 중간, 굵게) 폰트명. Paperlogy 없으면 시스템 한글 폰트."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    got = {}
    for tag, fname in _PAPERLOGY_WEIGHTS:
        for d in _FONT_DIRS:
            fp = os.path.join(root, *d.split("/"), fname)
            if os.path.exists(fp):
                try:
                    pdfmetrics.registerFont(TTFont(f"Paperlogy-{tag}", fp))
                    got[tag] = f"Paperlogy-{tag}"
                except Exception:
                    pass
                break
    if "R" in got:
        return got["R"], got.get("M", got["R"]), got.get("B", got.get("M", got["R"]))
    for sp in ("C:/Windows/Fonts/malgun.ttf", "C:/Windows/Fonts/gulim.ttc", "C:/Windows/Fonts/NanumGothic.ttf"):
        if os.path.exists(sp):
            try:
                pdfmetrics.registerFont(TTFont("KR", sp))
                return "KR", "KR", "KR"
            except Exception:
                continue
    return "Helvetica", "Helvetica", "Helvetica"


def _video_frame_bytes(fp) -> bytes | None:
    """영상 파일에서 프레임 1장을 JPEG 바이트로 (중간 50% → 10% → 시작 순으로 시도).

    cv2 미설치·추출 실패 시 None — 앨범에서 영상은 건너뜀(기동 동작). opencv-python(requirements) 사용.
    """
    try:
        import cv2
    except Exception:
        return None
    cap = None
    try:
        cap = cv2.VideoCapture(str(fp))
        if not cap.isOpened():
            return None
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
        dur_ms = (n / fps * 1000.0) if (n > 0 and fps > 0) else 0.0
        for ratio in (0.5, 0.1, 0.0):
            if dur_ms > 0:
                cap.set(cv2.CAP_PROP_POS_MSEC, dur_ms * ratio)
            elif n > 0:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * ratio))
            ok, frame = cap.read()
            if ok and frame is not None:
                good, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
                if good:
                    return buf.tobytes()
        return None
    except Exception:
        return None
    finally:
        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass


@router.post("/export")
def export(payload: dict):
    date_from = payload.get("date_from", "1900-01-01")
    date_to = payload.get("date_to", "2999-12-31")
    modules = payload.get("modules") or ["diary-kid", "diary-parents", "board"]

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib.colors import HexColor
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    f_body, f_med, f_bold = _register_fonts()
    buf = io.BytesIO()
    w, h = A4

    # 페이지 번호 푸터 — 2-pass replay 패턴 (표지=1페이지 제외, 본문은 1부터)
    class NumberedCanvas(canvas.Canvas):
        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved)
            for state in self._saved:
                self.__dict__.update(state)
                if self._pageNumber > 1:
                    self.setFont(f_body, 9)
                    self.setFillColor(GRAY)
                    self.drawRightString(w - M_R, 12 * mm, f"{self._pageNumber - 1} / {total - 1}")
                canvas.Canvas.showPage(self)
            canvas.Canvas.save(self)

    cv = NumberedCanvas(buf, pagesize=A4)
    cv._saved = []

    # ── 레이아웃 상수 — 2단(왼쪽 사진·오른쪽 내용) + 파스텔 섹션 박스 (2026-12-17 리디자인) ──
    M_L = M_R = 18 * mm
    TOP = h - 22 * mm                      # 새 페이지 내용 상단
    BOTTOM = 25 * mm                       # 하단 여백(콘텐츠 바닥)
    PHOTO_X, PHOTO_W, PHOTO_H = M_L, 78 * mm, 52 * mm
    TEXT_X = 102 * mm                      # 오른쪽 단 시작
    WRAP = 25                              # 오른쪽 단 줄바꿈 글자수(≈90mm폭·10pt)
    BODY_SIZE, LINE_H = 10, 5.4 * mm
    HDR_SIZE, HDR_H = 13, 9 * mm           # 날짜-제목 — 본문보다 크게
    SEC_H = 14 * mm                        # 섹션 컬러박스 높이
    ENTRY_GAP = 12 * mm                    # 항목 간 여백
    INK, GRAY = HexColor("#3A3A3A"), HexColor("#8A8A8A")
    # 섹션 컬러박스: 채움 / 글자 / 밑줄 (파스텔 — 캘린더 스타일)
    SEC_STYLE = {
        "diary-kid":     (HexColor("#FFE0EA"), HexColor("#A34E68"), HexColor("#F2AEC4")),
        "diary-parents": (HexColor("#DCEBFF"), HexColor("#41618F"), HexColor("#A9CBF0")),
        "board":         (HexColor("#FFF4D6"), HexColor("#8F7434"), HexColor("#EBD488")),
    }
    y = TOP

    # ── 표지: 파스텔 밴드 + 가운데 정렬 제목 + 장식 점 ──
    cv.setFillColor(HexColor("#FFE0EA"))
    cv.roundRect(M_L, h - 156 * mm, w - M_L - M_R, 42 * mm, 8 * mm, stroke=0, fill=1)
    cv.setFillColor(HexColor("#A34E68"))
    cv.setFont(f_bold, 28)
    cv.drawCentredString(w / 2, h - 132 * mm, "우리의 기록")
    cv.setFillColor(INK)
    cv.setFont(f_body, 13)
    cv.drawCentredString(w / 2, h - 144 * mm, f"{date_from} ~ {date_to}")
    for dx, rr, col in [(-14 * mm, 3 * mm, HexColor("#F2AEC4")),
                        (0, 4.5 * mm, HexColor("#A9CBF0")),
                        (14 * mm, 3 * mm, HexColor("#EBD488"))]:
        cv.setFillColor(col)
        cv.circle(w / 2 + dx, h - 168 * mm, rr, stroke=0, fill=1)
    cv.setFillColor(GRAY)
    cv.setFont(f_body, 9)
    cv.drawCentredString(w / 2, h - 182 * mm, f"Generated {utils.now_iso()[:10]}")
    cv.showPage()
    y = TOP

    def ensure(space):
        """현재 y에서 space 확보 불가(하단 여백 BOTTOM 기준) → 새 페이지."""
        nonlocal y
        if y - space < BOTTOM:
            cv.showPage()
            y = TOP

    def put_section(title, key, count_text=""):
        """섹션 머리글 — 파스텔 라운드 컬러박스 안 글자 + 요약(N일 · M장)."""
        nonlocal y
        ensure(SEC_H + 9 * mm)
        fill, txt, _ = SEC_STYLE[key]
        cv.setFont(f_bold, 16)
        tw = cv.stringWidth(title, f_bold, 16)
        cw = cv.stringWidth(count_text, f_body, 10.5) if count_text else 0
        bw = tw + (cw + 5 * mm if count_text else 0) + 16 * mm
        cv.setFillColor(fill)
        cv.roundRect(M_L, y - SEC_H, bw, SEC_H, 4 * mm, stroke=0, fill=1)
        cv.setFillColor(txt)
        cv.drawString(M_L + 8 * mm, y - SEC_H + 5 * mm, title)
        if count_text:
            cv.setFont(f_body, 10.5)
            cv.drawString(M_L + 8 * mm + tw + 5 * mm, y - SEC_H + 4.6 * mm, count_text)
        y -= SEC_H + 9 * mm

    def put_entry(date_str, header, text, media, accent):
        """항목 1건 = 날짜-제목 머리글 + 2단(왼쪽 사진 스택 / 오른쪽 본문).

        사진 치수·텍스트 줄바꿈을 미리 계산해 entry를 통째로 페이지 분할;
        초대형 entry는 항목별 가드로 다음 페이지에 계속 ('…계속' 마커).
        """
        nonlocal y
        # 1) 사진 미리 계산 (치수 1회 읽기 — 영상은 프레임 1회 추출 재사용)
        readers, left_h = [], 0.0
        for rel in media:
            fp = utils.abs_path(rel)
            if not fp.exists():
                continue
            try:
                is_vid = utils.is_video(fp.name)
                if is_vid:
                    data = _video_frame_bytes(fp)   # cv2 없으면 None → 그 영상만 건너뜀
                    if not data:
                        continue
                    img = ImageReader(io.BytesIO(data))
                else:
                    img = ImageReader(str(fp))
                iw, ih = img.getSize()
                scale = min(PHOTO_W / iw, PHOTO_H / ih)
                readers.append((img, iw * scale, ih * scale, is_vid))
                left_h += ih * scale + 4 * mm
            except Exception:
                continue
        # 2) 본문 줄바꿈
        lines = []
        for raw in str(text or "").splitlines():
            lines.extend(textwrap.wrap(raw, width=WRAP) or [])
        right_h = len(lines) * LINE_H
        # 3) 페이지 분할 — entry가 안 들어면 새 페이지
        ensure(min(HDR_H + max(left_h, right_h) + 4 * mm, TOP - BOTTOM))
        # 4) 머리글 — 날짜-제목(본문보다 크게) + 파스텔 밑줄
        ensure(HDR_H + 6 * mm)
        cv.setFont(f_bold, HDR_SIZE)
        cv.setFillColor(INK)
        cv.drawString(M_L, y, header)
        cv.setStrokeColor(accent)
        cv.setLineWidth(0.8)
        cv.line(M_L, y - 2.2 * mm, w - M_R, y - 2.2 * mm)
        y -= HDR_H
        yL = yR = y
        start_y = y
        marker = f"{date_str}  …계속"

        def draw_photos():
            nonlocal yL
            for img, pw, ph, is_vid in readers:
                if yL - ph < BOTTOM:
                    cv.showPage()
                    yL, yR = TOP - 6 * mm, TOP
                    cv.setFont(f_body, 8.5)
                    cv.setFillColor(GRAY)
                    cv.drawString(PHOTO_X, TOP, marker)
                # 부드러운 그림자 (오른쪽 아래 1mm 오프셋, 반투명)
                cv.saveState()
                cv.setFillColor(HexColor("#8A8A8A"))
                cv.setFillAlpha(0.22)
                cv.rect(PHOTO_X + 1 * mm, yL - ph - 1 * mm, pw, ph, stroke=0, fill=1)
                cv.restoreState()
                cv.drawImage(img, PHOTO_X, yL - ph, width=pw, height=ph)
                # 얇은 테두리
                cv.setStrokeColor(HexColor("#E3E3E3"))
                cv.setLineWidth(0.75)
                cv.rect(PHOTO_X, yL - ph, pw, ph, stroke=1, fill=0)
                if is_vid:
                    # 영상 배지 (우상단 코너) — 반투명 진박스 + 흰 재생 삼각형 + "Video"
                    cv.setFont(f_body, 7)
                    tw = cv.stringWidth("Video", f_body, 7)
                    bw, bh = tw + 8 * mm, 5 * mm
                    bx, by = PHOTO_X + pw - bw - 1.5 * mm, yL - bh - 1.5 * mm
                    cv.saveState()
                    cv.setFillColor(HexColor("#3A3A3A"))
                    cv.setFillAlpha(0.62)
                    cv.roundRect(bx, by, bw, bh, 1.5 * mm, stroke=0, fill=1)
                    cv.restoreState()
                    cv.setFillColor(HexColor("#FFFFFF"))
                    path = cv.beginPath()
                    tx, ty = bx + 2.4 * mm, by + 1.4 * mm
                    path.moveTo(tx, ty)
                    path.lineTo(tx + 2.4 * mm, ty + 1.1 * mm)
                    path.lineTo(tx, ty + 2.2 * mm)
                    path.close()
                    cv.drawPath(path, stroke=0, fill=1)
                    cv.drawString(bx + 5.6 * mm, by + 1.4 * mm, "Video")
                yL -= ph + 4 * mm

        def draw_text():
            nonlocal yR
            cv.setFont(f_body, BODY_SIZE)
            cv.setFillColor(INK)
            for ln in lines:
                if yR - LINE_H < BOTTOM:
                    cv.showPage()
                    yL, yR = TOP, TOP - 6 * mm
                    cv.setFont(f_body, 8.5)
                    cv.setFillColor(GRAY)
                    cv.drawString(TEXT_X, TOP, marker)
                    cv.setFont(f_body, BODY_SIZE)
                    cv.setFillColor(INK)
                cv.drawString(TEXT_X, yR, ln)
                yR -= LINE_H

        # 5) 단 순서 — 본문이 시작 자리에서 다 들어 가면 본문 먼저(머리글 바로 옆에 배치).
        #    본문이 넘칠 만큼 길면 사진 먼저(왼쪽 단 확보) 후 본문은 이어서.
        #    (본문 먼저 무조건 그리면 사진 넘침 시 본문이 다음 페이지로 밀려 왼쪽 단이 빔)
        if start_y - right_h >= BOTTOM:
            draw_text()
            draw_photos()
        else:
            draw_photos()
            draw_text()
        y = min(yL, yR) - ENTRY_GAP

    # 섹션은 새 페이지부터 시작 (요구 7: 아이일기 다음 부모일기는 다음 페이지)
    state = {"started": False}

    def section_start():
        nonlocal y
        if state["started"]:
            cv.showPage()
        y = TOP
        state["started"] = True

    if "diary-kid" in modules:
        rows = db.query("SELECT * FROM diary_kid_entries WHERE deleted_at IS NULL AND diary_date BETWEEN ? AND ? "
                        "ORDER BY diary_date", (date_from, date_to))
        if rows:
            entries = []
            for r in rows:
                # 크롭본 우선: 같은 그룹에 original+cropped가 있으면 cropped만 (앨범 중복 사진 방지)
                meds = [m["rel_path"] for m in db.query(
                    "SELECT rel_path FROM diary_kid_media m WHERE m.entry_id=? AND m.role IN ('cropped','original','video') "
                    "AND NOT EXISTS (SELECT 1 FROM diary_kid_media x WHERE x.entry_id=m.entry_id "
                    "AND x.group_id=m.group_id AND x.role='cropped' AND x.id<>m.id)", (r["id"],))]
                entries.append((r, meds))
            n_media = sum(len(meds) for _, meds in entries)
            section_start()
            put_section("아이 일기", "diary-kid", f"{len(rows)}일 · 사진 {n_media}장")
            for r, meds in entries:
                put_entry(r["diary_date"], f"{r['diary_date']}  {r['title'] or ''}".rstrip(),
                          r["note"], meds, SEC_STYLE["diary-kid"][2])

    if "diary-parents" in modules:
        rows = db.query("SELECT * FROM diary_parents_entries WHERE deleted_at IS NULL AND diary_date BETWEEN ? AND ? "
                        "ORDER BY diary_date", (date_from, date_to))
        if rows:
            entries = []
            for r in rows:
                meds = [m["rel_path"] for m in db.query(
                    "SELECT rel_path FROM diary_parents_media WHERE entry_id=? AND kind IN ('photo','video')", (r["id"],))]
                entries.append((r, meds))
            n_media = sum(len(meds) for _, meds in entries)
            section_start()
            put_section("엄마아빠 일기", "diary-parents", f"{len(rows)}일 · 사진 {n_media}장")
            for r, meds in entries:
                hdr = f"{r['diary_date']}  {r['author'] or ''}  {r['title'] or ''}"
                put_entry(r["diary_date"], " ".join(hdr.split()), r["body"], meds, SEC_STYLE["diary-parents"][2])

    if "board" in modules:
        rows = db.query("SELECT * FROM board_posts WHERE deleted_at IS NULL AND substr(posted_at,1,10) BETWEEN ? AND ? "
                        "ORDER BY posted_at", (date_from, date_to))
        if rows:
            entries = []
            for r in rows:
                meds = [m["rel_path"] for m in db.query("SELECT rel_path FROM board_media WHERE post_id=?", (r["id"],))]
                entries.append((r, meds))
            n_media = sum(len(meds) for _, meds in entries)
            section_start()
            put_section("가족 게시판", "board", f"{len(rows)}일 · 사진 {n_media}장")
            for r, meds in entries:
                put_entry(r["posted_at"][:10], f"{r['posted_at'][:10]}  {r['author'] or ''}".rstrip(),
                          r["body"], meds, SEC_STYLE["board"][2])

    cv.showPage()
    cv.save()
    pdf = buf.getvalue()

    ts = utils.now_iso()[:19].replace("-", "").replace(":", "").replace("T", "-")
    rel = f"exports/연간앨범 내보내기 {ts}-{date_from}-{date_to}_Album.pdf"
    fp = config.FILES_DIR / rel
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_bytes(pdf)
    with db.tx() as c:
        cur = c.execute("INSERT INTO album_exports(date_from, date_to, modules, rel_path, bytes, status, created_at) "
                        "VALUES (?,?,?,?,?,?,?)",
                        (date_from, date_to, ",".join(modules), rel, len(pdf), "done", utils.now_iso()))
        eid = cur.lastrowid
    return {"id": eid, "rel_path": rel, "bytes": len(pdf)}


@router.get("/export/{eid}/download")
def download(eid: int):
    row = db.query_one("SELECT rel_path FROM album_exports WHERE id=?", (eid,))
    if not row:
        raise HTTPException(404, "export not found")
    try:
        return utils.file_response(row["rel_path"], "application/pdf", filename=os.path.basename(row["rel_path"]))
    except FileNotFoundError:
        raise HTTPException(404, "file missing")


@router.delete("/export/{eid}")
def delete_export(eid: int):
    """내보내기 이력 삭제 — PDF 파일 + 행 함께 삭제."""
    row = db.query_one("SELECT rel_path FROM album_exports WHERE id = ?", (eid,))
    if not row:
        raise HTTPException(404, "export not found")
    utils.delete_file(row["rel_path"])
    with db.tx() as c:
        c.execute("DELETE FROM album_exports WHERE id = ?", (eid,))
    return {"ok": True, "deleted": eid}


@router.get("/exports")
def list_exports():
    return {"exports": [dict(r) for r in db.query("SELECT * FROM album_exports ORDER BY created_at DESC LIMIT 50")]}
