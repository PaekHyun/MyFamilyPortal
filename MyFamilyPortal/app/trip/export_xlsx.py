"""모듈 12 — 여행 엑셀 내보내기.

`xlsx_import.parse_domestic/parse_overseas`가 읽을 수 있는 형식으로 내보낸다:
- 시트명 = 여행 제목(연도·날짜범위가 있으면 그대로, 없으면 그리드 날짜로 판정).
- 1행: 날짜 헤더(datetime 셀), 시간열은 A열.
- 활동 셀: 첫 줄=제목, 이후 줄=상세, 링크·"N원"은 파서가 추출.
- 하단 구역: '준비물' 헤더 + 열 제목 행(B=맛집·D=숙소·F~H=경비·I=메모).
"""
from __future__ import annotations

import io
import re
from datetime import date as _date, datetime as _dt

import openpyxl

from .. import db, utils


def _cell_text(a: dict) -> str:
    parts = [a.get("title") or ""]
    if a.get("detail"):
        parts.append(a["detail"])
    if a.get("place_link"):
        parts.append(a["place_link"])
    if a.get("price"):
        parts.append(f"{int(a['price']):,}원")
    return "\n".join(p for p in parts if p)


def build_export_bytes(tid: int) -> bytes:
    t = db.query_one("SELECT * FROM trips WHERE id=?", (tid,))
    if not t:
        raise LookupError("trip not found")
    acts = [dict(r) for r in db.query("SELECT * FROM trip_activities WHERE trip_id=? ORDER BY date, time_slot, sort_order, id", (tid,))]
    places = [dict(r) for r in db.query("SELECT * FROM trip_places WHERE trip_id=? ORDER BY sort_order, id", (tid,))]
    costs = [dict(r) for r in db.query("SELECT * FROM trip_costs WHERE trip_id=? ORDER BY sort_order, id", (tid,))]
    checklist = [dict(r) for r in db.query("SELECT * FROM trip_checklist WHERE trip_id=? ORDER BY sort_order, id", (tid,))]
    weather = {r["date"]: r["weather"] for r in db.query(
        "SELECT date, weather FROM trip_weather WHERE trip_id=?", (tid,))}

    start = _date.fromisoformat(t["start_date"])
    end = _date.fromisoformat(t["end_date"] or t["start_date"])
    dates = sorted({start, end} | {_date.fromisoformat(a["date"]) for a in acts if a.get("date")})

    wb = openpyxl.Workbook()
    ws = wb.active
    # 시트명(31자 제한): 제목 그대로 — 연도·날짜범위가 포함되면 파서가 명시적으로 판정한다.
    # Excel 시트명에 금지된 문자(/ \ ? * [ ] :)는 공백으로 바꿔야 저장 시 예외가 나지 않는다.
    ws.title = re.sub(r"[/\\?*\[\]:]", " ", t["title"] or "여행")[:31].strip() or "여행"
    # 1행: 날짜 헤더
    ws.cell(row=1, column=1, value="시간")
    for j, d in enumerate(dates):
        ws.cell(row=1, column=2 + j, value=_dt(d.year, d.month, d.day))
    # 날씨 행
    if weather:
        ws.cell(row=2, column=1, value="날씨")
        for j, d in enumerate(dates):
            if d.isoformat() in weather:
                ws.cell(row=2, column=2 + j, value=weather[d.isoformat()])
    # 시간 슬롯별 행
    slots = sorted({a.get("time_slot") or "" for a in acts})
    r = 3 if weather else 2
    for slot in slots:
        ws.cell(row=r, column=1, value=slot or None)
        for j, d in enumerate(dates):
            cell_acts = [a for a in acts if a.get("date") == d.isoformat()
                         and (a.get("time_slot") or "") == slot]
            if cell_acts:
                ws.cell(row=r, column=2 + j, value="\n\n".join(_cell_text(a) for a in cell_acts))
        r += 1
    # 하단 구역
    r += 1
    ws.cell(row=r, column=1, value="준비물")
    r += 1
    for col, label in ((1, "준비물"), (2, "날짜"), (3, "맛집"), (4, "날짜"),
                       (5, "숙소"), (6, "날짜"), (7, "경비"), (8, "금액"), (9, "메모")):
        ws.cell(row=r, column=col, value=label)
    r += 1
    memo_lines = [ln for ln in (t["memo"] or "").splitlines() if ln.strip()]
    n = max(len(checklist), len(places), len(costs), len(memo_lines))
    foods = [p for p in places if p["kind"] == "food"]
    stays = [p for p in places if p["kind"] == "stay"]
    for i in range(n):
        if i < len(checklist):
            ws.cell(row=r, column=1, value=checklist[i]["label"])
        if i < len(foods):
            ws.cell(row=r, column=2, value=foods[i]["date"])
            ws.cell(row=r, column=3, value=_cell_text(foods[i]))
        if i < len(stays):
            ws.cell(row=r, column=4, value=stays[i]["date"])
            ws.cell(row=r, column=5, value=_cell_text(stays[i]))
        if i < len(costs):
            ws.cell(row=r, column=6, value=costs[i].get("date"))
            ws.cell(row=r, column=7, value=costs[i]["title"])
            ws.cell(row=r, column=8, value=costs[i]["amount"])
        if i < len(memo_lines):
            ws.cell(row=r, column=9, value=memo_lines[i])
        r += 1
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
