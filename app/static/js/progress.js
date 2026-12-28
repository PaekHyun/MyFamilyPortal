// ── 모듈 5: 성장 — 매일의 공부 누적 (할당량 없음, 쌓이기만 한다) ─────────────────
import { api, post, $, esc, today, view } from "./core.js";

// 파스텔 팔레트 — 과목 sort 순서대로 스택 색
const PALETTE = ["#a8d8ea", "#c3e8bd", "#f7c5a8", "#d5c6f0", "#f4b8c1",
  "#f0e2a8", "#bcd5f7", "#e6b8a2", "#b5eadd", "#f2b5d4"];
const KIND_LABEL = { minutes: "분", books: "권", count: "개" };
// 평가 있는 날짜는 채도를 높여 선명한 색으로(평가 없을 때 연한 파스텔 그대로)
const vivid = (hex) => {
  const r = parseInt(hex.slice(1, 3), 16) / 255, g = parseInt(hex.slice(3, 5), 16) / 255, b = parseInt(hex.slice(5, 7), 16) / 255;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2;
  let h = 0, s = 0;
  if (mx !== mn) {
    const d = mx - mn;
    s = l > 0.5 ? d / (2 - mx - mn) : d / (mx + mn);
    h = mx === r ? (g - b) / d + (g < b ? 6 : 0) : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
    h *= 60;
  }
  const f = (p, q, t) => { t = ((t % 360) + 360) % 360; if (t < 60) return p + (q - p) * t / 60; if (t < 180) return q; if (t < 210) return p + (q - p) * (240 - t) / 60; return p; };
  const s2 = Math.max(s, 0.85), l2 = Math.min(Math.max(l, 0.48), 0.58);
  const q = l2 < 0.5 ? l2 * (1 + s2) : l2 + s2 - l2 * s2, p = 2 * l2 - q;
  const to = (v) => Math.round(Math.max(0, Math.min(1, v)) * 255).toString(16).padStart(2, "0");
  return `#${to(f(p, q, h + 120))}${to(f(p, q, h))}${to(f(p, q, h - 120))}`;
};

let _range = 30;        // 그래프 기간(일) — 7/30/90 선택
let _offset = 0;        // 기간 단위 이동 — 0=최근(오늘 포함), 1=그 전 기간, 2=그 전 그 전…
let _date = today();    // 입력 카드 날짜(과거 날짜도 수정 가능)
let _flash = "";        // 저장 후 메시지 — 리렌더 후에도 유지되도록 렌더에 실려 나감

const shiftDate = (ds, n) => {
  const [y, m, d] = ds.split("-").map(Number);
  const dt = new Date(y, m - 1, d + n);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
};
const fmt = (u) => String(parseFloat(Number(u).toFixed(2)));

// ── SVG 스택 막대 그래프 — 일별 '기준 대비 비율' 합, 오른쪽으로 늘어감 ──
function chartSvg(days) {
  const W = 880, H = 250, PL = 36, PR = 10, PT = 16, PB = 32;
  const plotW = W - PL - PR, plotH = H - PT - PB;
  const maxT = Math.max(1, ...days.map((d) => d.total));
  const niceMax = Math.ceil(maxT * 2) / 2;             // 0.5 단위 올림
  const n = days.length;
  const slot = plotW / Math.max(n, 1);
  const bw = Math.max(3, Math.min(26, slot - 4));
  const tdy = today();
  let out = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto" role="img" aria-label="매일 성장 그래프">`;
  // y 그리드 + 라벨 (0 · 절반 · max)
  for (const frac of [0, 0.5, 1]) {
    const y = PT + plotH * (1 - frac);
    out += `<line x1="${PL}" y1="${y.toFixed(1)}" x2="${W - PR}" y2="${y.toFixed(1)}" stroke="#f0ede6" stroke-width="1"/>`;
    out += `<text x="${PL - 5}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-size="11" fill="#b0a898">${(niceMax * frac).toFixed(niceMax < 2 ? 1 : 0)}</text>`;
  }
  // 기준선 1.0 = 모든 과목이 하루 기준을 채운 만근
  if (niceMax >= 1) {
    const y = PT + plotH * (1 - 1 / niceMax);
    out += `<line x1="${PL}" y1="${y.toFixed(1)}" x2="${W - PR}" y2="${y.toFixed(1)}" stroke="#e8b4b8" stroke-width="1" stroke-dasharray="5 4"/>`;
    out += `<text x="${W - PR}" y="${(y - 5).toFixed(1)}" text-anchor="end" font-size="11" fill="#d98d94">기준 1.0</text>`;
  }
  const step = Math.max(1, Math.ceil(n / 9));
  days.forEach((d, i) => {
    const x = PL + slot * i + (slot - bw) / 2;
    let yCur = PT + plotH;
    d.items.forEach((it, j) => {
      if (it.units <= 0) return;
      const h = Math.max(plotH * it.units / niceMax, 0.6);
      yCur -= h;
      const color = d.has_eval ? vivid(PALETTE[j % PALETTE.length]) : PALETTE[j % PALETTE.length];
      const tip = `${d.date} · ${it.name} ${fmt(it.value)}${KIND_LABEL[it.kind] || ""} (기준의 ${fmt((it.ratio || 0) * 100)}%)${d.has_eval ? " · 📝 평가 있음" : ""}`;
      out += `<rect x="${x.toFixed(1)}" y="${yCur.toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" fill="${color}" rx="1.5"><title>${esc(tip)}</title></rect>`;
    });
    if (i % step === 0 || i === n - 1) {
      const isT = d.date === tdy;
      out += `<text x="${(x + bw / 2).toFixed(1)}" y="${H - 10}" text-anchor="middle" font-size="12" fill="${isT ? "var(--accent)" : "#b0a898"}"${isT ? ` font-weight="700"` : ""}>${d.date.slice(5)}</text>`;
    }
  });
  out += `</svg>`;
  return out;
}

export async function viewProgress() {
  const v = view();
  v.innerHTML = `<div class="card muted">불러오는 중…</div>`;
  // 그래프 윈도우: _offset만큼 이전 기간으로 이동(0=오늘 포함 최근 기간)
  const winEnd = shiftDate(today(), -(_offset * _range));
  const winFrom = shiftDate(winEnd, -(_range - 1));
  let subJ, dayJ, evalJ, chartJ;
  try {
    [subJ, dayJ, evalJ, chartJ] = await Promise.all([
      api("/progress/subjects"),
      api(`/progress/daily?from=${_date}&to=${_date}`),
      api(`/progress/evaluation?date=${_date}`),
      api(`/progress/daily?from=${winFrom}&to=${winEnd}`),
    ]);
  } catch (e) {
    v.innerHTML = `<div class="card"><div class="muted">불러오기 실패: ${esc(e.message || String(e))}</div></div>`;
    return;
  }
  const subjects = subJ.subjects || [];
  const manual = subjects.filter((s) => !s.auto);
  const autos = subjects.filter((s) => s.auto);
  const day = (dayJ.days || [])[0];

  // ── 입력 카드: 날짜 + 수동 과목 입력 + 자동 과목 표시 + 저장 ──
  const itemOf = (d, sid) => ((d || {}).items || []).find((x) => x.subject_id === sid);
  const inputs = manual.map((s) => {
    const it = itemOf(day, s.id);
    return `<label style="display:inline-flex;align-items:center;gap:5px;background:#fffdf7;border:1px solid var(--line);border-radius:10px;padding:6px 10px">
      <span>${esc(s.name)}</span>
      <input type="number" min="0" step="any" data-pg-in="${s.id}" value="${it && it.value ? it.value : ""}"
        placeholder="기준 ${fmt(s.baseline)}" style="width:95px" aria-label="${esc(s.name)}" />
      <span class="muted">${KIND_LABEL[s.kind] || s.kind}</span></label>`;
  }).join("");
  const autoRows = autos.map((s) => {
    const it = itemOf(day, s.id);
    return `<div class="muted" style="margin-top:6px;font-size:13px">🎙 ${esc(s.name)}: <b>${it ? fmt(it.value) : 0}분</b> <span style="font-size:12px">(포털 녹음 시간 자동 합산 — 기준 ${fmt(s.baseline)}분)</span></div>`;
  }).join("");

  // ── 그래프 카드 부연: 기간 합계·일평균 ──
  const cdays = chartJ.days || [];
  const sumT = cdays.reduce((a, d) => a + d.total, 0);
  const avgT = cdays.length ? sumT / cdays.length : 0;
  const anyData = cdays.some((d) => d.total > 0);

  // ── 평가(LLM 분석) — 차트 바로 위에 표시 ──
  const ev = evalJ.evaluation;
  let evalHtml;
  if (ev && ev.text) {
    evalHtml = `<div style="font-weight:700;margin-bottom:3px">📝 성장 평가 <span class="muted" style="font-weight:400;font-size:13px">(${esc((ev.created_at || "").slice(5, 16).replace("T", " "))} 생성)</span></div>
      <div>${esc(ev.text)}</div>
      <div style="margin-top:6px"><button class="ghost" id="pgEvalGen" data-regen="1" style="font-size:13px;padding:2px 10px">🔄 다시 생성</button></div>`;
  } else if (evalJ.llm_ready) {
    evalHtml = `<div class="muted" style="margin-bottom:6px">아직 평가가 없어요 — LLM이 하루 기록을 분석해서 코멘트를 만들어 드려요.</div>
      <button class="primary" id="pgEvalGen" style="font-size:13px">✨ 평가 생성</button>`;
  } else {
    evalHtml = `<div class="muted">평가 LLM이 연결되지 않았어요 — <b>설정 → 성장</b>에서 평가 LLM을 연결하면 코멘트를 만들어 드려요 (공통 LLM이 설정돼 있으면 자동 사용).</div>`;
  }

  v.innerHTML = `
    <div class="card" style="margin-bottom:14px">
      <h3 style="margin:0 0 6px">🌱 ${_date === today() ? "오늘의" : esc(_date) + "의"} 성장</h3>
      <div class="row" style="align-items:center;gap:8px">
        <input type="date" id="pgDate" value="${_date}" max="${today()}" style="width:150px" />
        <b style="font-size:17px">${day ? fmt(day.total) : 0}</b><span class="muted">기준 단위 (1.0 = 모든 과목 만근)</span>
      </div>
      <div class="row" style="flex-wrap:wrap;gap:8px;margin-top:10px">${inputs || `<span class="muted">수동 과목이 없어요 — 설정 → 성장에서 추가하세요.</span>`}</div>
      ${autoRows}
      <div class="row" style="margin-top:12px">
        <button class="primary" id="pgSave">💾 저장</button>
        <span class="muted" id="pgMsg">${esc(_flash)}</span>
      </div>
      <div class="muted" style="margin-top:8px;font-size:13px">값을 비우면 저장하지 않아요(기존 기록 유지). <b>1.0 = 모든 과목이 하루 기준을 채운 만근</b>이에요.</div>
    </div>
    <div class="card">
      <div class="row" style="align-items:center">
        <h3 style="margin:0">📈 매일 성장</h3>
        <span style="margin-left:auto" class="row">
          <button class="ghost pg-nav" id="pgPrev" style="padding:3px 10px" title="이전 기간">◀ 이전</button>
          ${[7, 30, 90].map((r) => `<button class="ghost pg-range ${r === _range ? "active" : ""}" data-range="${r}" style="padding:3px 10px">${r}일</button>`).join("")}
          <button class="ghost pg-nav" id="pgNext" style="padding:3px 10px" title="다음 기간" ${_offset === 0 ? "disabled" : ""}>다음 ▶</button>
        </span>
      </div>
      <div class="muted" style="margin:6px 0 8px;font-size:13px">${_offset === 0 ? "최근 " : `이전 ${_offset}기간 · `}${_range}일 (${winFrom} ~ ${winEnd}) · 기간 합계 <b>${fmt(sumT)}</b> · 일평균 <b>${fmt(avgT)}</b> (1.0 = 모든 과목 만근) — <b>선명한 막대 = 📝 평가 있음</b>, 막대에 마우스를 올리면 과목별 상세</div>
      <div id="pgEval" style="margin:0 0 10px;padding:10px 13px;background:#f2f7f1;border:1px solid #d9e6d5;border-radius:12px;font-size:16px;line-height:1.6">${evalHtml}</div>
      ${anyData ? chartSvg(cdays) : `<div class="muted" style="padding:30px 0;text-align:center">아직 기록이 없어요 — 위에서 오늘 공부를 입력해 보세요! 🌱</div>`}
      <div class="row" style="flex-wrap:wrap;gap:10px;margin-top:8px">
        ${subjects.map((s, j) => `<span class="muted" style="display:inline-flex;align-items:center;gap:4px;font-size:13px">
          <i style="width:10px;height:10px;border-radius:3px;background:${PALETTE[j % PALETTE.length]};display:inline-block"></i>
          ${esc(s.name)}${s.auto ? " 🎙" : ""} (기준 ${fmt(s.baseline)}${KIND_LABEL[s.kind] || ""})</span>`).join("")}
      </div>
    </div>`;
  _flash = "";

  // ── 바인딩 ──
  $("#pgDate").onchange = () => { _date = $("#pgDate").value || today(); viewProgress(); };
  document.querySelectorAll(".pg-range").forEach((b) => {
    b.onclick = () => { _range = Number(b.dataset.range); _offset = 0; viewProgress(); };
  });
  $("#pgPrev").onclick = () => { _offset++; viewProgress(); };
  $("#pgNext").onclick = () => { if (_offset > 0) { _offset--; viewProgress(); } };
  $("#pgSave").onclick = async () => {
    const msg = $("#pgMsg");
    msg.textContent = "저장 중…";
    try {
      let n = 0;
      for (const inp of document.querySelectorAll("[data-pg-in]")) {
        const raw = inp.value.trim();
        if (raw === "") continue;                       // 빈칸 = 기존 기록 유지
        await post("/progress/logs", { subject_id: Number(inp.dataset.pgIn), log_date: _date, value: Number(raw) });
        n++;
      }
      _flash = n ? `${n}건 저장했어요 ✓` : "변경된 값이 없어요.";
      setTimeout(() => viewProgress(), 400);            // 카드·그래프·평가 갱신 — 메시지는 _flash로 유지
    } catch (e) {
      msg.textContent = "저장 실패: " + (e.message || e);
    }
  };
  const evBtn = $("#pgEvalGen");
  if (evBtn) {
    evBtn.onclick = async () => {
      const regen = evBtn.dataset.regen === "1";
      evBtn.disabled = true;
      evBtn.textContent = "⏳ 분석 중… (최대 60초)";
      try {
        await post("/progress/evaluate", { date: _date, refresh: regen });
        await viewProgress();                       // 다시 불러오면 캐시된 평가가 표시됨
      } catch (e) {
        evBtn.disabled = false;
        evBtn.textContent = regen ? "🔄 다시 생성" : "✨ 평가 생성";
        const box = $("#pgEval");
        if (box) box.insertAdjacentHTML("beforeend", `<div style="color:var(--warn);margin-top:6px">생성 실패: ${esc(e.message || String(e))}</div>`);
      }
    };
  }
}