# -*- coding: utf-8 -*-
"""모듈 12 여행 PDF 내보내기(§7 C-11) — 일정 + 사진.

reportlab + Paperlogy(앨범과 동일 폰트 등록 재사용). 표지 → 날짜별 일정 → 사진.
폰트에 없는 글리프(이모지·한자)는 공백으로 렌더되므로 문자열은 한글·ASCII만 사용한다.
"""
from __future__ import annotations

import io
import re

from .. import config, db, utils
from ..modules import settings as _settings
from ..modules.album import _register_fonts

_CAT_LABEL = {"sight": "관람", "food": "식사", "stay": "숙소", "transit": "이동", "etc": "기타"}


def _clean(s: str) -> str:
    """PDF 폰트에 없는 문자(이모지 등)는 공백으로 — NUL·한자 방지."""
    if not s:
        return ""
    s = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF]", " ", str(s))
    s = re.sub(r"[\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def build_trip_pdf(tid: int) -> tuple[bytes, str]:
    """여행 1건을 PDF로 생성해 exports/ 에 저장 → (바이트, rel_path)."""
    row = db.query_one("SELECT * FROM trips WHERE id=?", (tid,))
    if not row:
        raise FileNotFoundError("여행을 찾을 수 없습니다")
    trip = dict(row)
    acts = [dict(a) for a in db.query(
        "SELECT * FROM trip_activities WHERE trip_id=? ORDER BY day_index, sort_order, id", (tid,))]
    photos = [dict(p) for p in db.query(
        "SELECT * FROM trip_photos WHERE trip_id=? ORDER BY sort_order, id", (tid,))]
    places = [dict(p) for p in db.query(
        "SELECT * FROM trip_places WHERE trip_id=? ORDER BY date, sort_order, id", (tid,))]
    checklist = [dict(c) for c in db.query(
        "SELECT * FROM trip_checklist WHERE trip_id=? ORDER BY sort_order, id", (tid,))]

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib.colors import HexColor
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Paragraph
    from reportlab.lib.styles import ParagraphStyle

    f_body, f_med, f_bold = _register_fonts()
    W, H = A4
    M = 18 * mm
    ink, sub, accent = HexColor("#5d4037"), HexColor("#8a7a70"), HexColor("#e8a2b4")

    class NumberedCanvas(canvas.Canvas):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self._saved = []

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved)
            for state in self._saved:
                self.__dict__.update(state)
                if self._pageNumber > 1:
                    self.setFont(f_body, 8)
                    self.setFillColor(sub)
                    self.drawCentredString(W / 2, 12 * mm, f"{self._pageNumber - 1} / {total - 1}")
                super().showPage()
            super().save()

    buf = io.BytesIO()
    cv = NumberedCanvas(buf, pagesize=A4)
    cv.setTitle(_clean(trip.get("title") or "여행"))

    def para(text, font=f_body, size=10, color=ink, leading=None):
        st = ParagraphStyle("p", fontName=font, fontSize=size, leading=leading or size + 4, textColor=color)
        return Paragraph(_clean(text).replace("&", "&amp;") or " ", st)

    def draw_para(p, x, y, w):
        wdt, hgt = p.wrap(w, H)
        p.drawOn(cv, x, y - hgt)
        return hgt

    # ── 표지 ──
    cv.setFillColor(accent)
    cv.rect(0, H - 26 * mm, W, 26 * mm, stroke=0, fill=1)
    cv.setFillColor(HexColor("#ffffff"))
    cv.setFont(f_bold, 11)
    cv.drawString(M, H - 16 * mm, "MY FAMILY PORTAL - TRAVEL")
    cv.setFillColor(ink)
    cv.setFont(f_bold, 24)
    cv.drawString(M, H - 52 * mm, _clean(trip.get("title") or "여행")[:40])
    meta = []
    if trip.get("start_date"):
        meta.append(f"{trip['start_date']} ~ {trip.get('end_date') or trip['start_date']}")
    if trip.get("cities"):
        meta.append(_clean(trip["cities"]))
    if trip.get("regions"):
        meta.append(_clean(trip["regions"]))
    if trip.get("transport"):
        meta.append(f"수단: {_clean(trip['transport'])}")
    if trip.get("lodging"):
        meta.append(f"숙소: {_clean(trip['lodging'])}")
    if trip.get("total_cost"):
        meta.append(f"총 경비: {int(trip['total_cost']):,}원")
    y = H - 68 * mm
    for line in meta:
        cv.setFont(f_med, 12)
        cv.setFillColor(sub)
        cv.drawString(M, y, _clean(line))
        y -= 8 * mm
    if trip.get("notes"):
        y -= 4 * mm
        y -= draw_para(para(trip["notes"], size=10, color=sub), M, y, W - 2 * M)
    cv.showPage()

    # ── 날짜별 일정 (웹 인쇄와 같은 카드·밴드 스타일) ──
    card_fill = HexColor("#fff8f0")
    band_fill = HexColor("#fde8ee")
    accent_dark = HexColor("#c96f8a")
    days: dict = {}
    for a in acts:
        days.setdefault(a.get("date") or f"day{a.get('day_index')}", []).append(a)
    y = H - M

    def header_bar(text, size=14, gap_before=12, gap_after=8):
        """밴드 배경 + 왼쪽 액센트 바를 단 섹션 헤더. y를 헤더 아래로 이동.
        gap_before: 이전 내용 → 밴드 위(mm), gap_after: 밴드 아래 → 첫 내용(mm)."""
        nonlocal y
        if y < M + 18 * mm:
            cv.showPage()
            y = H - M
        y -= gap_before * mm
        cv.setFillColor(band_fill)
        cv.roundRect(M, y - 8.5 * mm, W - 2 * M, 9 * mm, 2.5 * mm, stroke=0, fill=1)
        cv.setFillColor(accent)
        cv.roundRect(M, y - 8.5 * mm, 3.5 * mm, 9 * mm, 1.5 * mm, stroke=0, fill=1)
        cv.setFont(f_bold, size)
        cv.setFillColor(ink)
        cv.drawString(M + 8 * mm, y - 6 * mm, text)
        y -= 8.5 * mm + gap_after * mm

    def card_row(text, indent=0, size=11, font=f_body, color=ink, gap=2.2):
        nonlocal y
        if y < M + 14 * mm:
            cv.showPage()
            y = H - M
        y -= draw_para(para(text, font=font, size=size, color=color), M + indent, y, W - 2 * M - indent)
        y -= gap * mm

    def pdf_section(key, title, lines):
        if not lines:
            return
        header_bar(title, gap_before=_settings.trip_pdf_header_gap(key, "before"),
                   gap_after=_settings.trip_pdf_header_gap(key, "after"))
        for line in lines:
            card_row(line, indent=4, size=10.5, gap=2.2)

    def render_schedule():
        nonlocal y
        header_bar("| 일정", gap_before=_settings.trip_pdf_header_gap("schedule", "before"),
                   gap_after=_settings.trip_pdf_header_gap("schedule", "after"))
        _first_day = True
        for dkey, items in days.items():
            label = dkey if "-" in dkey else f"{dkey}일차"
            if (not _first_day and y < M + 36 * mm) or y < M + 24 * mm:
                cv.showPage()
                y = H - M
            elif not _first_day:
                y -= _settings.trip_pdf_date_gap_before() * mm
            _first_day = False
            cv.setFont(f_bold, 12)
            cv.setFillColor(accent_dark)
            cv.drawString(M + 4 * mm, y, label)
            y -= _settings.trip_pdf_date_gap_after() * mm
            for a in items:
                head = " ".join(x for x in [a.get("time_slot") or "", _CAT_LABEL.get(a.get("category"), ""),
                                            _clean(a.get("title") or "")] if x)
                if a.get("price"):
                    head += f"  ({int(a['price']):,}원)"
                card_row(head, indent=4, font=f_med, size=11, gap=1.2)
                if a.get("detail"):
                    card_row(a["detail"], indent=8, size=10, color=sub, gap=1.2)
                if a.get("place_link"):
                    card_row(a["place_link"], indent=8, size=9, color=sub, gap=2.2)
        if not acts:
            card_row("일정 기록이 없습니다.", indent=4, color=sub)

    renderers = {
        "schedule": render_schedule,
        "food": lambda: pdf_section("food", "| 맛집", [f"{p.get('date') or ''}  {p.get('title') or ''}"
                                               f"{f"  ({int(p['price']):,}원)" if p.get('price') else ''}"
                                               f"{'  — ' + p['detail'] if p.get('detail') else ''}"
                                               for p in places if p.get("kind") == "food"]),
        "stay": lambda: pdf_section("stay", "| 숙소", [f"{p.get('date') or ''}  {p.get('title') or ''}"
                                               f"{f"  ({int(p['price']):,}원)" if p.get('price') else ''}"
                                               f"{'  — ' + p['detail'] if p.get('detail') else ''}"
                                               for p in places if p.get("kind") == "stay"]),
        "checklist": lambda: pdf_section("checklist", "| 준비물 체크리스트",
                                         [f"{'[x]' if c.get('done') else '[ ]'}  {c.get('label') or ''}" for c in checklist]),
    }
    for _key in _settings.trip_pdf_section_order():
        if _key in renderers:
            renderers[_key]()
    cv.showPage()

    # ── 사진 ──
    if photos:
        y = H - M
        cv.setFillColor(band_fill)
        cv.roundRect(M, y - 8.5 * mm, W - 2 * M, 9 * mm, 2.5 * mm, stroke=0, fill=1)
        cv.setFillColor(accent)
        cv.roundRect(M, y - 8.5 * mm, 3.5 * mm, 9 * mm, 1.5 * mm, stroke=0, fill=1)
        cv.setFont(f_bold, 14)
        cv.setFillColor(ink)
        cv.drawString(M + 8 * mm, y - 6 * mm, f"| 사진 ({len(photos)}장)")
        y -= 16 * mm
        for p in photos:
            fp = utils.abs_path(p["rel_path"])
            if not fp.exists():
                continue
            if y < M + 62 * mm:
                cv.showPage()
                y = H - M
            try:
                ir = ImageReader(str(fp))
                iw, ih = ir.getSize()
                box_w, box_h = W - 2 * M, 58 * mm
                scale = min(box_w / iw, box_h / ih)
                cv.drawImage(ir, M, y - box_h, width=iw * scale, height=ih * scale, preserveAspectRatio=True, mask="auto")
            except Exception:  # noqa: BLE001 — 손상 파일은 건너뜀
                continue
            y -= box_h + 3 * mm
            if p.get("caption"):
                y -= draw_para(para(p["caption"], size=9, color=sub), M, y, W - 2 * M)
                y -= 3 * mm
        cv.showPage()

    cv.save()
    pdf = buf.getvalue()
    ts = utils.now_iso()[:19].replace("-", "").replace(":", "").replace("T", "-")
    rel = f"exports/여행 내보내기 {ts}-{tid}_Trip.pdf"
    fp = config.FILES_DIR / rel
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_bytes(pdf)
    return pdf, rel
