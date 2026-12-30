# -*- coding: utf-8 -*-
"""모듈 12 — 여행 (국내/해외 여행 기록·일정·사진·방문도시 지도·통계).

설계: docs/Module12-여행.md. 2026-12-21 검토 완료(사용자 7개 확인 사항 반영).
- trips(여행) / trip_activities(날짜별 일정) / trip_photos(사진) / trip_cities(도시 레지스트리).
- 사진은 utils.save_upload("trips", ...)로 config.FILES_DIR/trips/ 아래 저장 → NAS 저장소 설정이 자동 추종.
- 방문 횟수는 trips.cities(JSON 배열)에서 동적 집계 — trip_cities는 이름·도·위경도 레지스트리.
- 국내(domestic)/해외(overseas) 구분. 홈 위젯(다가올 여행/방문도시 지도/여행 통계) 데이터를 /widget로 제공.
"""
from __future__ import annotations

import json
from datetime import date as _date
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response

from .. import db, utils

router = APIRouter(prefix="/api/v1/trips", tags=["trips"])

_CATEGORIES = ("sight", "food", "stay", "transit", "etc")
_TRIP_TYPES = ("domestic", "overseas")


# ── 도시 레지스트리(지도 핀·도별 색상용) — 이름·도·위경도. 방문 횟수는 trips.cities에서 집계 ──
# (name, region, lat, lng, trip_type)
_CITY_SEED = [
    # 광역시·특별자치시
    ("서울특별시", "서울", 37.5665, 126.9780, "domestic"),
    ("부산광역시", "부산", 35.1796, 129.0756, "domestic"),
    ("대구광역시", "대구", 35.8714, 128.6014, "domestic"),
    ("인천광역시", "인천", 37.4563, 126.7052, "domestic"),
    ("광주광역시", "광주", 35.1595, 126.8526, "domestic"),
    ("대전광역시", "대전", 36.3504, 127.3845, "domestic"),
    ("울산광역시", "울산", 35.5384, 129.3114, "domestic"),
    ("세종특별자치시", "세종", 36.4800, 127.2890, "domestic"),
    # 서울 근처/경기
    ("수원시", "경기", 37.2636, 127.0286, "domestic"),
    ("용인시", "경기", 37.2411, 127.1776, "domestic"),
    ("가평군", "경기", 37.8313, 127.5094, "domestic"),
    ("양평군", "경기", 37.4913, 127.4875, "domestic"),
    ("포천시", "경기", 37.8949, 127.1841, "domestic"),
    ("여주", "경기", 37.2986, 127.6373, "domestic"),
    # 강원
    ("춘천시", "강원", 37.8813, 127.7300, "domestic"),
    ("원주시", "강원", 37.3422, 127.9202, "domestic"),
    ("속초시", "강원", 38.2070, 128.5918, "domestic"),
    ("강릉시", "강원", 37.7519, 128.8761, "domestic"),
    ("동해시", "강원", 37.5247, 129.1143, "domestic"),
    ("삼척시", "강원", 37.4499, 129.1650, "domestic"),
    ("태백시", "강원", 37.1644, 128.9854, "domestic"),
    ("평창군", "강원", 37.6036, 128.3902, "domestic"),
    ("횡성군", "강원", 37.6769, 128.1697, "domestic"),
    ("양구군", "강원", 38.1068, 128.0094, "domestic"),
    ("인제군", "강원", 38.0691, 128.1702, "domestic"),
    ("고성군", "강원", 38.1171, 128.4533, "domestic"),
    ("양양군", "강원", 38.0754, 128.6191, "domestic"),
    # 충청북도
    ("충주시", "충북", 36.9910, 127.9259, "domestic"),
    ("제천시", "충북", 36.6424, 127.4890, "domestic"),
    ("영월군", "충북", 37.1831, 128.4617, "domestic"),
    ("보은군", "충북", 36.4895, 127.7261, "domestic"),
    ("진천군", "충북", 36.8551, 127.4354, "domestic"),
    ("단양군", "충북", 36.9846, 128.3654, "domestic"),
    # 충청남도
    ("천안시", "충남", 36.8151, 127.1139, "domestic"),
    ("공주시", "충남", 36.4465, 127.0576, "domestic"),
    ("계룡시", "충남", 36.2789, 127.0064, "domestic"),
    ("논산시", "충남", 36.1873, 127.0900, "domestic"),
    ("아산시", "충남", 36.7898, 127.0019, "domestic"),
    ("서산시", "충남", 36.7849, 126.4503, "domestic"),
    ("당진시", "충남", 36.8939, 126.6296, "domestic"),
    ("태안군", "충남", 36.7457, 126.2984, "domestic"),
    ("부여군", "충남", 36.2744, 126.9110, "domestic"),
    # 전라북도
    ("전주시", "전북", 35.8242, 127.1480, "domestic"),
    ("군산시", "전북", 35.9884, 126.7100, "domestic"),
    ("익산시", "전북", 35.9483, 126.7900, "domestic"),
    ("남원시", "전북", 35.4163, 127.3809, "domestic"),
    ("임실군", "전북", 35.9481, 127.1172, "domestic"),
    ("무주군", "전북", 36.0506, 127.6300, "domestic"),
    # 전라남도
    ("순천시", "전남", 34.9506, 127.4872, "domestic"),
    ("목포시", "전남", 34.8118, 126.3922, "domestic"),
    ("여수시", "전남", 34.7604, 127.6622, "domestic"),
    ("나주시", "전남", 35.0158, 126.7107, "domestic"),
    ("광양시", "전남", 34.9406, 127.6957, "domestic"),
    ("고흥군", "전남", 34.6078, 127.2886, "domestic"),
    ("보성군", "전남", 34.7281, 127.0650, "domestic"),
    ("완도군", "전남", 34.3033, 126.7100, "domestic"),
    ("강진군", "전남", 34.6410, 126.7674, "domestic"),
    # 경상북도
    ("경주시", "경북", 35.8562, 129.2247, "domestic"),
    ("포항시", "경북", 36.0190, 129.3435, "domestic"),
    ("안동시", "경북", 36.5684, 128.7294, "domestic"),
    ("김천시", "경북", 36.1396, 128.1136, "domestic"),
    ("구미시", "경북", 36.1195, 128.3446, "domestic"),
    ("울진군", "경북", 36.9930, 129.4022, "domestic"),
    ("울릉군", "경북", 37.4845, 130.9011, "domestic"),
    ("봉화군", "경북", 36.8931, 128.7327, "domestic"),
    # 경상남도
    ("통영시", "경남", 34.8545, 128.4330, "domestic"),
    ("거제시", "경남", 34.8820, 128.6210, "domestic"),
    ("진주시", "경남", 35.1800, 128.1076, "domestic"),
    ("사천시", "경남", 35.0034, 128.0643, "domestic"),
    ("하동군", "경남", 35.2430, 127.9040, "domestic"),
    ("남해군", "경남", 34.8377, 127.8927, "domestic"),
    ("함양군", "경남", 35.5216, 127.7240, "domestic"),
    ("산청군", "경남", 35.4156, 127.8741, "domestic"),
    # 제주
    ("제주시", "제주", 33.4996, 126.5312, "domestic"),
    ("서귀포시", "제주", 33.2542, 126.5600, "domestic"),
    # 해외
    ("파리", "해외", 48.8566, 2.3522, "overseas"),
]

_seeded = False


def _ensure_cities_seeded() -> None:
    """도시 레지스트리 1회 시드(멱등 — INSERT OR IGNORE). 이미 있으면 추가 안 함."""
    global _seeded
    if _seeded:
        return
    try:
        with db.tx() as c:
            for name, region, lat, lng, ttype in _CITY_SEED:
                c.execute("INSERT OR IGNORE INTO trip_cities(name, region, lat, lng, trip_type) "
                          "VALUES (?,?,?,?,?)", (name, region, lat, lng, ttype))
        _seeded = True
    except Exception as e:  # noqa: BLE001
        # 시드 실패가 API 전체를 막지 않는다 — 다음 요청에 재시도.
        raise HTTPException(500, f"도시 레지스트리 시드 실패 {type(e).__name__}: {e}")


def _json_list(s: str | None) -> list:
    try:
        v = json.loads(s) if s else []
        return v if isinstance(v, list) else []
    except Exception:  # noqa: BLE001
        return [x.strip() for x in (s or "").split(",") if x.strip()]


def _trip_dict(row) -> dict:
    d = dict(row)
    d["cities"] = _json_list(d.get("cities"))
    d["members"] = _json_list(d.get("members"))
    return d


def _city_visits() -> dict:
    """trips.cities 집계 → {도시이름: (방문횟수, trip_type)}. 유형은 첫 등장 기준."""
    counts: dict = {}
    for r in db.query("SELECT cities, trip_type FROM trips"):
        for c in _json_list(r["cities"]):
            if isinstance(c, str) and c.strip():
                key = c.strip()
                if key in counts:
                    counts[key] = (counts[key][0] + 1, counts[key][1])
                else:
                    counts[key] = (1, r["trip_type"] or "domestic")
    return counts


def _visit_count(visits: dict, name: str) -> int:
    v = visits.get(name)
    return v[0] if isinstance(v, tuple) else (v or 0)


def _visit_type(visits: dict, name: str, default: str = "domestic") -> str:
    v = visits.get(name)
    return v[1] if isinstance(v, tuple) else default


def _dday(start_date: str | None) -> dict:
    if not start_date:
        return {"dday": "", "days": None}
    info = utils.dday_info(start_date, False)
    return {"dday": info.get("dday", ""), "days": info.get("days")}


# ── 여행 CRUD ──────────────────────────────
@router.get("")
def list_trips(trip_type: str | None = None, q: str | None = None, limit: int = 200):
    """여행 목록 — trip_type(domestic/overseas)·검색어(q) 필터. 최신 시작일 순."""
    _ensure_cities_seeded()
    sql = ("SELECT t.*, (SELECT COUNT(*) FROM trip_photos p WHERE p.trip_id=t.id) AS photo_count, "
           "(SELECT p.id FROM trip_photos p WHERE p.trip_id=t.id ORDER BY p.sort_order, p.id LIMIT 1) AS cover_photo_id "
           "FROM trips t")
    conds, params = [], []
    if trip_type in _TRIP_TYPES:
        conds.append("t.trip_type = ?"); params.append(trip_type)
    if q:
        conds.append("(t.title LIKE ? OR t.regions LIKE ? OR t.cities LIKE ? OR t.notes LIKE ?)")
        params += [f"%{q}%"] * 4
    if conds:
        sql += " WHERE " + " AND ".join(conds)
    sql += " ORDER BY t.start_date DESC, t.id DESC LIMIT ?"
    params.append(limit)
    trips = [_trip_dict(r) for r in db.query(sql, tuple(params))]
    for t in trips:
        t.update(_dday(t.get("start_date")))
    return {"trips": trips}


@router.get("/upcoming")
def upcoming(limit: int = 3, trip_type: str | None = None):
    """다가올 여행 — 미래(start_date >= 오늘)만, 최대 limit개(기본 3). 과거로 채우지 않는다."""
    _ensure_cities_seeded()
    today = _date.today().isoformat()
    sql = "SELECT * FROM trips WHERE start_date >= ?"
    params: list = [today]
    if trip_type in _TRIP_TYPES:
        sql += " AND trip_type = ?"
        params.append(trip_type)
    sql += " ORDER BY start_date ASC LIMIT ?"
    params.append(limit)
    out = [_trip_dict(r) for r in db.query(sql, tuple(params))]
    for t in out:
        t.update(_dday(t.get("start_date")))
    return {"trips": out}


def past_trips(trip_type: str | None = None):
    """지나간 여행 — 전체(최근순). 홈 위젯에서 다가올 여행 아래에 모두 표시한다."""
    _ensure_cities_seeded()
    today = _date.today().isoformat()
    sql = "SELECT * FROM trips WHERE start_date < ?"
    params: list = [today]
    if trip_type in _TRIP_TYPES:
        sql += " AND trip_type = ?"
        params.append(trip_type)
    sql += " ORDER BY start_date DESC"
    out = [_trip_dict(r) for r in db.query(sql, tuple(params))]
    for t in out:
        t.update(_dday(t.get("start_date")))
    return {"trips": out}


def stats_for(trip_type: str):
    """유형별(국내/해외) 통계 — 총 횟수·도시·연도별·상위 도시·비용을 유형으로 분리 집계."""
    _ensure_cities_seeded()
    rows = [r for r in db.query("SELECT start_date, trip_type, total_cost FROM trips")
            if r["trip_type"] == trip_type]
    visits = {k: v for k, v in _city_visits().items() if _visit_type(_city_visits(), k) == trip_type}
    by_year: dict = {}
    total_cost = 0
    for r in rows:
        y = (r["start_date"] or "")[:4]
        if y.isdigit():
            by_year[y] = by_year.get(y, 0) + 1
        total_cost += r["total_cost"] or 0
    top = sorted(visits.items(), key=lambda kv: (-_visit_count(visits, kv[0]), kv[0]))[:5]
    return {
        "total_trips": len(rows),
        "distinct_cities": len(visits),
        "by_year": dict(sorted(by_year.items())),
        "top_cities": [{"city": c, "count": _visit_count(visits, c)} for c, _ in top],
        "total_cost": total_cost,
    }


@router.get("/stats")
def stats():
    """여행 통계 — 총 횟수·국내/해외·연도별·지역별·상위 도시·총 비용."""
    _ensure_cities_seeded()
    rows = db.query("SELECT start_date, end_date, trip_type, regions, cities, total_cost FROM trips")
    total = len(rows)
    domestic = sum(1 for r in rows if r["trip_type"] == "domestic")
    overseas = total - domestic
    visits = _city_visits()
    total_visits = sum(_visit_count(visits, k) for k in visits)
    by_year: dict = {}
    by_region: dict = {}
    total_cost = 0
    for r in rows:
        y = (r["start_date"] or "")[:4]
        if y.isdigit():
            by_year[y] = by_year.get(y, 0) + 1
        for reg in (r["regions"] or "").replace("，", ",").split(","):
            reg = reg.strip()
            if reg:
                by_region[reg] = by_region.get(reg, 0) + 1
        total_cost += r["total_cost"] or 0
    top_cities = sorted(visits.items(), key=lambda kv: (-_visit_count(visits, kv[0]), kv[0]))[:10]
    # 카테고리별 지출 — 일정 price가 아니라 직접 입력 경비(trip_costs)만 집계한다
    manual_total = db.query_one("SELECT COALESCE(SUM(amount),0) AS s FROM trip_costs")["s"] or 0
    by_category = {"manual": manual_total} if manual_total else {}
    return {
        "total_trips": total, "domestic": domestic, "overseas": overseas,
        "total_city_visits": total_visits, "distinct_cities": len(visits),
        "by_year": dict(sorted(by_year.items())), "by_region": dict(sorted(by_region.items(), key=lambda kv: -kv[1])),
        "top_cities": [{"city": c, "count": _visit_count(visits, c)} for c, _ in top_cities],
        "total_cost": total_cost, "by_category": by_category,
    }


@router.get("/map")
def map_data():
    """방문 도시 지도 데이터 — 도시별 방문 횟수 + 레지스트리(도·위경도). 시·도 집계 포함."""
    _ensure_cities_seeded()
    visits = _city_visits()
    cities, reg_names = [], set()
    for r in db.query("SELECT name, region, lat, lng, trip_type FROM trip_cities"):
        name = r["name"]
        reg_names.add(name)
        cities.append({"name": name, "region": r["region"], "lat": r["lat"], "lng": r["lng"],
                       "trip_type": r["trip_type"], "count": _visit_count(visits, name)})
    # 레지스트리에 없는 방문 도시(횟수만 — 핀 없음)도 포함
    for name in visits:
        if name not in reg_names:
            cities.append({"name": name, "region": None, "lat": None, "lng": None,
                           "trip_type": _visit_type(visits, name), "count": _visit_count(visits, name)})
    cities.sort(key=lambda c: (-c["count"], c["name"]))
    regions: dict = {}
    for c in cities:
        if c["region"]:
            regions[c["region"]] = regions.get(c["region"], 0) + c["count"]
    return {"cities": cities, "regions": dict(sorted(regions.items(), key=lambda kv: -kv[1]))}


@router.get("/widget")
def widget():
    """홈 여행 위젯(2행×3열) — 국내 행: 다가올(최대 3)·지난 전체 / 방문 지도 / 통계,
    해외 행: 동일 구성(해외 통계·세계지도 분리)."""
    md = map_data()
    visited = [c for c in md["cities"] if c["count"] > 0]
    out = {}
    for ttype in ("domestic", "overseas"):
        out[ttype] = {
            "upcoming": upcoming(limit=3, trip_type=ttype)["trips"],
            "past": past_trips(trip_type=ttype)["trips"],
            "map": {"cities": visited, "regions": md["regions"]},
            "stats": stats_for(ttype),
        }
    return out


# ── 방문 도시 지도 에셋(app/trip/map.py 생성 — SVG 지오메트리 + 핀 앵커) ──
_MAP_ASSETS = Path(__file__).resolve().parent.parent / "assets"


@router.get("/map.svg")
def map_svg():
    """방문 도시 지도 기본 SVG — feature별 <path data-unit="시·군명">(프론트엔드가 방문 횟수별 색칠)."""
    p = _MAP_ASSETS / "korea-municipalities.svg"
    if not p.exists():
        raise HTTPException(404, "지도 SVG 미빌드 — 실행: python -m app.trip.map")
    return Response(content=p.read_bytes(), media_type="image/svg+xml")


@router.get("/world.svg")
def world_svg():
    """세계 지도 SVG 에셋(국가 윤곽, trip_world.py 생성)."""
    p = _MAP_ASSETS / "world.svg"
    if not p.exists():
        raise HTTPException(404, "세계 지도 에셋이 없습니다 — python -m app.trip.world 실행")
    return Response(content=p.read_bytes(), media_type="image/svg+xml")


@router.get("/map-units.json")
def map_units():
    """지도 단위 핀 앵커 — {unit: {cx, cy}}(SVG 좌표)."""
    p = _MAP_ASSETS / "korea-map-units.json"
    if not p.exists():
        raise HTTPException(404, "지도 단위 미빌드 — 실행: python -m app.trip.map")
    return Response(content=p.read_bytes(), media_type="application/json; charset=utf-8")


@router.get("/template.xlsx")
def template_xlsx():
    """여행 일정 엑셀 템플릿 다운로드(단계6) — app/trip/template.py가 생성(임포터 형식 준수).

    실패 사유를 화면에 드러낸다(2026-12-22): openpyxl 미설치(503)·생성 오류(500)는
    프론트가 배너로 표시 — 실패 이유가 화면에 보여야 원인을 바로 알 수 있다.
    """
    try:
        from ..trip.template import build_template_bytes
    except ImportError as e:
        raise HTTPException(503, f"서버에 openpyxl이 설치되어 있지 않아요 — 'pip install openpyxl' 후 서버 재시작 ({type(e).__name__})")
    try:
        data = build_template_bytes()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"템플릿 생성 실패 — {type(e).__name__}: {e}")
    return Response(content=data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=travel-template.xlsx"})


@router.get("/{tid}/export.xlsx")
def export_trip_xlsx(tid: int):
    """여행 1건을 파서와 왕복 가능한 엑셀로 내보내기(수정 후 다시 업로드 가능)."""
    try:
        from ..trip.export_xlsx import build_export_bytes
    except ImportError as e:
        raise HTTPException(503, f"서버에 openpyxl이 설치되어 있지 않아요 ({type(e).__name__})")
    try:
        data = build_export_bytes(tid)
    except LookupError:
        raise HTTPException(404, "여행을 찾을 수 없습니다")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"엑셀 내보내기 실패 — {type(e).__name__}: {e}")
    t = db.query_one("SELECT title FROM trips WHERE id=?", (tid,))
    fname = utils.safe_name((t["title"] if t else f"trip-{tid}") + ".xlsx")
    from urllib.parse import quote as _quote
    return Response(content=data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename=\"trip-{tid}.xlsx\"; filename*=UTF-8''{_quote(fname)}"})


@router.post("/import")
async def import_xlsx(file: UploadFile = File(...), trip_type: str = "auto", force: bool = False):
    """여행 일정 엑셀 파일 업로드 임포트(웹) — CLI(python -m app.trip.xlsx_import)와 동일 파서.

    임시 파일로 저장 → import_file() → 삭제. trip_type: auto/domestic/overseas, force면 기존 xlsx 여행 재생성.
    """
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(400, "xlsx 파일만 업로드할 수 있어요")
    try:
        from ..trip.xlsx_import import import_file
    except ImportError as e:
        raise HTTPException(503, f"서버에 openpyxl이 설치되어 있지 않아요 — 'pip install openpyxl' 후 서버 재시작 ({type(e).__name__})")
    import tempfile, os, shutil
    # 임시 파일명이 그대로 '출처: 파일명'으로 저장되므로, 원본 파일명을 그대로 쓴다
    # (mkstemp의 tmpXXXX.xlsx가 출처로 남던 문제 — 파서 trip_type 추정도 파일명 기반).
    tmpdir = tempfile.mkdtemp(prefix="trip_import_")
    tmp = os.path.join(tmpdir, utils.safe_name(file.filename or "import.xlsx"))
    try:
        with open(tmp, "wb") as out:
            while True:
                chunk = await file.read(1 << 20)
                if not chunk:
                    break
                out.write(chunk)
        try:
            return import_file(tmp, trip_type=trip_type if trip_type in ("auto", "domestic", "overseas") else "auto",
                               force=force)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, f"엑셀 파싱 실패 — {type(e).__name__}: {str(e)[:140]} (템플릿 형식인지 확인하세요)")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ── 체크리스트 템플릿(여행 유형별 기본 준비물) ──
_CHECKLIST_TEMPLATES = {
    "domestic": ["짐 꾸리기", "교통 예약·티켓 확인", "숙소 체크인 시간 확인", "기상청 날씨 확인",
                 "충전기·배터리 챙기기", "간식·물", "현금·카드 준비"],
    "overseas": ["여권·비자 유효기간 확인", "항공권 예약", "숙소 예약", "여행자 보험 가입",
                 "환전·해외결제 카드", "현지 교통패스", "어댑터·변압기", "입국 서류(전자신고)"],
}


def _ensure_checklist(tid: int, ttype: str) -> list:
    """등록된 체크리스트만 반환 — 비어 있으면 빈 리스트(템플릿 자동 생성 안 함).
    준비물은 여행마다 다르므로 사용자가 엑셀/웹에서 직접 넣은 것만 보여준다."""
    return [dict(r) for r in db.query(
        "SELECT * FROM trip_checklist WHERE trip_id=? ORDER BY sort_order, id", (tid,))]


@router.get("/{tid}")
def get_trip(tid: int):
    """여행 상세 — 기본정보 + 날짜별 일정(day_index 그룹) + 사진."""
    _ensure_cities_seeded()
    row = db.query_one("SELECT * FROM trips WHERE id=?", (tid,))
    if not row:
        raise HTTPException(404, "여행을 찾을 수 없습니다")
    trip = _trip_dict(row)
    trip.update(_dday(trip.get("start_date")))
    acts = [dict(a) for a in db.query(
        "SELECT * FROM trip_activities WHERE trip_id=? ORDER BY day_index, sort_order, id", (tid,))]
    # 구 데이터 소독: 오래된 임포트 행에 남아 있는 _x000D_·\r을 줄바꿈으로 (맛집·숙소·경비 상세 표시용)
    for a in acts:
        for k in ("title", "detail"):
            if a.get(k):
                a[k] = a[k].replace("_x000D_", "\n").replace("\r\n", "\n").replace("\r", "\n")
    photos = [dict(p) for p in db.query(
        "SELECT * FROM trip_photos WHERE trip_id=? ORDER BY sort_order, id", (tid,))]
    # 날짜별 그룹
    days: dict = {}
    for a in acts:
        key = a.get("date") or f"day{a.get('day_index')}"
        days.setdefault(key, {"date": a.get("date"), "day_index": a.get("day_index"), "items": []})
        days[key]["items"].append(a)
    trip["days"] = list(days.values())
    trip["activities"] = acts
    trip["photos"] = photos
    # 맛집(1)·숙소(4): 전용 구역(trip_places)에서 — 일정 그리드 자동 분류는 쓰지 않는다
    _places = [dict(p) for p in db.query(
        "SELECT * FROM trip_places WHERE trip_id=? ORDER BY date, sort_order, id", (tid,))]
    trip["restaurants"] = [p for p in _places if p["kind"] == "food"]
    trip["stays"] = [p for p in _places if p["kind"] == "stay"]
    # 경비(2): 카테고리별 price 합계 + 일정 합계
    # 경비는 일정 price에서 파생하지 않는다(일정 셀의 요금은 일반 정보일 뿐).
    # 경비 카테고리 차트는 직접 입력 경비(trip_costs)만으로 만든다.
    trip["costs"] = [dict(r) for r in db.query(
        "SELECT * FROM trip_costs WHERE trip_id=? ORDER BY date, sort_order, id", (tid,))]
    trip["manual_cost_total"] = sum(int(c.get("amount") or 0) for c in trip["costs"])
    by_cat = {}
    if trip["manual_cost_total"]:
        by_cat["manual"] = trip["manual_cost_total"]
    trip["cost_by_category"] = by_cat
    trip["activity_cost_total"] = 0
    # 날씨(5): 날짜별 메모 맵
    trip["weather"] = {r["date"]: r["weather"] for r in
                       db.query("SELECT date, weather FROM trip_weather WHERE trip_id=?", (tid,)) if r["weather"]}
    # 체크리스트(3): 없으면 유형별 템플릿 자동 생성
    trip["checklist"] = _ensure_checklist(tid, trip.get("trip_type") or "domestic")
    return {"trip": trip}


@router.post("")
def create_trip(payload: dict):
    """여행 생성. cities/members는 list 또는 쉼표 문자열."""
    _ensure_cities_seeded()
    title = (payload.get("title") or "").strip()
    start = (payload.get("start_date") or "").strip()
    if not title:
        raise HTTPException(400, "제목을 입력하세요")
    if not start:
        raise HTTPException(400, "시작 날짜를 입력하세요")
    ttype = payload.get("trip_type") or "domestic"
    if ttype not in _TRIP_TYPES:
        ttype = "domestic"
    cities = payload.get("cities") or []
    if isinstance(cities, str):
        cities = [x.strip() for x in cities.split(",") if x.strip()]
    members = payload.get("members") or []
    if isinstance(members, str):
        members = [x.strip() for x in members.split(",") if x.strip()]
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO trips(title, start_date, end_date, trip_type, regions, cities, transport, "
            "lodging, total_cost, members, cover_file, notes, source, sort_order, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (title, start, payload.get("end_date") or start, ttype,
             (payload.get("regions") or "").strip(), json.dumps(cities, ensure_ascii=False),
             payload.get("transport"), payload.get("lodging"),
             payload.get("total_cost"), json.dumps(members, ensure_ascii=False),
             payload.get("cover_file"), payload.get("notes"),
             payload.get("source") or "manual", payload.get("sort_order") or 0, utils.now_iso()))
        tid = cur.lastrowid
    return {"id": tid}


_TRIP_FIELDS = ("title", "start_date", "end_date", "trip_type", "regions", "transport",
                "lodging", "total_cost", "cover_file", "notes", "sort_order", "locked")


@router.patch("/{tid}")
def update_trip(tid: int, payload: dict):
    """여행 수정. cities/members(list·쉼표)도 갱신 가능."""
    _ensure_cities_seeded()
    row = db.query_one("SELECT id FROM trips WHERE id=?", (tid,))
    if not row:
        raise HTTPException(404, "여행을 찾을 수 없습니다")
    sets, params = [], []
    for f in _TRIP_FIELDS:
        if f in payload:
            sets.append(f"{f} = ?"); params.append(payload[f])
    if "locked" in payload:
        payload["locked"] = 1 if payload["locked"] in (True, 1, "1", "true") else 0
    if "trip_type" in payload and payload["trip_type"] not in _TRIP_TYPES:
        payload["trip_type"] = "domestic"
    if "cities" in payload:
        cities = payload["cities"]
        if isinstance(cities, str):
            cities = [x.strip() for x in cities.split(",") if x.strip()]
        sets.append("cities = ?"); params.append(json.dumps(cities, ensure_ascii=False))
    if "members" in payload:
        members = payload["members"]
        if isinstance(members, str):
            members = [x.strip() for x in members.split(",") if x.strip()]
        sets.append("members = ?"); params.append(json.dumps(members, ensure_ascii=False))
    if sets:
        params.append(tid)
        with db.tx() as c:
            c.execute(f"UPDATE trips SET {', '.join(sets)} WHERE id = ?", tuple(params))
    return {"ok": True}


@router.delete("/{tid}")
def delete_trip(tid: int):
    """여행 삭제 — 사진 파일도 함께 삭제(DB CASCADE는 파일 못 지움)."""
    _ensure_cities_seeded()
    photos = db.query("SELECT rel_path, thumb_path FROM trip_photos WHERE trip_id=?", (tid,))
    with db.tx() as c:
        c.execute("DELETE FROM trips WHERE id=?", (tid,))
    for p in photos:
        for rel in (p["rel_path"], p["thumb_path"]):
            if rel:
                utils.delete_file(rel)
    return {"ok": True}


# ── 일정(활동) CRUD ──────────────────────────────
@router.post("/{tid}/activities")
def create_activity(tid: int, payload: dict):
    _ensure_cities_seeded()
    if not db.query_one("SELECT id FROM trips WHERE id=?", (tid,)):
        raise HTTPException(404, "여행을 찾을 수 없습니다")
    title = (payload.get("title") or "").strip()
    if not title:
        raise HTTPException(400, "일정 제목을 입력하세요")
    cat = payload.get("category") or "etc"
    if cat not in _CATEGORIES:
        cat = "etc"
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO trip_activities(trip_id, day_index, date, time_slot, category, title, "
            "detail, place_link, price, sort_order, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (tid, payload.get("day_index"), payload.get("date"), payload.get("time_slot"), cat,
             title, payload.get("detail"), payload.get("place_link"), payload.get("price"),
             payload.get("sort_order") or 0, utils.now_iso()))
        aid = cur.lastrowid
    return {"id": aid}


@router.patch("/activities/{aid}")
def update_activity(aid: int, payload: dict):
    row = db.query_one("SELECT id FROM trip_activities WHERE id=?", (aid,))
    if not row:
        raise HTTPException(404, "일정을 찾을 수 없습니다")
    sets, params = [], []
    for f in ("day_index", "date", "time_slot", "category", "title", "detail", "place_link",
              "price", "sort_order"):
        if f in payload:
            sets.append(f"{f} = ?"); params.append(payload[f])
    if "category" in payload and payload["category"] not in _CATEGORIES:
        payload["category"] = "etc"
    if sets:
        params.append(aid)
        with db.tx() as c:
            c.execute(f"UPDATE trip_activities SET {', '.join(sets)} WHERE id = ?", tuple(params))
    return {"ok": True}


@router.delete("/activities/{aid}")
def delete_activity(aid: int):
    with db.tx() as c:
        c.execute("DELETE FROM trip_activities WHERE id=?", (aid,))
    return {"ok": True}


@router.post("/activities/reorder")
def reorder_activities(payload: dict):
    order = payload.get("order", [])
    with db.tx() as c:
        for i, aid in enumerate(order):
            c.execute("UPDATE trip_activities SET sort_order=? WHERE id=?", (i, aid))
    return {"ok": True, "count": len(order)}


# ── 사진 ──────────────────────────────
@router.post("/{tid}/photos")
async def upload_photos(tid: int, files: list[UploadFile] = File(...),
                        activity_id: int | None = None):
    """여행 사진 업로드 — config.FILES_DIR/trips/<tid>/ 에 저장(NAS 설정 자동 추종) + 썸네일."""
    _ensure_cities_seeded()
    if not db.query_one("SELECT id FROM trips WHERE id=?", (tid,)):
        raise HTTPException(404, "여행을 찾을 수 없습니다")
    saved = []
    for uf in files:
        data = await uf.read()
        fname = uf.filename or "photo.jpg"
        meta = utils.save_upload("trips", fname, data, str(tid))
        thumb_rel = None
        try:
            thumb = utils.make_thumb(data, 480)
            if thumb:
                base = fname.rsplit(".", 1)[0]
                tmeta = utils.save_upload("trips", f"{base}_thumb.jpg", thumb, str(tid))
                thumb_rel = tmeta["rel_path"]
        except Exception:  # noqa: BLE001 — 썸네일 실패는 원본 저장만이라도 성공 처리
            thumb_rel = None
        with db.tx() as c:
            cur = c.execute(
                "INSERT INTO trip_photos(trip_id, activity_id, rel_path, thumb_path, mime, bytes, "
                "sha256, caption, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (tid, activity_id, meta["rel_path"], thumb_rel, meta["mime"], meta["bytes"],
                 meta["sha256"], None, utils.now_iso()))
            pid = cur.lastrowid
        saved.append({"id": pid, "rel_path": meta["rel_path"], "thumb_path": thumb_rel,
                      "mime": meta["mime"], "bytes": meta["bytes"]})
    return {"photos": saved}


@router.get("/photos/{pid}")
def serve_photo(pid: int, thumb: bool = False):
    row = db.query_one("SELECT rel_path, thumb_path, mime FROM trip_photos WHERE id=?", (pid,))
    if not row:
        raise HTTPException(404, "사진을 찾을 수 없습니다")
    rel = (row["thumb_path"] if thumb and row["thumb_path"] else row["rel_path"])
    try:
        return utils.file_response(rel, row["mime"])
    except FileNotFoundError:
        raise HTTPException(404, "파일이 없습니다")


@router.delete("/photos/{pid}")
def delete_photo(pid: int):
    row = db.query_one("SELECT rel_path, thumb_path FROM trip_photos WHERE id=?", (pid,))
    if not row:
        raise HTTPException(404, "사진을 찾을 수 없습니다")
    with db.tx() as c:
        c.execute("DELETE FROM trip_photos WHERE id=?", (pid,))
    for rel in (row["rel_path"], row["thumb_path"]):
        if rel:
            utils.delete_file(rel)
    return {"ok": True}


@router.patch("/photos/{pid}")
def update_photo(pid: int, payload: dict):
    """사진 캡션·연결 일정·순서·촬영일 수정."""
    row = db.query_one("SELECT id FROM trip_photos WHERE id=?", (pid,))
    if not row:
        raise HTTPException(404, "사진을 찾을 수 없습니다")
    sets, params = [], []
    for f in ("caption", "taken_at", "sort_order", "activity_id"):
        if f in payload:
            sets.append(f"{f} = ?"); params.append(payload[f])
    if sets:
        params.append(pid)
        with db.tx() as c:
            c.execute(f"UPDATE trip_photos SET {', '.join(sets)} WHERE id = ?", tuple(params))
    return {"ok": True}


# ── 체크리스트(3) / 날씨(5) / PDF 내보내기(11) ──────────────────────────────
@router.post("/{tid}/checklist")
def add_checklist(tid: int, payload: dict):
    if not db.query_one("SELECT id FROM trips WHERE id=?", (tid,)):
        raise HTTPException(404, "여행을 찾을 수 없습니다")
    label = (payload.get("label") or "").strip()
    if not label:
        raise HTTPException(400, "항목을 입력하세요")
    nxt = (db.query_one("SELECT COALESCE(MAX(sort_order),-1)+1 AS n FROM trip_checklist WHERE trip_id=?", (tid,)) or {})["n"]
    with db.tx() as c:
        cur = c.execute("INSERT INTO trip_checklist(trip_id, group_name, label, done, sort_order, created_at) VALUES (?,?,?,?,?,?)",
                  (tid, payload.get("group_name"), label, 0, nxt, utils.now_iso()))
        new_id = cur.lastrowid
    return {"ok": True, "id": new_id}


@router.patch("/checklist/{cid}")
def toggle_checklist(cid: int, payload: dict):
    row = db.query_one("SELECT * FROM trip_checklist WHERE id=?", (cid,))
    if not row:
        raise HTTPException(404, "체크리스트 항목을 찾을 수 없습니다")
    done = 1 if payload.get("done") else 0
    with db.tx() as c:
        c.execute("UPDATE trip_checklist SET done=? WHERE id=?", (done, cid))
    return {"ok": True, "done": bool(done)}


@router.delete("/checklist/{cid}")
def delete_checklist(cid: int):
    with db.tx() as c:
        c.execute("DELETE FROM trip_checklist WHERE id=?", (cid,))
    return {"ok": True}


def _place_date_or_none(v):
    """맛집·숙소 날짜는 선택 — 빈 값이면 None(날짜 없음)."""
    v = (str(v).strip() if v else "")
    return v or None


@router.post("/{tid}/places")
def add_place(tid: int, payload: dict):
    """맛집·숙소 전용 항목 추가(날짜 선택, 시간 없음)."""
    if not db.query_one("SELECT id FROM trips WHERE id=?", (tid,)):
        raise HTTPException(404, "여행을 찾을 수 없습니다")
    kind = payload.get("kind")
    if kind not in ("food", "stay"):
        raise HTTPException(400, "kind는 food 또는 stay")
    title = (payload.get("title") or "").strip()
    if not title:
        raise HTTPException(400, "제목을 입력하세요")
    nxt = (db.query_one("SELECT COALESCE(MAX(sort_order),-1)+1 AS n FROM trip_places WHERE trip_id=?", (tid,)) or {})["n"]
    with db.tx() as c:
        cur = c.execute("INSERT INTO trip_places(trip_id, kind, date, title, detail, place_link, price, sort_order, created_at) "
                  "VALUES (?,?,?,?,?,?,?,?,?)",
                  (tid, kind, _place_date_or_none(payload.get("date")), title, payload.get("detail"), payload.get("place_link"),
                   payload.get("price"), nxt, utils.now_iso()))
        new_id = cur.lastrowid
    return {"ok": True, "id": new_id}


@router.patch("/places/{pid}")
def update_place(pid: int, payload: dict):
    """맛집·숙소 항목 수정(제목·날짜·상세·링크·가격)."""
    row = db.query_one("SELECT * FROM trip_places WHERE id=?", (pid,))
    if not row:
        raise HTTPException(404, "항목을 찾을 수 없습니다")
    sets, vals = [], []
    if "title" in payload:
        title = (payload.get("title") or "").strip()
        if not title:
            raise HTTPException(400, "제목을 입력하세요")
        sets.append("title=?"); vals.append(title)
    if "date" in payload:
        sets.append("date=?"); vals.append(_place_date_or_none(payload.get("date")))
    for k in ("detail", "place_link", "price"):
        if k in payload:
            sets.append(f"{k}=?"); vals.append(payload.get(k))
    if not sets:
        return {"ok": True}
    vals.append(pid)
    with db.tx() as c:
        c.execute(f"UPDATE trip_places SET {', '.join(sets)} WHERE id=?", tuple(vals))
    return {"ok": True}


@router.delete("/places/{pid}")
def delete_place(pid: int):
    with db.tx() as c:
        c.execute("DELETE FROM trip_places WHERE id=?", (pid,))
    return {"ok": True}


@router.patch("/{tid}/memo")
def set_memo(tid: int, payload: dict):
    """여행별 메모(하나만) 저장 — 메모장용. 빈 문자열이면 비움."""
    if not db.query_one("SELECT id FROM trips WHERE id=?", (tid,)):
        raise HTTPException(404, "여행을 찾을 수 없습니다")
    memo = (payload.get("memo") or "").strip()
    with db.tx() as c:
        c.execute("UPDATE trips SET memo=? WHERE id=?", (memo or None, tid))
    return {"ok": True, "memo": memo or None}


@router.post("/{tid}/costs")
def add_cost(tid: int, payload: dict):
    """직접 입력 경비 추가(날짜 선택). 일정 price 집계와 별개로 저장한다."""
    if not db.query_one("SELECT id FROM trips WHERE id=?", (tid,)):
        raise HTTPException(404, "여행을 찾을 수 없습니다")
    title = (payload.get("title") or "").strip()
    try:
        amount = int(payload.get("amount") or 0)
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "금액은 숫자여야 합니다")
    if not title or amount <= 0:
        raise HTTPException(400, "내용과 금액(0보다 큰 숫자)을 입력하세요")
    nxt = (db.query_one("SELECT COALESCE(MAX(sort_order),-1)+1 AS n FROM trip_costs WHERE trip_id=?", (tid,)) or {})["n"]
    with db.tx() as c:
        cur = c.execute("INSERT INTO trip_costs(trip_id, date, title, amount, sort_order, created_at) VALUES (?,?,?,?,?,?)",
                        (tid, _place_date_or_none(payload.get("date")), title, amount, nxt, utils.now_iso()))
        new_id = cur.lastrowid
    return {"ok": True, "id": new_id}


@router.patch("/costs/{cid}")
def update_cost(cid: int, payload: dict):
    row = db.query_one("SELECT * FROM trip_costs WHERE id=?", (cid,))
    if not row:
        raise HTTPException(404, "경비 항목을 찾을 수 없습니다")
    sets, vals = [], []
    if "title" in payload:
        title = (payload.get("title") or "").strip()
        if not title:
            raise HTTPException(400, "내용을 입력하세요")
        sets.append("title=?"); vals.append(title)
    if "date" in payload:
        sets.append("date=?"); vals.append(_place_date_or_none(payload.get("date")))
    if "amount" in payload:
        try:
            amount = int(payload.get("amount") or 0)
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "금액은 숫자여야 합니다")
        if amount <= 0:
            raise HTTPException(400, "금액은 0보다 커야 합니다")
        sets.append("amount=?"); vals.append(amount)
    if not sets:
        return {"ok": True}
    vals.append(cid)
    with db.tx() as c:
        c.execute(f"UPDATE trip_costs SET {', '.join(sets)} WHERE id=?", tuple(vals))
    return {"ok": True}


@router.delete("/costs/{cid}")
def delete_cost(cid: int):
    with db.tx() as c:
        c.execute("DELETE FROM trip_costs WHERE id=?", (cid,))
    return {"ok": True}


@router.patch("/{tid}/weather")
def set_weather(tid: int, payload: dict):
    """날짜별 날씨·기온 메모 저장(빈 문자열이면 삭제)."""
    if not db.query_one("SELECT id FROM trips WHERE id=?", (tid,)):
        raise HTTPException(404, "여행을 찾을 수 없습니다")
    d = (payload.get("date") or "").strip()
    if not d:
        raise HTTPException(400, "날짜를 입력하세요")
    w = (payload.get("weather") or "").strip()
    with db.tx() as c:
        if w:
            c.execute("INSERT INTO trip_weather(trip_id, date, weather) VALUES (?,?,?) "
                      "ON CONFLICT(trip_id, date) DO UPDATE SET weather=excluded.weather", (tid, d, w))
        else:
            c.execute("DELETE FROM trip_weather WHERE trip_id=? AND date=?", (tid, d))
    return {"ok": True}


@router.post("/{tid}/export")
def export_trip_pdf(tid: int):
    """여행 PDF 내보내기(11) — 일정+사진. album_exports에 modules='trips'로 이력 등록."""
    from ..trip import pdf as trip_pdf
    try:
        pdf, rel = trip_pdf.build_trip_pdf(tid)
    except FileNotFoundError:
        raise HTTPException(404, "여행을 찾을 수 없습니다")
    except ImportError as e:
        raise HTTPException(503, f"서버에 reportlab이 설치되어 있지 않아요 — 'pip install reportlab' 후 서버 재시작 ({type(e).__name__})")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"PDF 생성 실패 — {type(e).__name__}: {e}")
    with db.tx() as c:
        cur = c.execute("INSERT INTO album_exports(date_from, date_to, modules, rel_path, bytes, status, created_at) "
                        "VALUES (?,?,?,?,?,?,?)",
                        (db.query_one("SELECT start_date, end_date FROM trips WHERE id=?", (tid,))["start_date"],
                         (db.query_one("SELECT start_date, end_date FROM trips WHERE id=?", (tid,))["end_date"] or ""),
                         "trips", rel, len(pdf), "done", utils.now_iso()))
        eid = cur.lastrowid
    return {"id": eid, "rel_path": rel, "bytes": len(pdf)}