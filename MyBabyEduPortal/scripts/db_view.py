"""SQLite DB(portal.db) HTML 뷰어 / CSV 익스포터 — 유지보수 도구.

.db는 바이너리(B-tree 페이지)라 텍스트 에디터로 열면 깨져 보인다.
이 스크립트는 DB를 읽기 전용(mode=ro)으로 열어 보기 좋은 형태로 바꿔준다.

사용법 (프로젝트 루트에서):
  python scripts/db_view.py                        # data/portal.db → db_view.html
  python scripts/db_view.py --db C:\\path\\portal.db
  python scripts/db_view.py --out report.html      # 출력 HTML 경로
  python scripts/db_view.py --table settings,diary_kid_entries   # 특정 테이블만(쉼표)
  python scripts/db_view.py --limit 0              # 테이블당 행 한도(기본 5000, 0=무제한)
  python scripts/db_view.py --csv csv_out          # 테이블별 CSV도 동시 출력(UTF-8 BOM — Excel 한글 안전)

완결된 단일 HTML 파일 — 브라우저에서 더블클릭으로 열고,
테이블 단위 검색·컬럼 정렬을 브라우저에서 직접 지원한다(외부 라이브러리/서버 불필요).
"""
from __future__ import annotations

import argparse
import csv
import html
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "portal.db"


def fmt_cell(v) -> str:
    """셀 값 → HTML 문자열."""
    if v is None:
        return '<span class="null">NULL</span>'
    if isinstance(v, (bytes, bytearray)):
        return f'<span class="blob">[BLOB {len(v)}B]</span>'
    return html.escape(str(v))


def fmt_cell_text(v) -> str:
    """CSV/검색용 평문."""
    if v is None:
        return ""
    if isinstance(v, (bytes, bytearray)):
        return f"[BLOB {len(v)}B]"
    return str(v)


def connect_ro(db: Path) -> sqlite3.Connection:
    uri = f"file:{db.as_posix()}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.row_factory = sqlite3.Row
    return con


def table_names(con: sqlite3.Connection) -> list[str]:
    rows = con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [r["name"] for r in rows]


def read_table(con: sqlite3.Connection, name: str, limit: int):
    cols = [c["name"] for c in con.execute(f"PRAGMA table_info('{name}')")]
    n = con.execute(f"SELECT COUNT(*) FROM '{name}'").fetchone()[0]
    q = f"SELECT * FROM '{name}'" + (f" LIMIT {limit + 1}" if limit > 0 else "")
    rows = con.execute(q).fetchall()
    truncated = limit > 0 and len(rows) > limit
    if truncated:
        rows = rows[:limit]
    return cols, n, rows, truncated


def build_html(db: Path, data: list[tuple]) -> str:
    """data: [(table, cols, total, rows, truncated)] → 단일 HTML 문자열."""
    total_rows = sum(len(rows) for _, _, _, rows, _ in data)
    parts: list[str] = []
    parts.append(f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(db.name)} 뷰어</title>
<style>
  :root {{ --ink:#4a4458; --muted:#9a93a8; --line:#f0e6ef; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:#fbf7f4; color:var(--ink);
         font-family:"Segoe UI","Malgun Gothic",sans-serif; font-size:14px; }}
  header {{ padding:22px 28px 14px; }}
  h1 {{ margin:0 0 6px; font-size:22px; }}
  .meta {{ color:var(--muted); font-size:12.5px; line-height:1.7; }}
  .toc {{ margin:14px 28px 6px; display:flex; flex-wrap:wrap; gap:8px; }}
  .toc a {{ text-decoration:none; color:var(--ink); background:#fff; border:1px solid var(--line);
            border-radius:999px; padding:5px 13px; font-size:12.5px; }}
  .toc a b {{ color:#c2688f; font-weight:600; }}
  .toc a:hover {{ background:#fdf0f6; }}
  section.card {{ background:#fff; border:1px solid var(--line); border-radius:14px;
                  margin:16px 28px; padding:14px 16px 16px; box-shadow:0 1px 4px rgba(120,90,110,.06); }}
  .bar {{ display:flex; align-items:center; gap:12px; flex-wrap:wrap; margin-bottom:10px; }}
  .bar h2 {{ margin:0; font-size:16px; }}
  .cnt {{ color:var(--muted); font-size:12.5px; font-weight:400; }}
  .trunc {{ color:#c98a3d; font-size:12px; }}
  .bar input {{ margin-left:auto; border:1px solid var(--line); border-radius:999px;
                padding:6px 14px; font-size:13px; width:220px; outline:none; background:#fdfbf9; }}
  .bar input:focus {{ border-color:#e3b8cd; }}
  .shown {{ color:var(--muted); font-size:12px; min-width:70px; }}
  .wrap {{ overflow-x:auto; border:1px solid var(--line); border-radius:10px; }}
  table {{ border-collapse:collapse; width:100%; font-size:12.8px; }}
  thead th {{ position:sticky; top:0; background:#f6ecf3; color:#7c5a70; text-align:left;
              padding:7px 10px; border-bottom:1px solid var(--line); cursor:pointer;
              white-space:nowrap; user-select:none; }}
  thead th:hover {{ background:#f0e0ec; }}
  thead th .arrow {{ font-size:10px; color:#c2688f; }}
  tbody td {{ padding:6px 10px; border-bottom:1px solid #f8f1f6; vertical-align:top;
              max-width:420px; overflow-wrap:anywhere; white-space:pre-wrap; }}
  tbody tr:nth-child(even) {{ background:#fdf9fb; }}
  tbody tr:hover {{ background:#fbf0f5; }}
  .null {{ color:#c9c2d4; font-style:italic; }}
  .blob {{ color:#7a9ec9; }}
  footer {{ color:var(--muted); font-size:12px; margin:20px 28px 30px; }}
</style></head><body>
<header>
  <h1>{html.escape(db.name)} 뷰어</h1>
  <div class="meta">
    경로: {html.escape(str(db))} · 크기: {db.stat().st_size / 1024:.0f} KB ·
    생성: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}<br>
    테이블 {len(data)}개 · 표시 행 {total_rows:,}개 · 읽기 전용(mode=ro) — DB를 절대 수정하지 않는다
  </div>
</header>
<nav class="toc">""")
    for name, cols, total, rows, trunc in data:
        parts.append(f'<a href="#t-{html.escape(name)}">{html.escape(name)} <b>{total:,}</b></a>')
    parts.append("</nav>\n")

    for ti, (name, cols, total, rows, trunc) in enumerate(data):
        parts.append(f"""<section class="card" id="t-{html.escape(name)}">
  <div class="bar">
    <h2>{html.escape(name)} <span class="cnt">{total:,}행</span>""")
        if trunc:
            parts.append(f' <span class="trunc">— {len(rows):,}행 표시(상위 절단, --limit 0으로 전체)</span>')
        parts.append(f"""</h2>
    <span class="shown" id="shown-{ti}"></span>
    <input class="q" data-t="{ti}" placeholder="이 테이블 검색…">
  </div>
  <div class="wrap"><table id="tb-{ti}">
  <thead><tr>""")
        for ci, c in enumerate(cols):
            parts.append(f'<th onclick="sortBy({ti},{ci},this)">{html.escape(c)} <span class="arrow"></span></th>')
        parts.append("</tr></thead><tbody>\n")
        for r in rows:
            parts.append("<tr>" + "".join(f"<td>{fmt_cell(r[c])}</td>" for c in cols) + "</tr>\n")
        parts.append("</tbody></table></div></section>\n")

    parts.append("""<footer>읽기 전용 뷰어 · 검색 입력 시 표시 행 수가 즉시 갱신됩니다 · 컬럼 헤더 클릭 = 정렬(다시 클릭 = 반대 방향)</footer>
<script>
document.querySelectorAll('input.q').forEach(function(inp){
  inp.addEventListener('input',function(){
    var ti=inp.dataset.t, tb=document.getElementById('tb-'+ti);
    var q=inp.value.trim().toLowerCase(), n=0, total=tb.tBodies[0].rows.length;
    for(var i=0;i<total;i++){
      var row=tb.tBodies[0].rows[i], hit=!q;
      if(q){ for(var j=0;j<row.cells.length;j++){
        if(row.cells[j].textContent.toLowerCase().indexOf(q)>=0){ hit=true; break; } } }
      row.style.display=hit?'':'none'; if(hit) n++;
    }
    document.getElementById('shown-'+ti).textContent=n+' / '+total+'행';
  });
});
var sortState={ti:-1, ci:-1, dir:1};
function sortBy(ti,ci,th){
  if(sortState.ti===ti && sortState.ci===ci) sortState.dir*=-1;
  else { sortState.ti=ti; sortState.ci=ci; sortState.dir=1; }
  var tb=document.getElementById('tb-'+ti), body=tb.tBodies[0];
  var rows=Array.prototype.slice.call(body.rows);
  rows.sort(function(a,b){
    var x=a.cells[ci].textContent.trim(), y=b.cells[ci].textContent.trim();
    var nx=parseFloat(x.replace(/,/g,'')), ny=parseFloat(y.replace(/,/g,''));
    var r=(!isNaN(nx)&&!isNaN(ny))?nx-ny:x.localeCompare(y,'ko');
    return sortState.dir*r;
  });
  rows.forEach(function(r){ body.appendChild(r); });
  tb.querySelectorAll('thead th .arrow').forEach(function(s){ s.textContent=''; });
  th.querySelector('.arrow').textContent=sortState.dir>0?'▲':'▼';
}
document.querySelectorAll('.card').forEach(function(card){
  var ti=card.querySelector('input.q').dataset.t;
  document.getElementById('shown-'+ti).textContent=
    document.getElementById('tb-'+ti).tBodies[0].rows.length+'행';
});
</script>
</body></html>""")
    return "".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser(description="portal.db HTML 뷰어 / CSV 익스포터 (읽기 전용)")
    ap.add_argument("--db", default=str(DEFAULT_DB), help="DB 경로 (기본: data/portal.db)")
    ap.add_argument("--out", default="db_view.html", help="출력 HTML (기본: ./db_view.html)")
    ap.add_argument("--table", default="", help="특정 테이블만(쉼표 구분)")
    ap.add_argument("--limit", type=int, default=5000, help="테이블당 표시 행 한도 (기본 5000, 0=무제한)")
    ap.add_argument("--csv", default="", metavar="DIR", help="테이블별 CSV도 이 디렉터리에 출력(UTF-8 BOM)")
    args = ap.parse_args()

    db = Path(args.db)
    if not db.exists():
        print(f"DB not found: {db}")
        return 1

    con = connect_ro(db)
    names = table_names(con)
    if args.table:
        want = {t.strip() for t in args.table.split(",") if t.strip()}
        missing = want - set(names)
        if missing:
            print("no such tables:", ", ".join(sorted(missing)))
            print("available:", ", ".join(names))
            return 1
        names = [n for n in names if n in want]

    data = []
    for name in names:
        cols, total, rows, trunc = read_table(con, name, args.limit)
        data.append((name, cols, total, rows, trunc))
    con.close()

    out = Path(args.out)
    out.write_text(build_html(db, data), encoding="utf-8")
    print(f"HTML: {out} ({out.stat().st_size / 1024:.0f} KB) — tables={len(data)}")

    if args.csv:
        cdir = Path(args.csv)
        cdir.mkdir(parents=True, exist_ok=True)
        con = connect_ro(db)
        for name, cols, total, rows, trunc in data:
            p = cdir / f"{name}.csv"
            with open(p, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(cols)
                for r in rows:
                    w.writerow([fmt_cell_text(r[c]) for c in cols])
            print(f"CSV: {p} ({len(rows)}행)")
        con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())