# -*- coding: utf-8 -*-
"""세계 지도 SVG 에셋 생성기 — world-atlas TopoJSON(110m) → app/assets/world.svg.

외부 라이브러리 없이 TopoJSON 아크(델타 인코딩)를 직접 디코딩하고,
Douglas-Peucker 단순화 + 적도 중심 투영(equirectangular)으로 경량 SVG를 만든다.
프론트 핀 좌표는 같은 공식: x=(lng+180)/360*1000, y=(90-lat)/180*500 (viewBox 0 0 1000 500).

사용법: python -m app.trip_world [입력 TopoJSON 경로]
  입력 미지정 시 https://cdn.jsdelivr.net/npm/world-atlas@2/countries-110m.json 다운로드.
"""
from __future__ import annotations

import io
import json
import math
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SVG_OUT = ROOT / "app" / "assets" / "world.svg"
URL = "https://cdn.jsdelivr.net/npm/world-atlas@2/countries-110m.json"
W, H = 1000, 500
SEA, LAND, EDGE = "#eaf4fb", "#f3e2c7", "#b8a88f"


def decode_arcs(topo):
    """TopoJSON 아크 → 절대 좌표 리스트(델타 복원 + transform)."""
    sx, sy = topo["transform"]["scale"]
    tx, ty = topo["transform"]["translate"]
    out = []
    for arc in topo["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += dx; y += dy
            pts.append((tx + x * sx, ty + y * sy))
        out.append(pts)
    return out


def stitch(ring_refs, arcs):
    """폴리곤 링(아크 인덱스 시퀀스) → 점 리스트. 음수 인덱스는 역방향."""
    pts = []
    for ref in ring_refs:
        arc = arcs[-ref - 1][::-1] if ref < 0 else arcs[ref]
        if pts:
            pts.extend(arc[1:])
        else:
            pts.extend(arc)
    return pts


def _dp(pts, tol2):
    if len(pts) <= 2:
        return pts
    ax, ay = pts[0]; bx, by = pts[-1]
    dx, dy = bx - ax, by - ay
    denom = math.hypot(dx, dy) or 1.0
    best_i, best_d = 0, -1.0
    for i in range(1, len(pts) - 1):
        d = abs(dy * pts[i][0] - dx * pts[i][1] + bx * ay - by * ax) / denom
        if d > best_d:
            best_d, best_i = d, i
    if best_d * best_d > tol2:
        return _dp(pts[:best_i + 1], tol2)[:-1] + _dp(pts[best_i:], tol2)
    return [pts[0], pts[-1]]


def simplify(ring, tol=0.35):
    if len(ring) > 2 and ring[0] == ring[-1]:
        body = _dp(ring[:-1], tol * tol)
        return body + [body[0]]
    return _dp(ring, tol * tol)


def build(topo) -> str:
    arcs = decode_arcs(topo)
    geoms = topo["objects"]["countries"]["geometries"]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
             f'<style>path{{fill:{LAND};stroke:{EDGE};stroke-width:.5;stroke-linejoin:round}}</style>',
             f'<rect width="{W}" height="{H}" fill="{SEA}"/>']
    for g in geoms:
        polys = g["arcs"] if g["type"] == "MultiPolygon" else [g["arcs"]]
        for poly in polys:
            for ring_refs in poly:
                ring = simplify(stitch(ring_refs, arcs))
                if len(ring) < 3:
                    continue
                # 경도 ±180 경계(안티메리디안)를 가로지르는 구간은 경로를 끊어
                # 지도 전체를 가로지르는 직선(스트릭)이 생기지 않게 한다.
                segs, cur = [], []
                for lng, lat in ring:
                    if cur and abs(lng - cur[-1][0]) > 180:
                        segs.append(cur); cur = []
                    cur.append((lng, lat))
                if cur: segs.append(cur)
                for seg in segs:
                    if len(seg) < 2: continue
                    dd = "M" + " L".join(f"{(lng + 180) / 360 * W:.1f} {(90 - lat) / 180 * H:.1f}" for lng, lat in seg)
                    parts.append(f'<path d="{dd}"/>')
    parts.append("</svg>")
    return "\n".join(parts)


def main(src: str | None = None):
    if src:
        data = Path(src).read_bytes()
    else:
        with urllib.request.urlopen(URL, timeout=60) as r:
            data = r.read()
    svg = build(json.loads(data))
    SVG_OUT.write_bytes(svg.encode("utf-8"))
    print(f"SVG : {SVG_OUT} ({SVG_OUT.stat().st_size / 1024:.0f} KB) viewBox=0 0 {W} {H}")


if __name__ == "__main__":
    import sys
    main(sys.argv[1] if len(sys.argv) > 1 else None)
