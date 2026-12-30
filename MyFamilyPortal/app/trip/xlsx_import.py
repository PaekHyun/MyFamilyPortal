# -*- coding: utf-8 -*-
"""모듈 12 — 여행 xlsx 임포트 (국내: 시트=여행 / 해외: 파일=여행).

설계: docs/Module12-여행.md §5, §11(확인 1·3·7). 자유 텍스트 그리드는 **최선 파싱**(임포트는 보조, 수동 보정이 주).
- 국내 `P:/여행 일정표.xlsx`: 시트 1개 = 여행 1건. 시트명에 연도·날짜범위·목적지(예 "2024. 1.1 ~1.5제주여행").
  그리드 = 날짜 헤더행(『1월 1일』·『2025. 05. 02』·datetime) × 시간열(HH:MM) × 활동 셀(장소+링크+요금 자유 텍스트).
  시트마다 헤더 행 위치가 다름(요일·날짜·날씨·기온 행이 껴 있음) →_programmatic_ 탐지.
- 해외 `P:/파리여행일정_2019-190718_일정추가-1.xlsx`: 파일 1개 = 여행 1건. 『일정』시트 = 그리드, 연도는 파일명(2019).
  『비용』·『준비물』·『가는 방법들 모음』시트는 기본 모듈에선 건너뜀(§7 A~E는 기본 완성 후).
등록은 멱등: source='xlsx' + (title, start_date) 중복 시 건너뜀(force=True면 기존 xlsx 여행 삭제 후 재생성).
"""
from __future__ import annotations

import json
import re
from datetime import date as _date, datetime as _dt, time as _time, timedelta
from pathlib import Path

import openpyxl

from .. import db, utils
from ..modules.trips import _CITY_SEED

_URL_RE = re.compile(r"https?://\S+")

# 도시별 base 이름(접미어 제거) — 시트명에서 목적지 매칭용. (canonical, base)
def _city_base(name: str) -> str:
    b = re.sub(r"(특별자치시|특별자치도|광역시|특별시)$", "", name)
    b = re.sub(r"[시군구]$", "", b)
    return b

_CITY_BASE_MAP = [(name, _city_base(name)) for (name, _r, _la, _lo, _t) in _CITY_SEED]


def _clean(v) -> str:
    if v is None:
        return ""
    s = str(v).replace("_x000D_", " ").replace("\r", " ")
    return s.strip()


def _is_date(v, year: int | None = None):
    """셀 → date. 『M월 D일』은 연도 없으면 sheet 연도 사용. 시간 셀·Excel 아티팩트는 None."""
    if v is None:
        return None
    if isinstance(v, _dt):
        if v.date().year <= 1900:
            return None                      # 1900-01-01 기준 시간 셀
        return v.date()
    if isinstance(v, _date):
        return v
    if isinstance(v, _time):
        return None
    s = _clean(v)
    m = re.match(r"^(\d{1,2})월\s*(\d{1,2})일", s)
    if m:
        if not year:
            return None
        try:
            return _date(year, int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None
    m = re.match(r"^(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})", s)
    if m:
        try:
            return _date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        try:
            return _date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    # 『M. D』/『M.D』(+요일접미 선택) — 예: "5. 31", "2. 9 월", "4. 3 금" → 시트 연도 사용
    if year:
        m = re.match(r"^(\d{1,2})\.\s*(\d{1,2})(?:\s*[월화수목금토일])?\s*$", s)
        if m:
            try:
                return _date(year, int(m.group(1)), int(m.group(2)))
            except ValueError:
                pass
        # 연도 오타/추가 앞자리(예: "20205. 6. 5") → 월·일만 취하고 + 시트 연도
        m = re.match(r"^\d{3,}\.\s*(\d{1,2})\.\s*(\d{1,2})(?:\s*[월화수목금토일])?\s*$", s)
        if m:
            try:
                return _date(year, int(m.group(1)), int(m.group(2)))
            except ValueError:
                pass
    return None


def _is_time(v):
    """셀 → 'HH:MM'. 시간 셀이 아니면 None(Excel 영시간 1900-01-01 00:00도 None)."""
    if v is None:
        return None
    if isinstance(v, _time):
        return v.strftime("%H:%M")
    if isinstance(v, _dt):
        if v.date().year <= 1900:            # Excel 시간 셀(1900-01-01 기준)
            return None if (v.hour, v.minute) == (0, 0) else v.strftime("%H:%M")
        return None if (v.hour, v.minute) == (0, 0) else v.strftime("%H:%M")
    s = _clean(v)
    m = re.match(r"^(\d{1,2}):(\d{2})(?::\d{2})?$", s)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        if h <= 23 and mi <= 59:
            return f"{h:02d}:{mi:02d}"
    return None


def _classify(text: str) -> str:
    """활동 셀 텍스트 → 카테고리(숙박>이동>식당>관광). 최선 추정, 수동 보정 전제."""
    t = text
    if re.search(r"숙소|호텔|체크인|체크아웃|민박|펜션|모텔|게스트하우스|호스텔|숙박|호텔 도착", t):
        return "stay"
    if re.search(r"기차|KTX|SRT|버스|비행기|항공|공항|역\b|출발|도착|렌터카|렌카|탑승|하차| ferry|배$", t):
        return "transit"
    if re.search(r"식당|식사|맛집|조식|점심|저녁|간식|카페|cafe|레스토랑|분식|고깃집|먹|빵|디저트", t):
        return "food"
    return "sight"


def _title_detail(raw) -> tuple[str, str | None, str | None, int | None]:
    """셀 값 → (title, detail, place_link). 줄바꿈 기준 첫 줄=title, 나머지=detail.

    Excel Alt+Enter 줄바꿈은 openpyxl이 '\\r' 또는 리터럴 '_x000D_'로 줄 수 있어
    둘 다 실제 줄바꿈으로 정규화한다(이전엔 _x000D_가 제목에 그대로 남아 일정에 보였다).
    """
    s = str(raw).replace("_x000D_", "\n").replace("\r\n", "\n").replace("\r", "\n")
    lines = [l.strip() for l in s.split("\n") if l.strip() and l.strip() != "_x000D_"]
    if not lines:
        return "", None, None, None
    full = "\n".join(lines)
    title = lines[0][:90]
    detail = "\n".join(lines[1:]) if len(lines) > 1 else None
    m = _URL_RE.search(full)
    price = None
    pm = re.search(r"([\d,]+)\s*원", full)
    if pm:
        try:
            price = int(pm.group(1).replace(",", ""))
        except ValueError:
            price = None
    return title, detail, (m.group(0) if m else None), price


def _detect_grid(rows, year: int | None):
    """그리드 탐지 → {hdr_ri, col_to_date, time_col}. 실패 시 None.
    - 날짜 헤더행: 날짜로 해석되는 셀이 가장 많은 행(>=2).
    - 시간열: 헤더 아래에서 시간 셀이 가장 많은 열(첫 날짜열 왼쪽 우선)."""
    best_n, best = 0, None
    for ri, row in enumerate(rows):
        ctd = {}
        for ci, v in enumerate(row):
            d = _is_date(v, year)
            if d:
                ctd[ci] = d
        if len(ctd) > best_n:
            best_n, best = len(ctd), (ri, ctd)
    if best is None or best_n < 2:
        return None
    hdr_ri, col_to_date = best
    date_cols = sorted(col_to_date)

    def time_count(ci):
        return sum(1 for row in rows[hdr_ri + 1:] if ci < len(row) and _is_time(row[ci]))

    time_col, best_tc = None, 0
    for ci in range(0, date_cols[0] + 1):        # 시간열은 첫 날짜열 이하(보통 왼쪽)
        c = time_count(ci)
        if c > best_tc:
            best_tc, time_col = c, ci
    if best_tc == 0:                              # 폴백: 전체 열
        width = max((len(r) for r in rows), default=0)
        for ci in range(width):
            c = time_count(ci)
            if c > best_tc:
                best_tc, time_col = c, ci
    return {"hdr_ri": hdr_ri, "col_to_date": col_to_date, "time_col": time_col if best_tc else None}


def _extract_activities(rows, grid) -> list[dict]:
    col_to_date, time_col, hdr_ri = grid["col_to_date"], grid["time_col"], grid["hdr_ri"]
    date_cols = sorted(col_to_date)
    day_idx = {ci: i + 1 for i, ci in enumerate(date_cols)}
    # 하단 구역(헤더 행 '준비물'부터)은 일정이 아니다 — 제외
    stop_ri = _find_bottom_header(rows)
    if stop_ri is None:
        stop_ri = len(rows)
    acts, order = [], 0
    for ri in range(hdr_ri + 1, stop_ri):
        row = rows[ri]
        ts = _is_time(row[time_col]) if (time_col is not None and time_col < len(row)) else None
        for ci in date_cols:
            if ci >= len(row):
                continue
            raw = row[ci]
            if raw is None or _clean(raw) == "":
                continue
            title, detail, link, price = _title_detail(raw)
            if not title:
                continue
            order += 1
            acts.append({
                "day_index": day_idx[ci], "date": col_to_date[ci].isoformat(),
                "time_slot": ts, "category": _classify(title + " " + (detail or "")),
                "title": title, "detail": detail, "place_link": link, "price": price, "sort_order": order,
            })
    return acts


def _extract_weather(rows, grid) -> dict[str, str]:
    """날씨/기온 행 탐지 → {date_iso: '맑음 18~24도'}.

    첫 셀이 '날씨'·'기온'을 포함하고 시간열 셀이 비어 있는 행에서,
    날짜열 값들을 날짜별 메모로 수집한다. 없으면 빈 dict.
    """
    if not grid:
        return {}
    col_to_date, time_col = grid["col_to_date"], grid["time_col"]
    out: dict[str, str] = {}
    for row in rows:
        first = _clean(row[0]) if row else ""
        if "날씨" not in first and "기온" not in first:
            continue
        if time_col is not None and time_col < len(row) and _is_time(row[time_col]):
            continue
        for ci, d in col_to_date.items():
            if ci < len(row):
                v = _clean(row[ci])
                if v:
                    out[d.isoformat()] = v
    return out


def _find_bottom_header(rows) -> int | None:
    """하단 구역 구간 헤더 행(A열 '준비물') 인덱스. 열 위치 기준 파싱의 기준점."""
    for ri, row in enumerate(rows):
        if row and _clean(row[0]).startswith("준비물"):
            return ri
    return None


def _bottom_data_start(rows) -> int | None:
    """하단 구역 데이터 첫 행. 2행 헤더(구간 제목 행 + 열 제목 행)면 +2, 구형 1행 헤더면 +1."""
    hdr = _find_bottom_header(rows)
    if hdr is None or hdr + 1 >= len(rows):
        return hdr
    sub = rows[hdr + 1]
    cells = [_clean(v) for v in (sub or [])]
    if (len(cells) > 1 and cells[1] in ("일정", "날짜")) or (len(cells) > 2 and cells[2] in ("맛집", "이름")):
        return hdr + 2
    return hdr + 1


def _extract_checklist(rows) -> list[str]:
    """하단 구역 A열(준비물) 파싱 → 항목 리스트. 헤더 행 아래 A열 값이 있는 행을 수집한다."""
    start = _bottom_data_start(rows)
    if start is None:
        return []
    out = []
    for row in rows[start:]:
        first = _clean(row[0]) if row else ""
        if first and first not in ("준비물", "항목"):
            out.append(first[:80])
    return out


def _extract_places(rows, year: int | None) -> list[dict]:
    """하단 구역 열 위치 기준 파싱 → [{kind, date, title, ...}].

    헤더 행 아래: B·C열 = 맛집(날짜 | 이름), D·E열 = 숙소(날짜 | 이름).
    열 위치만으로 구분하므로 이름이 '맛집'·'숙소'여도 문제없다. 시간은 쓰지 않는다.
    """
    start = _bottom_data_start(rows)
    if start is None:
        return []
    out = []
    for row in rows[start:]:
        for kind, date_ci, name_ci in (("food", 1, 2), ("stay", 3, 4)):
            if len(row) <= name_ci or row[name_ci] is None:
                continue
            dt = _is_date(row[date_ci], year) if len(row) > date_ci else None
            title, detail, link, price = _title_detail(row[name_ci])
            if title:
                out.append({"kind": kind, "date": dt.isoformat() if dt else None, "title": title,
                            "detail": detail, "place_link": link, "price": price, "sort_order": len(out)})
    return out


def _extract_costs(rows, year: int | None) -> list[dict]:
    """하단 구역 F·G·H열(경비) 파싱 → [{date(선택), title, amount}].

    F열 날짜(없으면 None), G열 내용, H열 경비(원). 날짜 없는 경비도 등록한다.
    """
    start = _bottom_data_start(rows)
    if start is None:
        return []
    out = []
    for row in rows[start:]:
        if len(row) <= 6 or row[6] is None or row[7] is None:
            continue
        title = _clean(row[6])
        try:
            amount = int(str(row[7]).replace(",", "").replace("원", "").strip())
        except Exception:  # noqa: BLE001
            continue
        if not title or amount <= 0:
            continue
        dt = _is_date(row[5], year) if len(row) > 5 else None
        out.append({"date": dt.isoformat() if dt else None, "title": title[:80],
                    "amount": amount, "sort_order": len(out)})
    return out


def _extract_memo(rows) -> str | None:
    """하단 구역 I열(메모) 파싱 → 줄바꿈으로 합친 메모 문자열(없으면 None).

    I열은 메모 전용이라 각 행의 값이 한 줄씩 누적된다(빈 행은 무시).
    """
    start = _bottom_data_start(rows)
    if start is None:
        return None
    lines = []
    for row in rows[start:]:
        if len(row) > 8 and row[8] is not None:
            v = _clean(row[8])
            if v and v not in ("메모", "내용"):
                lines.append(v)
    return "\n".join(lines) if lines else None


def _match_cities(text: str) -> list[str]:
    found = []
    for canon, base in _CITY_BASE_MAP:
        if base and len(base) >= 2 and base in text:
            found.append(canon)
    # 긴 base 우선(예: '서귀포'가 '서귀'보다 구체적), 중복 제거
    seen, out = set(), []
    for c in sorted(found, key=len, reverse=True):
        if c not in seen:
            seen.add(c); out.append(c)
    return out


def _parse_sheet_meta(name: str) -> dict:
    """시트명 → {year, start, end, cities, title}."""
    info = {"year": None, "start": None, "end": None, "cities": [], "explicit": False,
            "title": re.sub(r"\s+", " ", name).strip()}
    s = name
    m = re.search(r"(20\d{2})", s)
    if m:
        info["year"] = int(m.group(1))
    # 날짜범위: "1.1 ~1.5" / "10. 2 ~ 10.11" / "4. 30 ~ 5.4" / "07. 29 ~ 08.06"
    m = re.search(r"(\d{1,2})\.\s*(\d{1,2})\s*~\s*(?:(\d{1,2})\.\s*)?(\d{1,2})", s)
    if m and info["year"]:
        y, sm, sd = info["year"], int(m.group(1)), int(m.group(2))
        em = int(m.group(3)) if m.group(3) else sm
        ed = int(m.group(4))
        try:
            info["start"] = _date(y, sm, sd)
            info["end"] = _date(y, em, ed)
            info["explicit"] = True
        except ValueError:
            pass
    # 연도+월만(날 없음): "2025년 2월" / "2025. 05. 전주군산"
    if info["start"] is None and info["year"]:
        m = re.search(r"20\d{2}\s*년?\s*(\d{1,2})\s*월", s)
        if not m:
            m = re.search(r"20\d{2}\.\s*(\d{1,2})\.\s*(?=[가-힣]|$)", s)
        if m:
            try:
                info["start"] = _date(info["year"], int(m.group(1)), 1)
            except ValueError:
                pass
    info["cities"] = _match_cities(s)
    return info


def _register_trip(trip: dict, force: bool = False) -> tuple[str, int | None]:
    """trip dict → DB 등록. ('created'/'skipped'/'replaced', trip_id). 멱등: source='xlsx'+title+start."""
    title, start = trip["title"], trip["start"]
    if not title or not start:
        return ("skipped", None)
    ex = db.query_one("SELECT id, locked FROM trips WHERE title=? AND start_date=?", (title, start.isoformat()))
    if ex:
        if ex["locked"]:
            return ("skipped", ex["id"])
        # 잠금이 꺼진 기존 여행(수동 빈 일정 포함)은 덮어쓴다.
        photos = db.query("SELECT rel_path, thumb_path FROM trip_photos WHERE trip_id=?", (ex["id"],))
        with db.tx() as c:                       # 기존 여행 삭제(사진 파일 포함)
            c.execute("DELETE FROM trips WHERE id=?", (ex["id"],))
        for ph in photos:
            for rel in (ph["rel_path"], ph["thumb_path"]):
                if rel:
                    utils.delete_file(rel)
    cities = trip.get("cities") or []
    members = trip.get("members") or []
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO trips(title, start_date, end_date, trip_type, regions, cities, transport, "
            "lodging, total_cost, members, notes, memo, source, locked, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (title, start.isoformat(), (trip.get("end") or start).isoformat(),
             trip.get("trip_type", "domestic"), trip.get("regions"),
             json.dumps(cities, ensure_ascii=False), trip.get("transport"),
             trip.get("lodging"), trip.get("total_cost"),
             json.dumps(members, ensure_ascii=False), trip.get("notes"), trip.get("memo"),
             "xlsx", 1, utils.now_iso()))
        tid = cur.lastrowid
        for d, w in (trip.get("weather") or {}).items():
            c.execute("INSERT OR REPLACE INTO trip_weather(trip_id, date, weather) VALUES (?,?,?)", (tid, d, w))
        for i, pl in enumerate(trip.get("places") or []):
            c.execute("INSERT INTO trip_places(trip_id, kind, date, title, detail, place_link, price, sort_order, created_at) "
                      "VALUES (?,?,?,?,?,?,?,?,?)",
                      (tid, pl["kind"], pl["date"], pl["title"], pl.get("detail"), pl.get("place_link"),
                       pl.get("price"), pl.get("sort_order", i), utils.now_iso()))
        for i, co in enumerate(trip.get("costs") or []):
            c.execute("INSERT INTO trip_costs(trip_id, date, title, amount, sort_order, created_at) VALUES (?,?,?,?,?,?)",
                      (tid, co.get("date"), co["title"], co["amount"], co.get("sort_order", i), utils.now_iso()))
        for i, label in enumerate(trip.get("checklist") or []):
            c.execute("INSERT INTO trip_checklist(trip_id, label, done, sort_order, created_at) VALUES (?,?,?,?,?)",
                      (tid, label, 0, i, utils.now_iso()))
        for a in trip.get("activities", []):
            c.execute(
                "INSERT INTO trip_activities(trip_id, day_index, date, time_slot, category, title, "
                "detail, place_link, price, sort_order, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (tid, a.get("day_index"), a.get("date"), a.get("time_slot"), a.get("category", "etc"),
                 a["title"], a.get("detail"), a.get("place_link"), a.get("price"),
                 a.get("sort_order", 0), utils.now_iso()))
    return ("created", tid)


def _regions_from_cities(cities: list[str]) -> str | None:
    reg = {}
    for (name, rname, _la, _lo, _t) in _CITY_SEED:
        if name in cities:
            reg[rname] = reg.get(rname, 0) + 1
    return ",".join(reg) if reg else None


# ── 국내: 시트 = 여행 ──────────────────────────────
def parse_domestic(path: str | Path) -> list[dict]:
    wb = openpyxl.load_workbook(str(path), data_only=True)
    trips = []
    for ws in wb.worksheets:
        if "준비물" in ws.title:
            # 준비물 시트는 일정표 밑에 오는 체크리스트 구역 — 직전 여행(일정 시트)에 붙인다.
            items = []
            for r in ws.iter_rows(values_only=True):
                for v in r:
                    if v and _clean(v) and _clean(v) != "준비물 항목":
                        items.append(_clean(v)[:80])
                        break
            if trips and items:
                trips[-1].setdefault("checklist", []).extend(items)
            continue
        meta = _parse_sheet_meta(ws.title)
        year = meta["year"]
        rows = [r for r in ws.iter_rows(values_only=True)]
        grid = _detect_grid(rows, year)
        acts = _extract_activities(rows, grid) if grid else []
        # 날짜: 시트명 명시적 범위(일 포함) 우선 → 그리드 → 연월.
        # 그리드 연도가 시트명과 다르면 그리드가 오래된 템플릿 날짜 → 시트명 신뢰 + 활동 날짜를 그 격차만큼 이동.
        grid_ds = sorted(grid["col_to_date"].values()) if (grid and grid["col_to_date"]) else []
        stale_shift = 0
        if meta.get("explicit") and meta["start"]:
            start, end = meta["start"], (meta["end"] or meta["start"])
            if grid_ds and start.year != grid_ds[0].year:
                stale_shift = (start - grid_ds[0]).days
        elif grid_ds:
            start, end = grid_ds[0], grid_ds[-1]
        elif meta["start"]:
            start, end = meta["start"], (meta["end"] or meta["start"])
        else:
            start = _date(year, 1, 1) if year else None
            end = start
        if stale_shift:
            for a in acts:
                if a.get("date"):
                    a["date"] = (_date.fromisoformat(a["date"]) + timedelta(days=stale_shift)).isoformat()
        cities = meta["cities"]
        trips.append({
            "title": meta["title"], "start": start, "end": end, "trip_type": "domestic",
            "regions": _regions_from_cities(cities), "cities": cities,
            "members": [], "notes": f"출처: {Path(path).name} · 시트 '{ws.title}'",
            "activities": acts, "weather": _extract_weather(rows, grid) if grid else {},
            "checklist": _extract_checklist(rows), "places": _extract_places(rows, year),
            "costs": _extract_costs(rows, year), "memo": _extract_memo(rows),
        })
    wb.close()
    return trips


# ── 해외: 파일 = 여행 1건 (파리) ──────────────────────────────
def parse_overseas(path: str | Path, title: str = "파리 여행") -> dict:
    path = Path(path)
    wb = openpyxl.load_workbook(str(path), data_only=True)
    ws = wb.worksheets[0]
    m = re.search(r"(20\d{2})", path.name) or re.search(r"(20\d{2})", ws.title or "")
    year = int(m.group(1)) if m else _date.today().year
    # 『일정』시트(첫 시트) 그리드
    rows = [r for r in ws.iter_rows(values_only=True)]
    meta = _parse_sheet_meta(ws.title)
    grid = _detect_grid(rows, year)
    acts = _extract_activities(rows, grid) if grid else []
    # 날짜: 시트명 명시적 범위 → 그리드 → 활동 날짜 → 오늘 (예전 7월 1일 하드코딩 제거)
    start = end = None
    if meta.get("explicit") and meta.get("start"):
        start, end = meta["start"], (meta.get("end") or meta["start"])
    elif grid and grid["col_to_date"]:
        ds = sorted(grid["col_to_date"].values())
        start, end = ds[0], ds[-1]
    else:
        ads = sorted(a["date"] for a in acts if a.get("date"))
        if ads:
            start, end = ads[0], ads[-1]
    checklist = []
    for ws2 in wb.worksheets[1:]:
        if "준비물" in ws2.title:
            for r in ws2.iter_rows(values_only=True):
                for v in r:
                    if v and _clean(v):
                        checklist.append(_clean(v)[:80])
                        break
            break
    wb.close()
    # 제목·도시는 시트명에서(국내 parse_domestic과 동일) — 예: '2024. 5. 1 ~ 5.14 파리 여행'.
    # 시트명이 정보가 없을 때만('Sheet1' 등) 기본값 '파리 여행'으로 폴백한다.
    return {
        "title": meta["title"] or title, "start": start or _date.today(), "end": end or start or _date.today(),
        "trip_type": "overseas", "regions": "해외", "cities": meta["cities"] or ["파리"],
        "members": [], "notes": f"출처: {path.name}", "activities": acts,
        "weather": _extract_weather(rows, grid) if grid else {}, "checklist": checklist,
        "places": _extract_places(rows, year), "costs": _extract_costs(rows, year),
        "memo": _extract_memo(rows),
    }


def _detect_type(path: Path) -> str:
    """파일명·시트 내용의 도시명으로 국내/해외 판별.

    셀 텍스트에 국내 도시명이만 있고 해외 도시명이 없으면 국내,
    해외 도시명이 하나라도 있고 국내 도시명이 없으면 해외.
    둘 다/둘 다 없으면 파일명 힌트('파리'·'overseas') → 기본 국내.
    """
    try:
        wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
        texts = []
        for ws in wb.worksheets[:4]:
            for row in ws.iter_rows(values_only=True):
                texts.extend(_clean(v) for v in row if v is not None)
        wb.close()
    except Exception:  # noqa: BLE001
        texts = []
    blob = "\n".join(texts)
    dom_hits = sum(blob.count(base) for name, base in _CITY_BASE_MAP
                   if base and any(_n == name and _t == "domestic" for (_n, _r, _la, _lo, _t) in _CITY_SEED))
    ov_hits = sum(blob.count(name) for (name, _r, _la, _lo, _t) in _CITY_SEED if _t == "overseas")
    if ov_hits > 0 and ov_hits >= dom_hits:
        return "overseas"
    if dom_hits > 0 and dom_hits > ov_hits:
        return "domestic"
    if "파리" in path.name or "overseas" in path.name.lower():
        return "overseas"
    return "domestic"


def import_file(path: str | Path, trip_type: str = "auto", force: bool = False) -> dict:
    """xlsx 파일 임포트 → 등록. trip_type: 'domestic'/'overseas'/'auto'(파일명·시트로 추정). 요약 반환."""
    path = Path(path)
    db.migrate()
    if trip_type == "auto":
        trip_type = _detect_type(path)
    if trip_type == "overseas":
        trips = [parse_overseas(path)]
    else:
        trips = parse_domestic(path)
    summary = {"file": path.name, "trip_type": trip_type, "created": 0, "skipped": 0,
               "total_activities": 0, "trips": []}
    for t in trips:
        status, tid = _register_trip(t, force=force)
        if status == "created":
            summary["created"] += 1
            summary["total_activities"] += len(t.get("activities", []))
        elif status == "skipped":
            summary["skipped"] += 1
        summary["trips"].append({"title": t["title"], "start": str(t["start"]), "end": str(t["end"]),
                                  "status": status, "id": tid, "activities": len(t.get("activities", [])),
                                  "cities": t.get("cities", [])})
    return summary


if __name__ == "__main__":
    import json as _json, sys
    for p in sys.argv[1:]:
        print(_json.dumps(import_file(p), ensure_ascii=False, indent=2, default=str))