"""모듈 5 — 성장 탭: 매일의 공부 누적 (할당량 없음 — 매일매일 쌓이기만 한다).

- 수동 과목(국어·수학·영어=분, 독서=권 등): 직접 입력(value).
- 자동 과목(영어 말하기): 포털 영어 학습 녹음 시간 합(english_attempts.duration_sec, WAV 헤더에서 계산).
- 그래프: 일별 막대 = 과목별 '기준 대비 비율'(value/baseline)의 합(스택) — 기준 1.0 = 과목별 일일 표준.
- 기준값(baseline)·과목은 설정에서 관리(추가/수정). 자동 과목은 이름·종류·삭제 고정, 기준만 조정.
- 내일은 오늘보다 많이 — 할당량 상한을 두지 않고, 어제 대비 증감 표시로 격려.
"""
from __future__ import annotations

import datetime as _dt

from fastapi import APIRouter, HTTPException, Query

from .. import db, llm, utils

router = APIRouter(prefix="/api/v1/progress", tags=["progress"])

_KINDS = {"minutes": "분", "books": "권", "count": "개"}


def _to_float(v, msg: str = "값은 숫자여야 해요") -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        raise HTTPException(400, msg)


def _to_int(v, msg: str) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        raise HTTPException(400, msg)


def _subjects() -> list:
    rows = db.query("SELECT id, name, kind, baseline, auto, sort FROM progress_subjects ORDER BY sort, id")
    return [dict(r) for r in rows]


@router.get("/status")
def status():
    return {"implemented": True, "note": "성장 — 오늘 한 만큼이 매일매일 쌓인다(할당량 없음)"}


@router.get("/subjects")
def list_subjects():
    return {"subjects": _subjects()}


@router.post("/subjects")
def create_subject(payload: dict):
    name = (payload.get("name") or "").strip()
    kind = (payload.get("kind") or "minutes").strip()
    baseline = _to_float(payload.get("baseline"), "기준값은 숫자여야 해요")
    if not name:
        raise HTTPException(400, "과목 이름을 입력해요")
    if kind not in _KINDS:
        raise HTTPException(400, "과목 종류는 분/권/개 중 하나여야 해요")
    if baseline <= 0:
        raise HTTPException(400, "기준값은 0보다 커야 해요")
    with db.tx() as c:
        nxt = c.execute("SELECT COALESCE(MAX(sort), 0) FROM progress_subjects").fetchone()[0] + 1
        cur = c.execute("INSERT INTO progress_subjects(name, kind, baseline, auto, sort, created_at) "
                        "VALUES (?,?,?,0,?,?)",
                        (name, kind, baseline, nxt, utils.now_iso()))
        return {"id": cur.lastrowid}


@router.patch("/subjects/{sid}")
def update_subject(sid: int, payload: dict):
    sub = db.query_one("SELECT * FROM progress_subjects WHERE id=?", (sid,))
    if not sub:
        raise HTTPException(404, "과목을 찾을 수 없어요")
    name = sub["name"]
    kind = sub["kind"]
    baseline = sub["baseline"]
    if "name" in payload:
        name = (payload.get("name") or "").strip()
    if "kind" in payload:
        kind = (payload.get("kind") or "").strip()
    if "baseline" in payload:
        baseline = _to_float(payload.get("baseline"), "기준값은 숫자여야 해요")
    if sub["auto"] and ("name" in payload or "kind" in payload):
        raise HTTPException(400, "자동 과목(포털 녹음)은 이름·종류를 바꿀 수 없어요 — 기준값만 조정 가능")
    if not name:
        raise HTTPException(400, "과목 이름을 입력해요")
    if kind not in _KINDS:
        raise HTTPException(400, "과목 종류는 분/권/개 중 하나여야 해요")
    if baseline <= 0:
        raise HTTPException(400, "기준값은 0보다 커야 해요")
    with db.tx() as c:
        c.execute("UPDATE progress_subjects SET name=?, kind=?, baseline=? WHERE id=?",
                  (name, kind, baseline, sid))
    return {"ok": True}


@router.delete("/subjects/{sid}")
def delete_subject(sid: int):
    sub = db.query_one("SELECT * FROM progress_subjects WHERE id=?", (sid,))
    if not sub:
        raise HTTPException(404, "과목을 찾을 수 없어요")
    if sub["auto"]:
        raise HTTPException(400, "자동 과목은 삭제할 수 없어요")
    n = db.query_one("SELECT COUNT(*) AS n FROM progress_logs WHERE subject_id=?", (sid,))["n"]
    if n:
        raise HTTPException(409, f"이 과목의 기록이 {n}건 있어요 — 기록 보호를 위해 삭제할 수 없어요")
    with db.tx() as c:
        c.execute("DELETE FROM progress_subjects WHERE id=?", (sid,))
    return {"ok": True}


@router.get("/logs")
def list_logs(from_: str | None = Query(None, alias="from"), to: str | None = None):
    sql = "SELECT * FROM progress_logs"
    params: list = []
    if from_ or to:
        sql += " WHERE log_date BETWEEN ? AND ?"
        params = [from_ or "1900-01-01", to or "2999-12-31"]
    sql += " ORDER BY log_date DESC"
    return {"logs": [dict(r) for r in db.query(sql, tuple(params))]}


@router.post("/logs")
def create_log(payload: dict):
    """수동 과목 일별 기록 upsert — (과목, 날짜)당 1행. 자동 과목은 거부(녹음에서 자동 합산)."""
    sid = _to_int(payload.get("subject_id"), "과목을 선택해요")
    value = _to_float(payload.get("value"), "값은 숫자여야 해요")
    if value < 0:
        raise HTTPException(400, "값은 0 이상이어야 해요")
    date = (payload.get("log_date") or utils.now_iso()[:10]).strip()
    sub = db.query_one("SELECT * FROM progress_subjects WHERE id=?", (sid,))
    if not sub:
        raise HTTPException(404, "과목을 찾을 수 없어요")
    if sub["auto"]:
        raise HTTPException(400, "자동 과목은 포털 녹음에서 자동으로 기록돼요 — 직접 입력은 불가")
    note = payload.get("note")
    with db.tx() as c:
        row = c.execute("SELECT id FROM progress_logs WHERE subject_id=? AND log_date=?", (sid, date)).fetchone()
        if row:
            c.execute("UPDATE progress_logs SET value=?, minutes=?, note=COALESCE(?, note), created_at=? WHERE id=?",
                      (value, int(round(value)) if sub["kind"] == "minutes" else value, note, utils.now_iso(), row["id"]))
            lid = row["id"]
        else:
            cur = c.execute("INSERT INTO progress_logs(subject_id, log_date, minutes, value, note, source, created_at) "
                            "VALUES (?,?,?,?,?,?,?)",
                            (sid, date, int(round(value)) if sub["kind"] == "minutes" else None,
                             value, note, "manual", utils.now_iso()))
            lid = cur.lastrowid
        # 그 날의 평가 캐시는 무효화 — 기록이 바뀌면 다시 생성하게 한다
        c.execute("DELETE FROM progress_evaluations WHERE log_date=?", (date,))
    return {"ok": True, "id": lid}


@router.get("/daily")
def daily(from_: str | None = Query(None, alias="from"), to: str | None = None):
    """일별 누적 — 과목별 값 + 기준 대비 비율(units) + 합계. 자동 과목은 녹음 시간(분)으로 합산."""
    tdy = _dt.date.today()
    try:
        d_from = _dt.date.fromisoformat(from_) if from_ else tdy - _dt.timedelta(days=29)
        d_to = _dt.date.fromisoformat(to) if to else tdy
    except ValueError:
        raise HTTPException(400, "날짜 형식이 잘못됐어요 (YYYY-MM-DD)")
    if d_to < d_from or (d_to - d_from).days > 400:
        raise HTTPException(400, "날짜 범위가 잘못됐어요 (최대 400일)")
    subjects = _subjects()
    # 정규화: 과목 수로 나눠 '모든 과목 만근 = 1.0' 기준선을 의미 있게 만든다
    # (과목별 share = (입력값÷기준값)÷과목수 — 국어 +10분은 국어 막대(하루의 1/N)의 1/3 추가)
    n_sub = max(1, len([s for s in subjects if s["baseline"]]))
    f_s, t_s = d_from.isoformat(), d_to.isoformat()
    manual = {}
    for r in db.query("SELECT subject_id, log_date, value, minutes FROM progress_logs "
                      "WHERE log_date BETWEEN ? AND ?", (f_s, t_s)):
        v = r["value"]
        if v is None:
            v = r["minutes"] or 0
        manual[(r["subject_id"], r["log_date"])] = float(v or 0)
    auto_min = {}
    for r in db.query("SELECT substr(created_at,1,10) AS d, SUM(duration_sec)/60.0 AS m FROM english_attempts "
                      "WHERE duration_sec IS NOT NULL AND substr(created_at,1,10) BETWEEN ? AND ? GROUP BY d",
                      (f_s, t_s)):
        auto_min[r["d"]] = float(r["m"] or 0)
    eval_dates = {r["log_date"] for r in db.query(
        "SELECT log_date FROM progress_evaluations WHERE log_date BETWEEN ? AND ?", (f_s, t_s))}
    days = []
    d = d_from
    while d <= d_to:
        ds = d.isoformat()
        items = []
        total = 0.0
        for s in subjects:
            val = round(auto_min.get(ds, 0.0), 1) if s["auto"] else manual.get((s["id"], ds), 0.0)
            ratio = round(val / s["baseline"], 3) if s["baseline"] else 0.0   # 달성률(기준=1.0)
            units = round(ratio / n_sub, 3)                                    # 막대 share(만근 합=1.0)
            total += units
            items.append({"subject_id": s["id"], "name": s["name"], "kind": s["kind"],
                          "value": val, "units": units, "ratio": ratio,
                          "baseline": s["baseline"], "auto": s["auto"]})
        days.append({"date": ds, "total": round(total, 3), "items": items, "has_eval": ds in eval_dates})
        d += _dt.timedelta(days=1)
    return {"subjects": subjects, "days": days, "kinds": _KINDS, "subject_count": n_sub}


# ── 성장 평가(LLM 분석) — 날짜별 캐시(progress_evaluations), 기록 변경 시 무효화 ──────────

_EVAL_SYSTEM = (
    "너는 아이의 다정한 한국어 공부 코치다. 아래 하루 학습 데이터를 보고 한국어로 코멘트를 쓴다(2~4문장).\n"
    "규칙:\n"
    "- 잘한 과목은 숫자와 함께 구체적으로 칭찬한다(예: '오늘 독서 7권! 어제보다 2권 더 읽었어요!').\n"
    "- 부족했던 과목은 다정하게 언급하고, 내일에 해볼 구체적 행동 1가지를 제안한다.\n"
    "- '단위'·'비율' 같은 어려운 말 대신 분·권 수 등 아이가 알아들을 말로 표현한다.\n"
    "- 긍정적이고 격려하는 어조. 혼내거나 재촉하지 않는다.\n"
    "- 모든 과목을 다 했다면 축하하고, 그 날 데이터가 없으면 한 과목부터 시작해 보자고 격려한다."
)


def _f(v) -> str:
    v = float(v or 0)
    return str(int(v)) if v.is_integer() else f"{v:.1f}"


def _eval_user_prompt(d: str) -> str:
    """평가 user prompt — 그 날 + 전일 비교 + 최근 7일 추이 + 아이 이름."""
    day = daily(from_=d, to=d)["days"][0]
    prev_ds = (_dt.date.fromisoformat(d) - _dt.timedelta(days=1)).isoformat()
    prev = daily(from_=prev_ds, to=prev_ds)["days"][0]
    week = daily(from_=(_dt.date.fromisoformat(d) - _dt.timedelta(days=6)).isoformat(), to=d)["days"]
    kid_row = db.query_one("SELECT value FROM settings WHERE key='kid_name'")
    kid = (kid_row["value"] if kid_row else "") or ""
    prev_by_id = {it["subject_id"]: it for it in prev["items"]}
    lines = [f"날짜: {d}" + (f" · 아이 이름: {kid}" if kid else "")]
    for it in day["items"]:
        p = prev_by_id.get(it["subject_id"])
        pv = p["value"] if p else 0.0
        diff = round(it["value"] - pv, 1)
        unit = _KINDS.get(it["kind"], "")
        delta = (f", 전일 대비 {_f(abs(diff))}{unit} {'늘었음' if diff >= 0 else '줄었음'}"
                 if diff else ", 전일과 동일")
        lines.append(f"- {it['name']}: {_f(it['value'])}{unit} "
                     f"(하루 기준 {_f(it['baseline'])}{unit}, 달성률 {_f(it['ratio'] * 100)}%){delta}"
                     + (" · 자동 기록(포털 영어 녹음 시간)" if it["auto"] else ""))
    week_lines = []
    for w in week:
        ach = sum(it["ratio"] for it in w["items"])
        week_lines.append(f"{w['date'][5:]} 달성률 {_f(ach * 100)}%")
    lines.append("최근 7일 (모든 과목 달성률 합, 100% = 모든 과목이 하루 기준을 채움): " + ", ".join(week_lines))
    lines.append("참고: '달성률'은 과목별 하루 기준 대비 비율. 자동 과목 = 포털 영어 학습의 녹음 시간 합.")
    return "\n".join(lines)


@router.get("/evaluation")
def get_evaluation(date: str | None = None):
    """날짜별 평가 캐시 조회 — {evaluation: {log_date,text,created_at}|null, llm_ready}."""
    d = (date or _dt.date.today().isoformat()).strip()
    try:
        _dt.date.fromisoformat(d)
    except ValueError:
        raise HTTPException(400, "날짜 형식이 잘못됐어요 (YYYY-MM-DD)")
    row = db.query_one("SELECT log_date, text, created_at FROM progress_evaluations WHERE log_date=?", (d,))
    return {"date": d, "evaluation": dict(row) if row else None, "llm_ready": llm.is_available("eval")}


@router.post("/evaluate")
def evaluate(payload: dict):
    """평가 생성(LLM scope='eval' — 없으면 공통 LLM 폴백). 날짜별 캐시, refresh=True면 재생성."""
    d = (payload.get("date") or _dt.date.today().isoformat()).strip()
    try:
        _dt.date.fromisoformat(d)
    except ValueError:
        raise HTTPException(400, "날짜 형식이 잘못됐어요 (YYYY-MM-DD)")
    if not payload.get("refresh"):
        row = db.query_one("SELECT text, created_at FROM progress_evaluations WHERE log_date=?", (d,))
        if row:
            return {"date": d, "text": row["text"], "created_at": row["created_at"], "cached": True}
    if not llm.is_available("eval"):
        raise HTTPException(400, "평가 LLM이 없어요 — 설정 → 성장에서 평가 LLM을 연결해요 (공통 LLM이 설정돼 있으면 그것도 사용돼요)")
    try:
        # 한자 방지 등 출력 언어 규칙은 llm._call_engine이 시스템 프롬프트 끝에 자동 추가(설정→영어)
        text = (llm._call(_EVAL_SYSTEM, _eval_user_prompt(d), scope="eval") or "").strip()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"평가 생성 실패 — {type(e).__name__}: {str(e)[:140]}")
    if not text:
        raise HTTPException(502, "평가 응답이 비어 있어요 — 다시 시도해요")
    now = utils.now_iso()
    with db.tx() as c:
        c.execute("INSERT INTO progress_evaluations(log_date, text, created_at) VALUES (?,?,?) "
                  "ON CONFLICT(log_date) DO UPDATE SET text=excluded.text, created_at=excluded.created_at",
                  (d, text, now))
    return {"date": d, "text": text, "created_at": now, "cached": False,
            "engine": llm._last_call.get("engine", "")}


# ── 성장 내보내기 (PDF) — 앨범 탭과 통합: 월간/주간 그래프 + 매일 평가 ────────────────────
# album_exports 재사용(modules='progress', options_json={"mode": ...}) → 앨범 탭 내보내기
# 목록에(album PDF와 함께) 노출, 다운로드/삭제는 앨범 엔드포인트 그대로 동작.

_PAL = ["#a8d8ea", "#c3e8bd", "#f7c5a8", "#d5c6f0", "#f4b8c1",
        "#f0e2a8", "#bcd5f7", "#e6b8a2", "#b5eadd", "#f2b5d4"]
_KO_DAY = ["월", "화", "수", "목", "금", "토", "일"]


def _period_chunks(mode: str, d_from, d_to):
    """기간을 월간(달력월)/주간(월~일) 청크로 분리 — from~to 범위로 클리핑."""
    import calendar as _cal
    chunks = []
    if mode == "monthly":
        y, m = d_from.year, d_from.month
        while _dt.date(y, m, 1) <= d_to:
            ce = _dt.date(y, m, _cal.monthrange(y, m)[1])
            chunks.append((max(_dt.date(y, m, 1), d_from), min(ce, d_to)))
            m += 1
            if m > 12:
                y, m = y + 1, 1
    else:
        cs = d_from - _dt.timedelta(days=d_from.weekday())
        while cs <= d_to:
            chunks.append((max(cs, d_from), min(cs + _dt.timedelta(days=6), d_to)))
            cs += _dt.timedelta(days=7)
    return chunks


def _chunk_label(mode: str, cs, ce) -> str:
    import calendar as _cal
    if mode == "monthly":
        base = f"{cs.year}년 {cs.month}월"
        last = _cal.monthrange(cs.year, cs.month)[1]
        return base if (cs.day == 1 and ce.day == last) else f"{base} ({cs.day}일~{ce.day}일)"
    return f"{cs.isoformat()} ~ {ce.isoformat()} (월~일)"


def _draw_growth_chart(cv, f_body, days, X, Y, W, H):
    """스택 막대 차트 — 성장 탭 SVG와 동일 구조(일별 합 = 과목별 value÷baseline÷과목수,
    기준 1.0 점선). X,Y = 막대 바닥 좌측(reportlab y는 위로 증가), W,H = 플롯 크기.
    반환: 사용된 최대값(niceMax)."""
    import math
    from reportlab.lib.colors import HexColor
    maxT = max([1.0] + [d["total"] for d in days])
    nice = math.ceil(maxT * 2) / 2
    n = max(len(days), 1)
    slot = W / n
    bw = max(1.5, min(slot - 2.5, 16.0))
    GRID = HexColor("#f0ede6"); LBL = HexColor("#b0a898")
    BASEC = HexColor("#e8b4b8"); BASET = HexColor("#d98d94")
    for frac in (0.0, 0.5, 1.0):
        gy = Y + H * frac
        cv.setStrokeColor(GRID); cv.setLineWidth(0.6); cv.line(X, gy, X + W, gy)
        cv.setFillColor(LBL); cv.setFont(f_body, 7)
        cv.drawRightString(X - 2.5, gy - 2, f"{nice * frac:.1f}" if nice < 2 else f"{nice * frac:.0f}")
    if nice >= 1.0:
        by = Y + H / nice
        cv.setStrokeColor(BASEC); cv.setLineWidth(0.8); cv.setDash(4, 3)
        cv.line(X, by, X + W, by); cv.setDash()
        cv.setFillColor(BASET); cv.setFont(f_body, 7)
        cv.drawRightString(X + W, by + 2, "기준 1.0")
    step = max(1, math.ceil(n / 10))
    for i, d in enumerate(days):
        bx = X + slot * i + (slot - bw) / 2
        yCur = Y
        for j, it in enumerate(d["items"]):
            if it["units"] <= 0:
                continue
            bh = max(H * it["units"] / nice, 0.4)
            cv.setFillColor(HexColor(_PAL[j % len(_PAL)]))
            cv.rect(bx, yCur, bw, bh, stroke=0, fill=1)
            yCur += bh
        if i % step == 0 or i == n - 1:
            cv.setFillColor(LBL); cv.setFont(f_body, 6.5)
            cv.drawCentredString(bx + bw / 2, Y - 8, d["date"][5:])
    return nice


def _xml_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


@router.post("/export")
def export_growth(payload: dict):
    """성장 내보내기 PDF — 표지(요약) → 기간별 [그래프 + 그 기간의 매일 평가] (interleaved).
    album_exports에 저장(modules='progress')되어 앨범 탭 내보내기 목록에 노출된다.
    평가는 이미 생성된 것만 포함(새 평가 생성 안 함 — 비파괴)."""
    import io
    import json
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib.colors import HexColor
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Paragraph
    from reportlab.lib.styles import ParagraphStyle

    mode = (payload.get("mode") or "monthly").lower()
    if mode not in ("monthly", "weekly"):
        raise HTTPException(400, "mode는 monthly(월간) 또는 weekly(주간)")
    try:
        d_from = _dt.date.fromisoformat(str(payload.get("date_from") or ""))
        d_to = _dt.date.fromisoformat(str(payload.get("date_to") or ""))
    except ValueError:
        raise HTTPException(400, "날짜 형식이 잘못됐어요 (YYYY-MM-DD)")
    if d_to < d_from:
        raise HTTPException(400, "종료일이 시작일보다 빠를 수 없어요")
    if (d_to - d_from).days > 400:
        raise HTTPException(400, "기간이 너무 길어요 (최대 400일)")

    from .album import _register_fonts
    from .. import config
    f_body, f_med, f_bold = _register_fonts()
    mode_ko = "월간" if mode == "monthly" else "주간"
    chunks = _period_chunks(mode, d_from, d_to)
    dres = daily(from_=d_from.isoformat(), to=d_to.isoformat())
    all_days = dres["days"]
    ev_rows = db.query("SELECT log_date, text FROM progress_evaluations "
                       "WHERE log_date BETWEEN ? AND ? ORDER BY log_date",
                       (d_from.isoformat(), d_to.isoformat()))
    ev_by_date = {r["log_date"]: r["text"] for r in ev_rows}
    kid_row = db.query_one("SELECT value FROM settings WHERE key='kid_name'")
    kid = (kid_row["value"] if kid_row else "") or ""

    INK = HexColor("#3A3A3A"); GRAY = HexColor("#8A8A8A")
    w, h = A4
    M = 16 * mm
    PW = w - 2 * M
    BOTTOM = 20 * mm
    CH_H = 52 * mm

    # 페이지 번호 푸터 — album export와 동일 2-pass replay 패턴 (표지 제외, 본문 1부터)
    class NumberedCanvas(canvas.Canvas):
        _saved = []  # 생성 직후 인스턴스에서 []로 재할당 (album export와 동일 패턴)

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved)
            for state in self._saved:
                self.__dict__.update(state)
                if self._pageNumber > 1:
                    self.setFont(f_body, 8)
                    self.setFillColor(GRAY)
                    self.drawRightString(w - M, 10 * mm, f"{self._pageNumber - 1} / {total - 1}")
                canvas.Canvas.showPage(self)
            canvas.Canvas.save(self)

    def section_tag(tag: str):
        cv.setFillColor(GRAY); cv.setFont(f_body, 7.5)
        cv.drawRightString(w - M, h - 9 * mm, tag)

    buf = io.BytesIO()
    cv = NumberedCanvas(buf, pagesize=A4)
    cv._saved = []

    # ── 표지 ──
    cv.setFont(f_bold, 26); cv.setFillColor(INK)
    cv.drawCentredString(w / 2, h - 58 * mm, "성장 내보내기")
    cv.setFont(f_med, 13); cv.setFillColor(GRAY)
    cv.drawCentredString(w / 2, h - 68 * mm, f"{mode_ko} · {d_from.isoformat()} ~ {d_to.isoformat()}")
    if kid:
        cv.drawCentredString(w / 2, h - 78 * mm, kid)
    rec_days = [d for d in all_days if d["total"] > 0]
    avg = (sum(d["total"] for d in rec_days) / len(rec_days)) if rec_days else 0.0
    subj_totals = {}
    kind_by_name = {}
    for d in all_days:
        for it in d["items"]:
            subj_totals[it["name"]] = subj_totals.get(it["name"], 0.0) + it["value"]
            kind_by_name[it["name"]] = it["kind"]
    lines = [
        f"기간 {len(all_days)}일 · 기록일 {len(rec_days)}일 · 평가 포함 {len(ev_by_date)}일",
        f"기록일 평균 달성 {avg:.2f} (만근 1.0)",
    ]
    st_txt = " · ".join(f"{nm} {_f(subj_totals[nm])}{_KINDS.get(kind_by_name.get(nm, ''), '')}"
                        for nm in subj_totals)
    lines.append(f"과목 합계: {st_txt}" if st_txt else "과목 합계: 기록 없음")
    lines.append(f"생성 시각: {utils.now_iso()[:19].replace('T', ' ')}")
    y = h - 96 * mm
    cv.setFont(f_body, 10.5); cv.setFillColor(INK)
    for ln in lines:
        cv.drawCentredString(w / 2, y, ln)
        y -= 6.5 * mm
    # 과목 색 범례 (차트 스택 순서 = PALETTE 순서)
    lx = M
    ly = y - 6 * mm
    cv.setFont(f_body, 8.5)
    for idx, s in enumerate(dres["subjects"]):
        cv.setFillColor(HexColor(_PAL[idx % len(_PAL)]))
        cv.rect(lx, ly - 1.0, 3.0 * mm, 3.0 * mm, stroke=0, fill=1)
        cv.setFillColor(INK)
        cv.drawString(lx + 4.0 * mm, ly - 0.5, s["name"])
        lx += 4.0 * mm + cv.stringWidth(s["name"], f_body, 8.5) + 5.5 * mm

    # ── 본문: 그래프 + 평가 (기간별 쌍 — 차트 바로 아래 그 기간의 매일 평가) ──
    # (2차 개정: '그래프 모음' 별도 섹션 제거 — 기간별 차트가 이미 본문에 있으므로 완전 중복)
    st_ev = ParagraphStyle("ev", fontName=f_body, fontSize=9.5, leading=14.5, textColor=INK)
    for cs, ce in chunks:
        cv.showPage()
        section_tag("그래프 + 평가")
        cv.setFont(f_bold, 15); cv.setFillColor(INK)
        cv.drawString(M, h - 22 * mm, _chunk_label(mode, cs, ce))
        days_c = daily(from_=cs.isoformat(), to=ce.isoformat())["days"]
        _draw_growth_chart(cv, f_body, days_c, M + 9 * mm, h - 38 * mm - CH_H, PW - 18 * mm, CH_H)
        yb = h - 38 * mm - CH_H - 12 * mm
        had = False
        for d in days_c:
            txt = (ev_by_date.get(d["date"]) or "").strip()
            if not txt:
                continue
            had = True
            dt = _dt.date.fromisoformat(d["date"])
            head = f"{d['date'][5:]} ({_KO_DAY[dt.weekday()]})"
            p = Paragraph(f"<b>{head}</b>&nbsp;&nbsp;{_xml_escape(txt)}", st_ev)
            pw_, ph_ = p.wrapOn(cv, PW - 6 * mm, 600)
            if yb - ph_ < BOTTOM:
                cv.showPage()
                section_tag("그래프 + 평가")
                yb = h - 18 * mm
            p.drawOn(cv, M + 3 * mm, yb - ph_)
            yb -= ph_ + 3.5 * mm
        if not had:
            cv.setFillColor(GRAY); cv.setFont(f_body, 9.5)
            cv.drawString(M + 3 * mm, yb - 4, "이 기간에는 생성된 평가가 없어요 — 성장 탭에서 '평가 생성'으로 채울 수 있어요.")

    cv.showPage()  # 마지막 페이지 커밋 (NumberedCanvas 2-pass — album export와 동일)
    cv.save()
    pdf = buf.getvalue()

    ts = utils.now_iso()[:19].replace("-", "").replace(":", "").replace("T", "-")
    rel = f"exports/성장 내보내기 {ts}-{d_from.isoformat()}-{d_to.isoformat()}_{mode_ko}.pdf"
    fp = config.FILES_DIR / rel
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_bytes(pdf)
    with db.tx() as c:
        cur = c.execute("INSERT INTO album_exports(date_from, date_to, modules, options_json, rel_path, bytes, status, created_at) "
                        "VALUES (?,?,?,?,?,?,?,?)",
                        (d_from.isoformat(), d_to.isoformat(), "progress",
                         json.dumps({"mode": mode}), rel, len(pdf), "done", utils.now_iso()))
        eid = cur.lastrowid
    return {"id": eid, "mode": mode, "date_from": d_from.isoformat(), "date_to": d_to.isoformat(),
            "bytes": len(pdf), "rel_path": rel, "chunks": len(chunks), "evals_included": len(ev_by_date)}