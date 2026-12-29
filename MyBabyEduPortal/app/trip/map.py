# -*- coding: utf-8 -*-
"""모듈 12 — 방문 도시 지도 SVG 생성 (drawmap GeoJSON → 경량 SVG).

`drawmap_southkorea/skorea-municipalities-2018-geo.json`(외부·18MB)을 읽고 draw_map.py의
시·군 그룹핑 로직을 재사용한다: 광역시/특별시 → 도시 단위(SIDO_NAMES[code[:2]]),
도 → 시·군 단위(구는 시 이름으로 병합). 울릉군 제외.

shapely/matplotlib 은 앱에 미도입 원칙 — 순수 Python으로:
링 사전 서브샘플 + Douglas-Peucker 단순화 + 정사각형투영(중위도 코사인 보정).

출력(커밋되는 앱 에셋 — `python -m app.trip_map` 로 재생성):
  app/assets/korea-municipalities.svg — feature 별 `<path data-unit="시·군명">`
                                         (프론트엔드가 방문 횟수별 색칠 + 핀).
  app/assets/korea-map-units.json     — {unit: {cx, cy}} 핀 앵커(SVG 좌표 중심).
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

# 외부 GeoJSON(drawmap_southkorea) — 빌드 시점 참조용(저장소에 커밋하지 않음)
GEOJSON = Path(r"E:\SEMCOWork\Session49_MyBabyPortal\drawmap_southkorea\skorea-municipalities-2018-geo.json")
ASSETS = Path(__file__).resolve().parent / "assets"
SVG_OUT = ASSETS / "korea-municipalities.svg"
UNITS_OUT = ASSETS / "korea-map-units.json"

# ── draw_map.py 재사용 ──
METRO_CODES = {"11", "21", "22", "23", "24", "25", "26"}
SIDO_NAMES = {
    "11": "서울특별시", "21": "부산광역시", "22": "대구광역시", "23": "인천광역시",
    "24": "광주광역시", "25": "대전광역시", "26": "울산광역시", "29": "세종특별자치시",
    "31": "경기도", "32": "강원도", "33": "충청북도", "34": "충청남도",
    "35": "전라북도", "36": "전라남도", "37": "경상북도", "38": "경상남도",
    "39": "제주특별자치도",
}
SKIP_NAMES = {"울릉군"}            # 울릉도·독도 제외(draw_map.py와 동일)

SEA_COLOR = "#dce8f5"              # 바다
LAND_COLOR = "#eae6de"             # 미방문 기본색(프론트엔드가 덮어씀)
EDGE_COLOR = "#ffffff"             # 경계

SVG_W = 640                        # viewBox 폭(높이는 종횡비로 계산)
PAD = 16
DP_TOL_DEG = 0.006                 # 단순화 허용오차(도, 약 600m)
PRE_SUBSAMPLE = 700                # 링 사전 서브샘플 상한(DP 재귀 깊이 제한)


def unit_of(name: str, code: str) -> str:
    """GeoJSON feature → 표시 단위(draw_map.py 그룹핑)."""
    if code[:2] in METRO_CODES:
        return SIDO_NAMES.get(code[:2], name)
    return name[: name.index("시") + 1] if "시" in name else name


def _exterior_rings(geom):
    """MultiPolygon/Polygon → 외곽 링 목록(내는 무시 — 양식화 지도)."""
    t, c = geom["type"], geom["coordinates"]
    if t == "Polygon":
        return [c[0]]
    if t == "MultiPolygon":
        return [poly[0] for poly in c]
    return []


def _subsample(ring, max_pts):
    n = len(ring)
    if n <= max_pts:
        return ring
    step = n / float(max_pts)
    out = [ring[min(round(i * step), n - 1)] for i in range(max_pts)]
    if out[-1] != ring[-1]:
        out.append(ring[-1])
    return out


def _perp2(p, a, b):
    """점 p → 선분 ab 의 수직거리 제곱."""
    px, py = p
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    denom = dx * dx + dy * dy
    if denom == 0:
        return (px - ax) ** 2 + (py - ay) ** 2
    t = ((px - ax) * dx + (py - ay) * dy) / denom
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return (px - (ax + t * dx)) ** 2 + (py - (ay + t * dy)) ** 2


def _dp(points, tol2):
    """Douglas-Peucker(재귀 — 링을 미리 700점 이하로 줄여 깊이를 제한)."""
    if len(points) < 3:
        return points
    dmax, idx = 0.0, -1
    a, b = points[0], points[-1]
    for i in range(1, len(points) - 1):
        d = _perp2(points[i], a, b)
        if d > dmax:
            dmax, idx = d, i
    if dmax > tol2 and idx > 0:
        left = _dp(points[: idx + 1], tol2)
        right = _dp(points[idx:], tol2)
        return left[:-1] + right
    return [points[0], points[-1]]


def simplify_ring(ring):
    r = _subsample(ring, PRE_SUBSAMPLE)
    if len(r) < 3:
        return r
    return _dp(r, DP_TOL_DEG * DP_TOL_DEG)


def main():
    sys.setrecursionlimit(6000)
    if not GEOJSON.exists():
        raise SystemExit(f"GeoJSON 없음: {GEOJSON}")
    gj = json.loads(GEOJSON.read_text(encoding="utf-8"))

    units: dict[str, list] = {}
    minx = miny = 1e9
    maxx = maxy = -1e9
    for ft in gj["features"]:
        name = ft["properties"]["name"]
        code = ft["properties"]["code"]
        if name in SKIP_NAMES:
            continue
        rings = [simplify_ring(rg) for rg in _exterior_rings(ft["geometry"])]
        rings = [rg for rg in rings if len(rg) >= 3]
        if not rings:
            continue
        units.setdefault(unit_of(name, code), []).append(rings)
        for rg in rings:
            for lng, lat in rg:
                if lng < minx: minx = lng
                if lng > maxx: maxx = lng
                if lat < miny: miny = lat
                if lat > maxy: maxy = lat

    # 정사각형투영: 중위도 코사인으로 경도 수축 보정(가로 늘어남 방지)
    cosk = math.cos(math.radians((miny + maxy) / 2))
    x_span = (maxx - minx) * cosk
    y_span = maxy - miny
    scale = (SVG_W - 2 * PAD) / x_span
    svg_h = round(y_span * scale) + 2 * PAD

    def px(lng, lat):
        return (lng - minx) * cosk * scale + PAD, (maxy - lat) * scale + PAD

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SVG_W} {svg_h}" width="{SVG_W}" height="{svg_h}">',
        f'<style>path{{fill:{LAND_COLOR};stroke:{EDGE_COLOR};stroke-width:.4;stroke-linejoin:round}}</style>',
        f'<rect width="{SVG_W}" height="{svg_h}" fill="{SEA_COLOR}"/>',
    ]
    centroids: dict[str, dict] = {}
    for unit, feat_rings in units.items():
        # 핀 앵커: 이 단위의 가장 큰 feature((bbox 면적)) 중심
        best, best_area = None, -1.0
        for rings in feat_rings:
            xs = [p[0] for rg in rings for p in rg]
            ys = [p[1] for rg in rings for p in rg]
            area = (max(xs) - min(xs)) * (max(ys) - min(ys))
            if area > best_area:
                best_area, best = area, rings
        main_ring = max(best, key=len)
        clng = sum(p[0] for p in main_ring) / len(main_ring)
        clat = sum(p[1] for p in main_ring) / len(main_ring)
        cx, cy = px(clng, clat)
        centroids[unit] = {"cx": round(cx, 1), "cy": round(cy, 1)}
        for rings in feat_rings:
            sub = []
            for rg in rings:
                pts = "L".join(f"{x:.1f} {y:.1f}" for x, y in (px(lng, lat) for lng, lat in rg))
                sub.append("M" + pts + "Z")
            parts.append(f'<path data-unit="{unit}" d="{" ".join(sub)}"/>')
    parts.append("</svg>")

    ASSETS.mkdir(parents=True, exist_ok=True)
    SVG_OUT.write_text("\n".join(parts), encoding="utf-8")
    UNITS_OUT.write_text(json.dumps(centroids, ensure_ascii=False), encoding="utf-8")
    print(f"SVG  : {SVG_OUT}  ({SVG_OUT.stat().st_size / 1024:.0f} KB)  viewBox=0 0 {SVG_W} {svg_h}")
    print(f"units: {len(centroids)}개 단위 → {UNITS_OUT.name}")


if __name__ == "__main__":
    main()