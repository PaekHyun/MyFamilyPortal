// ── 모듈 12: 여행 (국내/해외 여행 기록 + 날짜별 일정 + 사진 + 방문도시 지도) ─────────────────
// 설계: docs/Module12-여행.md §6. 백엔드: app/modules/trips.py (API /api/v1/trips/...)
import { API, $, api, del, el, esc, lightbox, nl2br, patch, post, upload, view } from "./core.js";

// 일정 카테고리 — 아이콘/라벨 (docs §6.2: 🍽식사 / 🏨숙소 / 🚗이동 / 🎡관람)
const CATS = { sight: ["🎡", "관람"], food: ["🍽", "식사"], stay: ["🏨", "숙소"], transit: ["🚗", "이동"], etc: ["📌", "기타"], manual: ["✏️", "직접 입력"] };
const catOf = (c) => CATS[c] || CATS.etc;

// 화면 상태 — 필터(전체/국내/해외)·검색어·열린 여행(상세). 모듈 재진입 시 유지된다.
const _st = { filter: "all", q: "", detail: null, view: "timeline" };

// 지도 색상 — 방문 횟수별 파스텔 (참고 인포그래픽: 3회 분홍 / 2회 주황 / 1회 노랑 / 미방문 회색)
const MAP_COLORS = { 3: "#f4a7b9", 2: "#f7b267", 1: "#f2d98c" };
const mapColor = (n) => (n >= 3 ? MAP_COLORS[3] : MAP_COLORS[n] || "#eae6de");

const koDate = (s) => {
  if (!s) return "";
  const [y, m, d] = String(s).split("-");
  const wd = "일월화수목금토"[new Date(+y, +m - 1, +d).getDay()];
  return `${y}.${Number(m)}.${Number(d)} (${wd})`;
};
const fmtRange = (t) => (!t.start_date ? "" : t.start_date === t.end_date ? koDate(t.start_date) : `${koDate(t.start_date)} ~ ${koDate(t.end_date)}`);
const won = (n) => (n ? `${Number(n).toLocaleString("ko-KR")}원` : "");
const placeRow = (a) => `<div class="tp-act" data-place='${esc(JSON.stringify(a))}'>
  <div style="display:grid;grid-template-columns:88px minmax(0,1fr) auto;gap:8px;align-items:start">
    <span class="muted" style="padding-top:1px">${a.date ? esc(a.date) : "—"}</span>
    <div style="min-width:0">
      <div class="row" style="gap:8px"><b>${esc(a.title)}</b>${a.price ? `<span class="tag">${won(a.price)}</span>` : ""}</div>
      ${(a.place_link || a.detail) ? `<div style="margin-top:2px;font-size:13px">${a.place_link ? `<a href="${esc(a.place_link)}" target="_blank" rel="noopener">🗺 지도 링크</a>` : ""}${a.detail ? `<div class="muted" style="margin-top:2px;white-space:pre-wrap">${nl2br(a.detail)}</div>` : ""}</div>` : ""}
    </div>
    <div class="row" style="gap:4px"><button class="ghost" data-place-edit="${a.id}" title="수정" style="padding:1px 7px">✎</button><button class="ghost" data-place-del="${a.id}" style="padding:1px 7px;color:var(--warn)">✕</button></div>
  </div></div>`;

const costRow = (c) => `<div class="tp-act" data-cost='${esc(JSON.stringify(c))}'>
  <div style="display:grid;grid-template-columns:88px minmax(0,1fr) auto;gap:8px;align-items:start">
    <span class="muted" style="padding-top:1px">${c.date ? esc(c.date) : "—"}</span>
    <div class="row" style="gap:8px"><b>${esc(c.title)}</b><span class="tag">${won(c.amount)}</span></div>
    <div class="row" style="gap:4px"><button class="ghost" data-cost-edit="${c.id}" title="수정" style="padding:1px 7px">✎</button><button class="ghost" data-cost-del="${c.id}" style="padding:1px 7px;color:var(--warn)">✕</button></div>
  </div></div>`;

const costBars = (byCat) => {
  const rows = Object.entries(byCat || {}).sort((a, b) => b[1] - a[1]);
  if (!rows.length) return `<div class="muted">아직 직접 입력한 경비가 없어요 — 여행 상세의 경비에서 직접 입력하면 여기에 집계돼요.</div>`;
  const max = rows[0][1];
  return rows.map(([k, v]) => `<div style="display:flex;align-items:center;gap:8px;margin-top:5px"><span style="width:64px;flex:none">${catOf(k)[0]} ${esc(catOf(k)[1])}</span><span style="flex:1;min-width:0;background:var(--accent-soft,#fde8ee);border-radius:8px;height:16px;display:block"><span style="display:block;height:16px;border-radius:8px;background:var(--accent,#e8a2b4);width:${Math.max(3, Math.round(v / max * 100))}%"></span></span><span style="width:90px;flex:none;text-align:right">${won(v)}</span></div>`).join("");
};

// 도시명 → 지도 단위 이름 정규화: 행정구역 접미사 제거 후 일치 (제주도↔제주시, 세종특별자치시↔세종시)
const _SUF = ["특별자치시", "특별자치도", "광역시", "특별시"];
const baseName = (s) => {
  let x = String(s || "").trim();
  for (const suf of _SUF) { if (x.endsWith(suf)) { x = x.slice(0, -suf.length); break; } }
  return x.replace(/[시군도]$/, "");
};

// ── 메인 뷰: 상세(_st.detail)가 있으면 상세, 없으면 목록 ──────────────────────
export async function viewTrips() {
  if (_st.detail) { try { return await viewTripDetail(_st.detail); } catch (e) { if (String(e.message).includes("404") || String(e.message).includes("찾을 수 없습니다")) { _st.detail = null; history.replaceState({}, "", "#trips"); return viewTrips(); } throw e; } }
  return viewTripList();
}

// 목록 → 상세: 히스토리에 항목을 밀어 브라우저 뒤로가기가 목록으로 오게 한다.
export function openTrip(tid) {
  _st.detail = tid;
  history.pushState({ trip: tid }, "", "#trips");
  viewTrips();
}

// 상세 → 목록: 히스토리로 돌아가면 popstate가 목록을 복원한다(직접 진입 시 폴백).
export function backToList() {
  if (history.state && history.state.trip) history.back();
  else { _st.detail = null; history.replaceState({}, "", "#trips"); viewTrips(); }
}

// 뒤로가기/앞으로가기: 해시가 #trips인 채로 상태만 바뀌면 hashchange가 안 오므로 여기서 처리.
window.addEventListener("popstate", () => {
  if ((location.hash.slice(1) || "home") !== "trips") return;
  _st.detail = (history.state && history.state.trip) || null;
  viewTrips();
});

// 홈(모듈 1) 위젯에서 여행 상세로 이동 — 해시 전환 전 상세 상태를 심는다.
export function gotoTrip(tid) {
  if ((location.hash.slice(1) || "home") === "trips") openTrip(tid);
  else { _st.detail = tid; location.hash = "trips"; }
}

// ── 여행 목록 ──────────────────────────────
async function viewTripList() {
  const v = view();
  v.innerHTML = `<div class="card muted">불러오는 중…</div>`;
  let d, st;
  try {
    const qs = [];
    if (_st.filter !== "all") qs.push(`trip_type=${_st.filter}`);
    if (_st.q) qs.push(`q=${encodeURIComponent(_st.q)}`);
    [d, st] = await Promise.all([api(`/trips${qs.length ? "?" + qs.join("&") : ""}`), api("/trips/stats")]);
  } catch (e) {
    v.innerHTML = `<div class="card"><div style="color:var(--warn)">여행 목록을 불러오지 못했어요: ${esc(e.message || String(e))}</div>
      <div style="margin-top:10px"><button class="ghost" id="tpRetry">다시 시도</button></div></div>`;
    $("#tpRetry").onclick = () => viewTrips();
    return;
  }
  const trips = d.trips || [];
  const tabBtn = (key, label) => `<button class="ghost tp-filter ${_st.filter === key ? "tp-on" : ""}" data-filter="${key}">${label}</button>`;
  v.innerHTML = `
    <div class="card" style="margin-bottom:14px">
      <div class="row" style="justify-content:space-between">
        <h3 style="margin:0">✈️ 여행</h3>
        <button class="primary" id="tpNew">+ 새 여행</button>
      </div>
      <div class="muted" style="margin-top:6px">총 <b>${st.total_trips}</b>회 · 국내 ${st.domestic} · 해외 ${st.overseas} · 방문 도시 <b>${st.distinct_cities}</b>개${st.total_cost ? ` · 총 경비 ${won(st.total_cost)}` : ""}</div>
      <div class="row" style="margin-top:10px">
        ${tabBtn("all", "전체")}${tabBtn("domestic", "국내")}${tabBtn("overseas", "해외")}
        <button class="ghost ${_st.view === "grid" ? "tp-on" : ""}" data-tview="grid" style="margin:0">🗂 카드</button>
        <button class="ghost ${_st.view === "timeline" ? "tp-on" : ""}" data-tview="timeline" style="margin:0">📜 타임라인</button>
        <input class="grow" id="tpQ" placeholder="제목·지역·도시 검색" value="${esc(_st.q)}" style="max-width:280px" />
        <button class="ghost" id="tpTpl" style="margin:0">📥 엑셀 템플릿</button>
        <select id="tpImportType" title="업로드 유형 — 자동은 파일 내용으로 판별">
          <option value="auto">자동 판별</option>
          <option value="domestic">국내</option>
          <option value="overseas">해외</option>
        </select>
        <button class="ghost" id="tpImportBtn" style="margin:0">📤 엑셀 업로드</button>
        <input type="file" id="tpImportFile" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" style="display:none" />
      </div>
      <div class="muted" id="tpTplMsg" style="margin-top:6px"></div>
    </div>
    <div class="card" style="margin-bottom:14px">
      <h3>🗺 방문 도시 지도 <span class="muted" style="font-weight:400">— 색은 방문 횟수 (3회↑ 분홍 · 2회 주황 · 1회 노랑)</span></h3>
      <div id="tpMap" class="muted">지도 불러오는 중…</div>
    </div>
    <div class="card" style="margin-bottom:14px">
      <h3 style="margin:0">💰 지출 요약 <span class="muted" style="font-weight:400">— 직접 입력한 경비 기준</span></h3>
      <div style="margin-top:8px">${costBars(st.by_category)}</div>
    </div>
    <div id="tpList" class="${_st.view === "timeline" ? "tp-timeline" : "grid"}"></div>`;
  v.querySelectorAll("[data-tview]").forEach((b) => b.onclick = () => { _st.view = b.dataset.tview; viewTrips(); });
  $("#tpNew").onclick = () => openTripDialog(null);
  v.querySelectorAll(".tp-filter").forEach((b) => b.onclick = () => { _st.filter = b.dataset.filter; viewTrips(); });
  const qEl = $("#tpQ");
  qEl.oninput = () => { clearTimeout(window._tpq); window._tpq = setTimeout(() => { _st.q = qEl.value.trim(); viewTrips(); }, 300); };
  // 엑셀 템플릿 다운로드 — fetch→blob(2026-12-22): <a download>는 서버 오류(422/500/503)를
  // 조용히 실패시켜 원인 파악이 불가했음. 이제 오류 문구를 화면(#tpTplMsg)에 그대로 표시.
  $("#tpTpl").onclick = async () => {
    const msg = $("#tpTplMsg");
    msg.style.color = "";
    msg.textContent = "⏳ 템플릿 내려받는 중…";
    try {
      const res = await fetch(`${API}/trips/template.xlsx`);
      if (!res.ok) {
        let d = "";
        try {
          const j = await res.json();
          d = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
        } catch { d = ""; }
        throw new Error(`${res.status}${d ? ` — ${d}` : ""}`);
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "travel-template.xlsx";
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
      msg.style.color = "var(--ok)";
      msg.textContent = "✅ 다운로드 완료 — 브라우저 다운로드 폴더를 확인하세요 (travel-template.xlsx)";
    } catch (e) {
      msg.style.color = "var(--warn)";
      msg.textContent = `⚠ 템플릿 다운로드 실패 — ${e && e.message ? e.message : e}`;
    }
  };
  // 엑셀 업로드 임포트 — 기존 CLI(python -m app.trip_xlsx_import)와 동일 파서(POST /trips/import)
  $("#tpImportBtn").onclick = () => $("#tpImportFile").click();
  $("#tpImportFile").onchange = async (ev) => {
    const f = ev.target.files[0]; ev.target.value = "";
    if (!f) return;
    const msg = $("#tpTplMsg"); msg.style.color = "";
    msg.textContent = "⏳ 엑셀 읽는 중…";
    try {
      const fd = new FormData(); fd.append("file", f);
      const r = await api(`/trips/import?trip_type=${encodeURIComponent($("#tpImportType").value)}`, { method: "POST", body: fd });
      msg.style.color = "var(--ok)";
      msg.textContent = `✅ 임포트 완료 — 신규 ${r.created}건 · 중복 건너뜀 ${r.skipped}건 · 일정 ${r.total_activities}개`;
      viewTrips();
    } catch (e) {
      msg.style.color = "var(--warn)";
      msg.textContent = `⚠ 엑셀 업로드 실패 — ${e && e.message ? e.message : e}`;
    }
  };
  const list = $("#tpList");
  if (!trips.length) list.innerHTML = `<div class="card muted">${_st.q || _st.filter !== "all" ? "조건에 맞는 여행이 없어요." : "아직 여행 기록이 없어요 — 오른쪽 위 '+ 새 여행'으로 추가해 보세요."}</div>`;
  if (_st.view === "timeline" && trips.length) {
    // 타임라인: 연도별 그룹 + 수직 축. 다가올 여행(dday D-)은 맨 위 '예정' 섹션.
    const go = (tid) => openTrip(tid);
    const item = (t) => `<div class="tp-tl-item" data-tid="${t.id}" style="cursor:pointer">
      ${t.cover_photo_id ? `<img class="tp-tl-img" src="${API}/trips/photos/${t.cover_photo_id}?thumb=1" loading="lazy" alt="" />` : `<div class="tp-tl-img" style="display:flex;align-items:center;justify-content:center;font-size:26px">${t.trip_type === "overseas" ? "✈️" : "🏝️"}</div>`}
      <div style="min-width:0">
        <div class="row" style="gap:6px"><b>${esc(t.title)}</b>${t.dday ? `<span class="pill">${esc(t.dday)}</span>` : `<span class="tag">${t.trip_type === "overseas" ? "해외" : "국내"}</span>`}</div>
        <div class="muted" style="margin-top:2px">${esc(fmtRange(t))}</div>
        <div class="row" style="gap:4px;margin-top:4px">${(t.cities || []).map((c) => `<span class="tag">${esc(c)}</span>`).join("")}${t.photo_count ? `<span class="muted">📷 ${t.photo_count}</span>` : ""}${won(t.total_cost) ? `<span class="muted">${won(t.total_cost)}</span>` : ""}</div>
      </div></div>`;
    const upcoming = trips.filter((t) => t.dday && t.dday.startsWith("D-"));
    const past = trips.filter((t) => !(t.dday && t.dday.startsWith("D-")));
    let html = "";
    if (upcoming.length) html += `<h4 style="margin:4px 0 10px">🔜 예정</h4>` + upcoming.map(item).join("");
    const years = {};
    for (const t of past) { const y = (t.start_date || "").slice(0, 4) || "기타"; (years[y] = years[y] || []).push(t); }
    for (const y of Object.keys(years).sort().reverse()) html += `<h4 style="margin:16px 0 10px">${esc(y)}년</h4>` + years[y].map(item).join("");
    list.innerHTML = html;
    list.querySelectorAll("[data-tid]").forEach((n) => n.onclick = () => go(Number(n.dataset.tid)));
  } else {
  for (const t of trips) {
    const card = el(`<div class="card tp-card" data-tid="${t.id}">
      <div class="row" style="justify-content:space-between">
        <b style="font-size:15px">${esc(t.title)}</b>
        ${t.dday ? `<span class="pill">${esc(t.dday)}</span>` : `<span class="tag">${t.trip_type === "overseas" ? "해외" : "국내"}</span>`}
      </div>
      <div class="muted" style="margin-top:4px">${esc(fmtRange(t))}</div>
      <div class="row" style="margin-top:6px;gap:4px">
        ${(t.cities || []).map((c) => `<span class="tag">${esc(c)}</span>`).join("")}
        ${t.regions ? `<span class="pill">${esc(t.regions)}</span>` : ""}
      </div>
      <div class="muted" style="margin-top:6px">
        ${[t.transport, t.lodging, won(t.total_cost), t.photo_count ? `📷 ${t.photo_count}` : ""].filter(Boolean).join(" · ") || "기록 없음"}
      </div></div>`);
    card.onclick = () => openTrip(t.id);
    list.appendChild(card);
  }
  }
  renderTripMap($("#tpMap"), undefined, (name) => { _st.q = name; _st.filter = "all"; viewTrips(); }, _st.filter);
}

// ── 방문 도시 지도: /map.svg를 가져와 방문 횟수별로 색칠 + 핀(map-units.json 앵커) ─────────────────
// preloaded.mapData: /trips/widget이 이미 담은 {cities, regions} — 있으면 재요청 생략(홈 위젯용).
export async function renderTripMap(box, preloaded, onPick, scope) {
  if (!box) return;
  scope = scope || (onPick ? _st.filter : "domestic");
  const NS = "http://www.w3.org/2000/svg";
  let mapData;
  try {
    mapData = preloaded?.mapData ? preloaded.mapData : await api("/trips/map");
  } catch (e) {
    box.innerHTML = `<span style="color:var(--warn)">지도 데이터를 불러오지 못했어요: ${esc(e.message || String(e))}</span>`;
    return;
  }
  const fetchSvg = async (url) => {
    const r = await fetch(API + url);
    if (!r.ok) throw new Error(`${url} HTTP ${r.status}`);
    return r.text();
  };
  const visited = (type) => (mapData.cities || []).filter((c) => c.count > 0 && c.trip_type === type);

  // 한국 지도: /map.svg 색칠 + /map-units.json 핀
  const koreaHolder = async () => {
    const [svgText, units] = await Promise.all([fetchSvg("/trips/map.svg"), api("/trips/map-units.json")]);
    const byExact = {}, byBase = {};
    for (const c of visited("domestic")) {
      byExact[c.name] = (byExact[c.name] || 0) + c.count;
      const b = baseName(c.name); byBase[b] = (byBase[b] || 0) + c.count;
    }
    // 제주: 제주시·서귀포시를 구분하지 않고 제주도 전체를 방문으로 표시
    const jejuCount = Math.max(byBase["제주"] || 0, byExact["제주시"] || 0, byExact["서귀포시"] || 0);
    if (jejuCount > 0) { byExact["제주시"] = jejuCount; byExact["서귀포시"] = jejuCount; byBase["제주"] = jejuCount; }
    const holder = el(`<div class="tp-map-holder"></div>`);
    holder.innerHTML = svgText;
    const svg = holder.querySelector("svg");
    if (!svg) throw new Error("지도 SVG 형식이 이상해요.");
    svg.setAttribute("style", "width:100%;height:auto;display:block;margin:0 auto");
    svg.querySelectorAll("path[data-unit]").forEach((pp) => {
      const n = byExact[pp.dataset.unit] ?? byBase[baseName(pp.dataset.unit)] ?? 0;
      if (n > 0) { pp.style.fill = mapColor(n); if (onPick) { pp.style.cursor = "pointer"; pp.onclick = () => onPick(pp.dataset.unit); } }
    });
    const findAnchor = (name) => units[name] || Object.entries(units).find(([u]) => baseName(u) === baseName(name))?.[1];
    const pinnedJeju = { done: false };
    for (const c of visited("domestic")) {
      if (baseName(c.name) === "제주") {
        if (pinnedJeju.done) continue;
        pinnedJeju.done = true;
        const a = findAnchor("제주시"); if (!a) continue;
        const g = document.createElementNS(NS, "g");
        const dot = document.createElementNS(NS, "circle");
        dot.setAttribute("cx", a.cx); dot.setAttribute("cy", a.cy); dot.setAttribute("r", 5);
        dot.setAttribute("fill", "#d9534f"); dot.setAttribute("stroke", "#fff"); dot.setAttribute("stroke-width", "1.5");
        const tx = document.createElementNS(NS, "text");
        tx.setAttribute("x", a.cx + 8); tx.setAttribute("y", a.cy + 4);
        tx.setAttribute("font-size", "11"); tx.setAttribute("font-weight", "700"); tx.setAttribute("fill", "#5d4037");
        tx.setAttribute("style", "paint-order:stroke;stroke:#fffdf9;stroke-width:3px");
        tx.textContent = "제주 " + c.count;
        g.appendChild(dot); g.appendChild(tx);
        if (onPick) { g.style.cursor = "pointer"; g.onclick = () => onPick("제주"); }
        svg.appendChild(g);
        continue;
      }
      const a = findAnchor(c.name); if (!a) continue;
      const g = document.createElementNS(NS, "g");
      const dot = document.createElementNS(NS, "circle");
      dot.setAttribute("cx", a.cx); dot.setAttribute("cy", a.cy); dot.setAttribute("r", 5);
      dot.setAttribute("fill", "#d9534f"); dot.setAttribute("stroke", "#fff"); dot.setAttribute("stroke-width", "1.5");
      const tx = document.createElementNS(NS, "text");
      tx.setAttribute("x", a.cx + 8); tx.setAttribute("y", a.cy + 4);
      tx.setAttribute("font-size", "11"); tx.setAttribute("font-weight", "700"); tx.setAttribute("fill", "#5d4037");
      tx.setAttribute("style", "paint-order:stroke;stroke:#fffdf9;stroke-width:3px");
      tx.textContent = `${baseName(c.name)} ${c.count}`;
      g.appendChild(dot); g.appendChild(tx);
      if (onPick) { g.style.cursor = "pointer"; g.onclick = () => onPick(c.name); }
      svg.appendChild(g);
    }
    holder.appendChild(appendSummaryEl(visited("domestic"), onPick));
    return holder;
  };

  // 세계 지도: /world.svg(국가 윤곽 에셋) + 위경도 투영 핀
  const worldHolder = async () => {
    const svgText = await fetchSvg("/trips/world.svg");
    const holder = el(`<div class="tp-map-holder"></div>`);
    holder.innerHTML = svgText;
    const svg = holder.querySelector("svg");
    if (!svg) throw new Error("세계 지도 SVG 형식이 이상해요.");
    svg.setAttribute("style", "width:100%;height:auto;display:block;margin:0 auto");
    const px = (lng) => (lng + 180) / 360 * 1000, py = (lat) => (90 - lat) / 180 * 500;
    for (const c of visited("overseas")) {
      if (c.lat == null || c.lng == null) continue;
      const g = document.createElementNS(NS, "g");
      const dot = document.createElementNS(NS, "circle");
      dot.setAttribute("cx", px(c.lng)); dot.setAttribute("cy", py(c.lat)); dot.setAttribute("r", 8);
      dot.setAttribute("fill", "#d9534f"); dot.setAttribute("stroke", "#fff"); dot.setAttribute("stroke-width", "1.5");
      const tx = document.createElementNS(NS, "text");
      tx.setAttribute("x", px(c.lng) + 10); tx.setAttribute("y", py(c.lat) + 4);
      tx.setAttribute("font-size", "15"); tx.setAttribute("font-weight", "700"); tx.setAttribute("fill", "#5d4037");
      tx.setAttribute("style", "paint-order:stroke;stroke:#fffdf9;stroke-width:4px");
      tx.textContent = `${baseName(c.name)} ${c.count}`;
      g.appendChild(dot); g.appendChild(tx);
      if (onPick) { g.style.cursor = "pointer"; g.onclick = () => onPick(c.name); }
      svg.appendChild(g);
    }
    holder.appendChild(appendSummaryEl(visited("overseas"), onPick));
    return holder;
  };

  box.innerHTML = "";
  try {
    if (scope === "overseas") {
      box.appendChild(await worldHolder());
    } else if (scope === "all") {
      // 전체: 국내 지도(왼쪽) + 세계 지도(오른쪽) 좌우 배치. 해외 방문이 없으면 국내만.
      const row = el(`<div style="display:flex;gap:16px;flex-wrap:wrap;align-items:flex-start"></div>`);
      const kh = await koreaHolder(); kh.style.flex = "1 1 300px"; kh.style.minWidth = "280px";
      row.appendChild(kh);
      if (visited("overseas").length) {
        const wh = await worldHolder(); wh.style.flex = "1 1 300px"; wh.style.minWidth = "280px";
        row.appendChild(wh);
      }
      box.appendChild(row);
    } else {
      box.appendChild(await koreaHolder());
    }
  } catch (e) {
    box.innerHTML = `<span style="color:var(--warn)">지도를 불러오지 못했어요: ${esc(e.message || String(e))}</span>`;
  }
}

function appendSummaryEl(visited, onPick) {
  const regions = {};
  for (const c of visited) { if (c.region) regions[c.region] = (regions[c.region] || 0) + c.count; }
  const regList = Object.entries(regions).sort((a, b) => b[1] - a[1]);
  const sum = el(`<div style="margin-top:10px">
    <div class="row" style="gap:4px;margin-bottom:6px">${visited.map((c) => onPick ? `<button class="ghost" data-city="${esc(c.name)}" style="padding:2px 8px">${esc(baseName(c.name))} ${c.count}회</button>` : `<span class="tag">${esc(baseName(c.name))} ${c.count}회</span>`).join("") || `<span class="muted">방문 도시 없음</span>`}</div>
    <div class="muted">${regList.length ? "지역별: " + regList.map(([r, n]) => `${esc(r)} ${n}회`).join(" · ") : "지역별: —"}</div></div>`);
  if (onPick) sum.querySelectorAll("[data-city]").forEach((b) => b.onclick = () => onPick(b.dataset.city));
  return sum;
}

// ── 여행 상세: 기본정보 + 날짜별 타임라인 + 사진 ──────────────────────
async function viewTripDetail(tid) {
  const v = view();
  v.innerHTML = `<div class="card muted">불러오는 중…</div>`;
  let d;
  try { d = await api(`/trips/${tid}`); } catch (e) { throw e; }
  const t = d.trip;
  const days = t.days || [];
  const dayHtml = days.map((dy, i) => {
    const items = (dy.items || []).map((a) => {
      const [ic, lb] = catOf(a.category);
      return `<div class="tp-act">
        <div class="row" style="gap:8px;align-items:flex-start">
          <span class="tp-time">${esc(a.time_slot || "")}</span>
          <span title="${esc(lb)}">${ic}</span>
          <div style="flex:1;min-width:0">
            <b>${esc(a.title || "")}</b>
            ${a.price ? `<span class="tag">${won(a.price)}</span>` : ""}
            ${a.place_link ? `<a href="${esc(a.place_link)}" target="_blank" rel="noopener" style="font-size:13px">🗺 지도</a>` : ""}
            ${a.detail ? `<div class="muted" style="margin-top:2px;white-space:pre-wrap;overflow-wrap:anywhere">${nl2br(a.detail)}</div>` : ""}
          </div>
          <span class="row" style="gap:4px">
            <button class="ghost" data-aedit="${a.id}" title="수정" style="padding:2px 8px">✏️</button>
            <button class="ghost" data-adel="${a.id}" title="삭제" style="padding:2px 8px;color:var(--warn)">✕</button>
          </span>
        </div></div>`;
    }).join("") || `<div class="muted" style="padding:6px 0">이 날의 일정 없음</div>`;
    const wx = dy.date ? (t.weather || {})[dy.date] : "";
    return `<div class="tp-day">
      <div class="tp-day-h"><b>${dy.date ? `${Number(dy.date.slice(5, 7))}월 ${Number(dy.date.slice(8, 10))}일` : `${dy.day_index ? dy.day_index : i + 1}일차`}</b>
        ${dy.date ? `<span class="muted">${esc(koDate(dy.date))}</span>` : ""}
        ${wx ? `<span class="tag">🌤 ${esc(wx)}</span>` : ""}
        ${dy.date ? `<button class="ghost" data-wx="${dy.date}" title="날씨·기온 메모" style="padding:1px 8px">🌤</button>` : ""}</div>
      ${items}</div>`;
  }).join("") || `<div class="card muted">아직 일정이 없어요 — '일정 추가'로 기록해 보세요.</div>`;

  const photos = t.photos || [];
  const photoTile = (p) => `<div class="tp-photo">
      <img class="thumb" data-src="${API}/trips/photos/${p.id}" src="${API}/trips/photos/${p.id}?thumb=1" loading="lazy" />
      <div class="row" style="gap:4px;margin-top:2px">
        ${p.caption ? `<span class="tag" style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(p.caption)}">${esc(p.caption)}</span>` : `<span style="flex:1"></span>`}
        <button class="ghost" data-pcap="${p.id}" title="캡션" style="padding:1px 7px">✏️</button>
        <button class="ghost" data-pdel="${p.id}" title="삭제" style="padding:1px 7px;color:var(--warn)">✕</button>
      </div></div>`;
  const photoHtml = photos.map(photoTile).join("");

  v.innerHTML = `
    <div class="card" style="margin-bottom:14px">
      <div class="row" style="justify-content:space-between">
        <div class="row" style="gap:8px">
          <button class="ghost" id="tpBack" style="padding:4px 10px">← 목록</button>
          <h3 style="margin:0;font-size:18px;color:var(--ink)">${esc(t.title)}</h3>
          ${t.dday ? `<span class="pill">${esc(t.dday)}</span>` : ""}
          <span class="tag">${t.trip_type === "overseas" ? "✈️ 해외" : "🇰🇷 국내"}</span>
        </div>
        <span class="row" style="gap:6px">
          <button class="ghost" id="tpPdf">📄 PDF</button>
          <button class="ghost" id="tpPrint">🖨 인쇄</button>
          <button class="ghost" id="tpEdit">✏️ 여행 수정</button>
          <button class="ghost" id="tpDel" style="color:var(--warn)">삭제</button>
        </span>
      </div>
      <div class="muted" style="margin-top:8px">${esc(fmtRange(t))}</div>
      <div class="row" style="margin-top:6px;gap:4px">
        ${(t.cities || []).map((c) => `<span class="tag">${esc(c)}</span>`).join("")}
        ${t.regions ? `<span class="pill">${esc(t.regions)}</span>` : ""}
        ${(t.members || []).map((m) => `<span class="pill">👤 ${esc(m)}</span>`).join("")}
      </div>
      <div class="muted" style="margin-top:6px">
        ${[t.transport ? `수단: ${t.transport}` : "", t.lodging ? `숙소: ${t.lodging}` : "", t.total_cost ? `경비: ${won(t.total_cost)}` : ""].filter(Boolean).join(" · ") || "기본 정보 없음"}
      </div>
      ${t.notes ? `<div style="margin-top:8px;white-space:pre-wrap;overflow-wrap:anywhere">${nl2br(t.notes)}</div>` : ""}
    </div>
    <div class="card" data-tsec="schedule" style="margin-bottom:14px">
      <div class="row" style="justify-content:space-between">
        <h3 style="margin:0">📅 날짜별 일정 <span class="muted" style="font-weight:400">(${(t.activities || []).length}개)</span></h3>
        <button class="primary" id="tpActAdd" style="padding:5px 12px">+ 일정 추가</button>
      </div>
      <div style="margin-top:10px">${dayHtml}</div>
    </div>
    <div class="card" style="margin-bottom:14px">
      <div class="row" style="justify-content:space-between">
        <h3 style="margin:0">💰 경비 <span class="muted" style="font-weight:400">— 직접 입력한 경비만 집계 (일정 요금은 경비로 치지 않음)</span></h3>
        <span class="muted">${t.manual_cost_total ? `직접 입력 합계 <b>${won(t.manual_cost_total)}</b>` : ""}${t.total_cost ? ` · 총 경비 ${won(t.total_cost)}` : ""}</span>
      </div>
      <div style="margin-top:8px">${costBars(t.cost_by_category)}</div>
      <div style="margin-top:14px;border-top:1px dashed var(--border);padding-top:12px">
        <div class="muted" style="margin-bottom:8px;font-weight:700">✏️ 직접 입력 경비 <span class="muted" style="font-weight:400">— 일정과 별개로 날짜·내용·금액을 직접 기록 (수동 합계 ${won(t.manual_cost_total || 0)})</span></div>
        <div id="tpCostList">${(t.costs || []).map(costRow).join("") || `<div class="muted">직접 입력한 경비가 없어요.</div>`}</div>
        <div class="tp-add-form row" style="gap:6px;margin-top:12px;flex-wrap:wrap">
          <input data-cost-date inputmode="numeric" placeholder="날짜 (예: 3/1, 선택)" style="width:150px" />
          <input data-cost-title placeholder="내용 *" class="grow" style="min-width:140px" />
          <input type="number" min="1" data-cost-amount placeholder="금액(원) *" style="width:120px" />
          <button class="primary" id="tpCostAdd" style="padding:5px 12px">+ 추가</button>
        </div>
      </div>
    </div>
    <div class="card" data-tsec="food" style="margin-bottom:14px">
      <h3 style="margin:0">🍽 맛집 <span class="muted" style="font-weight:400" id="tpPlaceCount-food">(${t.restaurants.length}곳)</span></h3>
      <div style="margin-top:8px" id="tpPlaceList-food">${t.restaurants.map(placeRow).join("") || `<div class="muted">아직 없어요 — 아래에서 추가해 보세요.</div>`}</div>
      <div class="tp-add-form" style="border-top:1px dashed var(--border);margin-top:14px;padding-top:12px">
        <div class="muted" style="margin-bottom:8px;font-weight:700">➕ 새 맛집 추가</div>
      <div class="row" style="gap:6px;margin-top:0;flex-wrap:wrap">
        <input data-place-date="food" inputmode="numeric" placeholder="날짜 (예: 3/1)" style="width:150px" />
        <input data-place-title="food" placeholder="맛집 이름 *" class="grow" style="min-width:140px" />
        <input data-place-link="food" placeholder="지도 링크 (선택)" class="grow" style="min-width:140px" />
        <input type="number" min="0" data-place-price="food" placeholder="가격(원)" style="width:110px" />
        <input data-place-detail="food" placeholder="추가사항 (선택)" class="grow" style="min-width:140px" />
        <button class="primary" data-place-add="food" style="padding:5px 12px">+ 추가</button>
      </div>
      </div>
    </div>
    <div class="card" data-tsec="stay" style="margin-bottom:14px">
      <h3 style="margin:0">🏨 숙소 <span class="muted" style="font-weight:400" id="tpPlaceCount-stay">(${t.stays.length}곳)</span></h3>
      <div style="margin-top:8px" id="tpPlaceList-stay">${t.stays.map(placeRow).join("") || `<div class="muted">아직 없어요 — 아래에서 추가해 보세요.</div>`}</div>
      <div class="tp-add-form" style="border-top:1px dashed var(--border);margin-top:14px;padding-top:12px">
        <div class="muted" style="margin-bottom:8px;font-weight:700">➕ 새 숙소 추가</div>
      <div class="row" style="gap:6px;margin-top:0;flex-wrap:wrap">
        <input data-place-date="stay" inputmode="numeric" placeholder="날짜 (예: 3/1)" style="width:150px" />
        <input data-place-title="stay" placeholder="숙소 이름 *" class="grow" style="min-width:140px" />
        <input data-place-link="stay" placeholder="지도 링크 (선택)" class="grow" style="min-width:140px" />
        <input type="number" min="0" data-place-price="stay" placeholder="가격(원)" style="width:110px" />
        <input data-place-detail="stay" placeholder="추가사항 (선택)" class="grow" style="min-width:140px" />
        <button class="primary" data-place-add="stay" style="padding:5px 12px">+ 추가</button>
      </div>
      </div>
    </div>    <div class="card" data-tsec="checklist" style="margin-bottom:14px">
      <div class="row" style="justify-content:space-between">
        <h3 style="margin:0">🎒 준비물 체크리스트 <span class="muted" style="font-weight:400" id="tpCkCount">(${(t.checklist || []).filter((c) => c.done).length}/${(t.checklist || []).length})</span></h3>
      </div>
      <div style="margin-top:8px" id="tpCkList">${(t.checklist || []).map((c) => `<label class="row" style="gap:8px;padding:4px 0;cursor:pointer"><input type="checkbox" data-ck="${c.id}" ${c.done ? "checked" : ""} /><span class="tp-ck-label" style="${c.done ? "text-decoration:line-through;color:var(--sub)" : ""}">${esc(c.label)}</span><button class="ghost" data-ckdel="${c.id}" style="padding:1px 7px;margin-left:auto;color:var(--warn)">✕</button></label>`).join("") || `<div class="muted">항목이 없어요.</div>`}</div>
      <div class="tp-add-form" style="border-top:1px dashed var(--border);margin-top:12px;padding-top:12px">
        <div class="muted" style="margin-bottom:8px;font-weight:700">➕ 새 준비물 추가</div>
        <div class="row" style="gap:6px">
          <input class="grow" id="tpCkNew" placeholder="항목 추가" style="min-width:160px" />
          <button class="primary" id="tpCkAdd" style="padding:5px 12px">+ 추가</button>
        </div>
      </div>
      <div id="tpCkMsg" style="color:var(--warn);margin-top:6px;font-size:13px"></div>
    </div>
    <div class="card" style="margin-bottom:14px">
      <h3 style="margin:0">📝 메모 <span class="muted" style="font-weight:400">— 이 여행에만 저장되는 메모장</span></h3>
      <textarea id="tpMemo" placeholder="자잘한 것들을 여기에 적어두세요…" style="width:100%;min-height:90px;margin-top:10px;box-sizing:border-box">${esc(t.memo || "")}</textarea>
      <div class="row" style="margin-top:8px;gap:8px"><button class="primary" id="tpMemoSave">메모 저장</button><span id="tpMemoMsg" class="muted"></span></div>
    </div>
    <div class="card">
      <div class="row" style="justify-content:space-between">
        <h3 style="margin:0">📷 사진 <span class="muted" style="font-weight:400">(${photos.length}장)</span></h3>
        <span class="row" style="gap:6px">
          <input type="file" id="tpPhotoIn" accept="image/*" multiple style="display:none" />
          <button class="primary" id="tpPhotoAdd" style="padding:5px 12px">+ 사진 업로드</button>
        </span>
      </div>
      <div class="imggrid" style="margin-top:10px">${photoHtml || `<div class="muted">사진이 없어요.</div>`}</div>
    </div>`;

  // 인쇄·PDF와 같은 섹션 순서(설정 → 여행 탭) 적용 — 4개 카드만 재배열
  api("/settings").then((s) => {
    const order = s.trip_pdf_section_order || ["schedule", "food", "stay", "checklist"];
    const cards = order.map((k) => v.querySelector(`[data-tsec="${k}"]`)).filter(Boolean);
    if (cards.length === 4 && cards[0].nextElementSibling && !cards[0].nextElementSibling.matches("[data-tsec]")) return;
    const anchor = cards[0]; if (!anchor) return;
    const parent = anchor.parentNode;
    cards.forEach((c) => parent.insertBefore(c, anchor));
  }).catch(() => {});
  $("#tpMemoSave").onclick = async () => {
    try {
      await patch(`/trips/${tid}/memo`, { memo: $("#tpMemo").value });
      $("#tpMemoMsg").innerHTML = `<span style="color:var(--ok)">✅ 저장됨</span>`;
    } catch (e) { $("#tpMemoMsg").innerHTML = `<span style="color:var(--warn)">저장 실패: ${esc(e.message || String(e))}</span>`; }
  };
  const bindCostRows = () => {
    v.querySelectorAll("[data-cost-del]").forEach((b) => { b.onclick = async () => {
      if (!confirm("이 경비를 삭제할까요?")) return;
      try { await del(`/trips/costs/${b.dataset.costDel}`); b.closest(".tp-act").remove(); }
      catch (e) { alert("삭제 실패: " + (e.message || e)); } }; });
    v.querySelectorAll("[data-cost-edit]").forEach((b) => { b.onclick = async () => {
      const row = b.closest(".tp-act"); const c = JSON.parse(row.dataset.cost || "{}");
      row.outerHTML = `<div class="tp-act" data-editing="1" style="border:1px solid var(--line);border-radius:8px;padding:8px">
        <div class="row" style="gap:6px;flex-wrap:wrap">
          <input data-e-date inputmode="numeric" placeholder="날짜 (예: 3/1, 선택)" value="${esc(c.date || "")}" style="width:130px" />
          <input data-e-title placeholder="내용 *" value="${esc(c.title || "")}" class="grow" style="min-width:130px" />
          <input type="number" min="1" data-e-amount placeholder="금액(원) *" value="${c.amount ?? ""}" style="width:110px" />
          <button class="primary" data-e-save style="padding:4px 12px">저장</button>
          <button class="ghost" data-e-cancel style="padding:4px 12px">취소</button></div></div>`;
      const er = v.querySelector("[data-editing]");
      er.querySelector("[data-e-cancel]").onclick = () => { er.outerHTML = costRow(c); bindCostRows(); };
      er.querySelector("[data-e-save]").onclick = async () => {
        const title = er.querySelector("[data-e-title]").value.trim();
        const rawDate = er.querySelector("[data-e-date]").value.trim();
        const date = rawDate ? parsePlaceDate(rawDate) : null;
        if (!title || rawDate && !date) { alert("내용과 날짜 형식을 확인하세요."); return; }
        try {
          await patch(`/trips/costs/${c.id}`, { title, date, amount: Number(er.querySelector("[data-e-amount]").value) });
          er.outerHTML = costRow({ ...c, title, date, amount: Number(er.querySelector("[data-e-amount]").value) });
          bindCostRows();
        } catch (e) { alert("수정 실패: " + (e.message || e)); }
      };
    }; });
  };
  bindCostRows();
  $("#tpCostAdd").onclick = async () => {
    const title = v.querySelector("[data-cost-title]").value.trim();
    const amount = Number(v.querySelector("[data-cost-amount]").value);
    const date = parsePlaceDate(v.querySelector("[data-cost-date]").value);
    if (!title || !amount || amount <= 0) { alert("내용과 금액(0보다 큰 숫자)을 입력하세요."); return; }
    try {
      const r = await post(`/trips/${tid}/costs`, { date, title, amount });
      const listEl = $("#tpCostList");
      const empty = listEl.querySelector(".muted"); if (empty) empty.remove();
      listEl.insertAdjacentHTML("beforeend", costRow({ id: r.id || Date.now(), date, title, amount }));
      bindCostRows();
      ["title", "amount", "date"].forEach((k) => { const elx = v.querySelector(`[data-cost-${k}]`); if (elx) elx.value = ""; });
    } catch (e) { alert("추가 실패: " + (e.message || e)); }
  };
  $("#tpBack").onclick = () => backToList();
  $("#tpEdit").onclick = () => openTripDialog(t);
  $("#tpDel").onclick = async () => {
    if (!confirm(`'${t.title}' 여행과 일정·사진을 삭제할까요? (복구할 수 없어요)`)) return;
    try { await del(`/trips/${tid}`); } catch (e) { alert("삭제 실패: " + (e.message || e)); return; }
    backToList();
  };
  $("#tpActAdd").onclick = () => openActDialog(tid, null, days.length ? days[days.length - 1] : null);
  $("#tpPdf").onclick = async () => {
    const btn = $("#tpPdf"); btn.disabled = true; btn.textContent = "PDF 만드는 중…";
    try {
      const r = await post(`/trips/${tid}/export`, {});
      const res = await fetch(`${API}/album/export/${r.id}/download`);
      if (!res.ok) throw new Error(`다운로드 실패 HTTP ${res.status}`);
      const blob = await res.blob(); const url = URL.createObjectURL(blob);
      const a = document.createElement("a"); a.href = url; a.download = `trip-${tid}.pdf`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
      btn.textContent = "✅ 완료";
    } catch (e) { btn.textContent = "📄 PDF"; alert("PDF 내보내기 실패: " + (e.message || e)); }
    btn.disabled = false;
  };
  $("#tpPrint").onclick = () => window.print();
  v.querySelectorAll("[data-wx]").forEach((b) => b.onclick = async () => {
    const cur = (t.weather || {})[b.dataset.wx] || "";
    const val = prompt("날씨·기온 메모 (예: 맑음 18~24도)", cur);
    if (val === null) return;
    try { await patch(`/trips/${tid}/weather`, { date: b.dataset.wx, weather: val.trim() }); viewTrips(); }
    catch (e) { alert("날씨 저장 실패: " + (e.message || e)); }
  });
  v.querySelectorAll("[data-ck]").forEach((cb) => cb.onchange = async () => {
    try {
      await patch(`/trips/checklist/${cb.dataset.ck}`, { done: cb.checked });
      // 전체 재렌더 금지 — 화면 맨 위로 올라가는 문제. 체크 표시·카운트만 제자리 갱신.
      const lab = cb.closest("label")?.querySelector(".tp-ck-label");
      if (lab) lab.style.cssText = cb.checked ? "text-decoration:line-through;color:var(--sub)" : "";
      const all = [...v.querySelectorAll("[data-ck]")];
      const cnt = $("#tpCkCount");
      if (cnt) cnt.textContent = `(${all.filter((x) => x.checked).length}/${all.length})`;
    } catch (e) { cb.checked = !cb.checked; alert("체크 실패: " + (e.message || e)); }
  });
  v.querySelectorAll("[data-ckdel]").forEach((b) => b.onclick = async () => {
    try {
      await del(`/trips/checklist/${b.dataset.ckdel}`);
      b.closest("label").remove();
      const listEl = $("#tpCkList");
      if (listEl && !listEl.querySelector("label")) listEl.innerHTML = `<div class="muted">항목이 없어요.</div>`;
      refreshCkCount();
    } catch (e) { alert("삭제 실패: " + (e.message || e)); }
  });
  const bindPlaceRows = (container) => {
    container.querySelectorAll("[data-place-del]").forEach((b) => {
      if (b.dataset.bound) return; b.dataset.bound = "1";
      b.onclick = async () => {
        try {
          await del(`/trips/places/${b.dataset.placeDel}`);
          const row = b.closest(".tp-act"); const listEl = b.closest("[id^='tpPlaceList-']");
          row.remove();
          const n = listEl.querySelectorAll(".tp-act").length;
          if (!n) listEl.innerHTML = `<div class="muted">아직 없어요 — 아래에서 추가해 보세요.</div>`;
          const kind = container.id.replace("tpPlaceList-", "");
          const cnt = $(`#tpPlaceCount-${kind}`); if (cnt) cnt.textContent = `(${n}곳)`;
        } catch (e) { alert("삭제 실패: " + (e.message || e)); }
      };
    });
    container.querySelectorAll("[data-place-edit]").forEach((b) => {
      b.onclick = async () => {
        const row = b.closest(".tp-act");
        const a = JSON.parse(row.dataset.place || "{}");
        const kind = container.id.replace("tpPlaceList-", "");
        const editHtml = `<div class="tp-act" data-editing="1" style="border:1px solid var(--line);border-radius:8px;padding:8px">
          <div class="row" style="gap:6px;flex-wrap:wrap">
            <input data-e-date inputmode="numeric" placeholder="날짜 (예: 3/1, 선택)" value="${esc(a.date || "")}" style="width:130px" />
            <input data-e-title placeholder="이름 *" value="${esc(a.title || "")}" class="grow" style="min-width:130px" />
            <input data-e-link placeholder="지도 링크 (선택)" value="${esc(a.place_link || "")}" class="grow" style="min-width:130px" />
            <input type="number" min="0" data-e-price placeholder="가격(원)" value="${a.price ?? ""}" style="width:100px" />
          </div>
          <div class="row" style="gap:6px;margin-top:6px;flex-wrap:wrap">
            <input data-e-detail placeholder="추가사항 (선택)" value="${esc(a.detail || "")}" class="grow" style="min-width:200px" />
            <button class="primary" data-e-save style="padding:4px 12px">저장</button>
            <button class="ghost" data-e-cancel style="padding:4px 12px">취소</button>
          </div></div>`;
        row.outerHTML = editHtml;
        const editRow = container.querySelector("[data-editing]");
        const cancel = () => { editRow.outerHTML = placeRow(a); bindPlaceRows(container); };
        editRow.querySelector("[data-e-cancel]").onclick = cancel;
        editRow.querySelector("[data-e-save]").onclick = async () => {
          const title = editRow.querySelector("[data-e-title]").value.trim();
          if (!title) { alert("제목을 입력하세요."); return; }
          const rawDate = editRow.querySelector("[data-e-date]").value.trim();
          const date = rawDate ? parsePlaceDate(rawDate) : null;
          if (rawDate && !date) { alert("날짜 형식을 확인하세요 (예: 3/1)."); return; }
          const pv = editRow.querySelector("[data-e-price]").value;
          try {
            await patch(`/trips/places/${a.id}`, {
              title, date,
              detail: editRow.querySelector("[data-e-detail]").value.trim() || null,
              place_link: editRow.querySelector("[data-e-link]").value.trim() || null,
              price: pv ? Number(pv) : null });
            editRow.outerHTML = placeRow({ ...a, title, date, detail: editRow.querySelector("[data-e-detail]").value.trim() || null,
              place_link: editRow.querySelector("[data-e-link]").value.trim() || null, price: pv ? Number(pv) : null });
            bindPlaceRows(container);
          } catch (e) { alert("수정 실패: " + (e.message || e)); }
        };
      };
    });
  };
  const placeListEl = (kind) => $(`#tpPlaceList-${kind}`);
  const refreshPlaceCount = (kind) => {
    const listEl = placeListEl(kind); const cnt = $(`#tpPlaceCount-${kind}`);
    if (listEl && cnt) cnt.textContent = `(${listEl.querySelectorAll(".tp-act").length}곳)`;
  };
  bindPlaceRows(placeListEl("food")); bindPlaceRows(placeListEl("stay"));
  const parsePlaceDate = (raw) => {
    // "3/1", "3.1", "2027-03-01", "20270301" → ISO. 연도 없으면 여행 시작 연도.
    const s = String(raw || "").trim();
    const year0 = (t.start_date || "").slice(0, 4);
    let m = s.match(/^(\d{4})[-/.]?(\d{1,2})[-/.]?(\d{1,2})$/);
    if (m) return `${m[1]}-${m[2].padStart(2, "0")}-${m[3].padStart(2, "0")}`;
    m = s.match(/^(\d{1,2})[-/.](\d{1,2})$/);
    if (m && year0) return `${year0}-${m[1].padStart(2, "0")}-${m[2].padStart(2, "0")}`;
    return null;
  };
  v.querySelectorAll("[data-place-add]").forEach((b) => b.onclick = async () => {
    const kind = b.dataset.placeAdd;
    const titleEl = v.querySelector(`[data-place-title="${kind}"]`);
    const title = titleEl.value.trim();
    const date = parsePlaceDate(v.querySelector(`[data-place-date="${kind}"]`).value);  // 날짜는 선택(없으면 null)
    if (!title) { alert("제목을 입력하세요."); return; }
    try {
      const link = v.querySelector(`[data-place-link="${kind}"]`).value.trim() || null;
      const priceVal = v.querySelector(`[data-place-price="${kind}"]`).value;
      const price = priceVal ? Number(priceVal) : null;
      const detail = (v.querySelector(`[data-place-detail="${kind}"]`)?.value || "").trim() || null;
      const r = await post(`/trips/${tid}/places`, { kind, date, title, detail, place_link: link, price });
      const listEl = placeListEl(kind);
      const empty = listEl.querySelector(".muted"); if (empty && !listEl.querySelector(".tp-act")) empty.remove();
      listEl.insertAdjacentHTML("beforeend", placeRow({ id: r.id || Date.now(), kind, date, title, detail, place_link: link, price }));
      bindPlaceRows(listEl); refreshPlaceCount(kind);
      ["title", "link", "price", "detail"].forEach((k) => { const elx = v.querySelector(`[data-place-${k}="${kind}"]`); if (elx) elx.value = ""; });
      titleEl.focus();
    } catch (e) { alert("추가 실패: " + (e.message || e)); }
  });
  const refreshCkCount = () => {
    const boxes = [...document.querySelectorAll("#tpCkList input[type=checkbox]")];
    const cnt = $("#tpCkCount");
    if (cnt) cnt.textContent = `(${boxes.filter((x) => x.checked).length}/${boxes.length})`;
  };
  const ckAdd = async () => {
    const inp = $("#tpCkNew"); const label = inp.value.trim(); if (!label) return;
    try {
      const r = await post(`/trips/${tid}/checklist`, { label });
      const listEl = $("#tpCkList");
      const empty = listEl.querySelector(".muted"); if (empty && !listEl.querySelector("label")) empty.remove();
      const lab = document.createElement("label");
      lab.className = "row"; lab.style.cssText = "gap:8px;padding:4px 0;cursor:pointer";
      lab.innerHTML = `<input type="checkbox" data-ck="${r.id || Date.now()}" /><span class="tp-ck-label">${esc(label)}</span><button class="ghost" data-ckdel="${r.id || Date.now()}" style="padding:1px 7px;margin-left:auto;color:var(--warn)">✕</button>`;
      listEl.appendChild(lab);
      const cb = lab.querySelector("input[type=checkbox]");
      cb.onchange = async () => {
        try { await patch(`/trips/checklist/${cb.dataset.ck}`, { done: cb.checked }); } catch (e) { alert("저장 실패: " + (e.message || e)); }
        lab.querySelector(".tp-ck-label").style.cssText = cb.checked ? "text-decoration:line-through;color:var(--sub)" : "";
        refreshCkCount();
      };
      lab.querySelector("[data-ckdel]").onclick = async (ev) => {
        ev.preventDefault();
        try {
          await del(`/trips/checklist/${ev.currentTarget.dataset.ckdel}`);
          lab.remove();
          if (!listEl.querySelector("label")) listEl.innerHTML = `<div class="muted">항목이 없어요.</div>`;
          refreshCkCount();
        } catch (e) { alert("삭제 실패: " + (e.message || e)); }
      };
      refreshCkCount();
      inp.value = ""; inp.focus();
    } catch (e) { $("#tpCkMsg").textContent = "추가 실패: " + (e.message || e); }
  };
  $("#tpCkAdd").onclick = ckAdd;
  $("#tpCkNew").onkeydown = (ev) => { if (ev.key === "Enter") ckAdd(); };
  v.querySelectorAll("[data-aedit]").forEach((b) => b.onclick = () => {
    const a = (t.activities || []).find((x) => x.id === Number(b.dataset.aedit));
    openActDialog(tid, a);
  });
  v.querySelectorAll("[data-adel]").forEach((b) => b.onclick = async () => {
    if (!confirm("이 일정을 삭제할까요?")) return;
    try { await del(`/trips/activities/${b.dataset.adel}`); } catch (e) { alert("삭제 실패: " + (e.message || e)); return; }
    viewTrips();
  });
  // 사진 — 클릭 확대 / 캡션 / 삭제 / 업로드
  $("#tpPhotoAdd").onclick = () => $("#tpPhotoIn").click();
  $("#tpPhotoIn").onchange = async (ev) => {
    const files = Array.from(ev.target.files || []);
    if (!files.length) return;
    const btn = $("#tpPhotoAdd");
    btn.disabled = true; btn.textContent = "업로드 중…";
    try {
      const r = await upload(`/trips/${tid}/photos`, files);
      const grid = v.querySelector(".imggrid");
      const empty = grid.querySelector(".muted"); if (empty) empty.remove();
      for (const p of (r.photos || [])) grid.insertAdjacentHTML("beforeend", photoTile(p));
      // 사진 개수 표기는 다음 상세 진입 시 갱신(스크롤 유지 우선)
    } catch (e) { alert("업로드 실패: " + (e.message || e)); }
    btn.disabled = false; btn.textContent = "+ 사진 업로드";
    ev.target.value = "";
  };
  v.querySelectorAll(".tp-photo img").forEach((im) => im.onclick = () => lightbox(im.dataset.src));
  v.querySelectorAll("[data-pcap]").forEach((b) => b.onclick = async () => {
    const p = photos.find((x) => x.id === Number(b.dataset.pcap));
    const c = prompt("사진 캡션", (p && p.caption) || "");
    if (c === null) return;
    try { await patch(`/trips/photos/${b.dataset.pcap}`, { caption: c }); } catch (e) { alert("저장 실패: " + (e.message || e)); return; }
    if (p) p.caption = c;
    const tile = b.closest(".tp-photo"); if (tile) tile.outerHTML = photoTile(p);
  });
  v.querySelectorAll("[data-pdel]").forEach((b) => b.onclick = async () => {
    if (!confirm("이 사진을 삭제할까요? (파일도 함께 삭제돼요)")) return;
    try { await del(`/trips/photos/${b.dataset.pdel}`); } catch (e) { alert("삭제 실패: " + (e.message || e)); return; }
    const tile = b.closest(".tp-photo"); if (tile) tile.remove();
  });
}

// ── 여행 생성/수정_dialog ──────────────────────
function openTripDialog(t) {
  const isNew = !t;
  t = t || { title: "", start_date: "", end_date: "", trip_type: _st.filter === "overseas" ? "overseas" : "domestic", regions: "", cities: [], transport: "", lodging: "", total_cost: "", members: [], notes: "" };
  const dlg = el(`<dialog><div class="body">
    <div class="row" style="justify-content:space-between"><h3 style="margin:0">${isNew ? "새 여행" : "여행 수정"}</h3>
      <button class="ghost" id="tpdX" style="padding:2px 10px">✕</button></div>
    <input class="grow" id="tpdTitle" placeholder="제목 (예: 2026.10 제주도 여행)" value="${esc(t.title || "")}" style="width:100%;margin-top:10px" />
    <div class="row" style="margin-top:8px">
      <input type="date" id="tpdStart" value="${esc(t.start_date || "")}" style="width:160px" />
      <span class="muted">~</span>
      <input type="date" id="tpdEnd" value="${esc(t.end_date || "")}" style="width:160px" />
      <select id="tpdType" style="width:110px">
        <option value="domestic" ${t.trip_type !== "overseas" ? "selected" : ""}>국내</option>
        <option value="overseas" ${t.trip_type === "overseas" ? "selected" : ""}>해외</option>
      </select>
    </div>
    <div class="row" style="margin-top:8px">
      <input class="grow" id="tpdRegions" placeholder="지역 (예: 제주 / 강원)" value="${esc(t.regions || "")}" />
      <input class="grow" id="tpdCities" placeholder="도시 (쉼표구분: 제주시,서귀포시)" value="${esc((t.cities || []).join(", "))}" />
    </div>
    <div class="row" style="margin-top:8px">
      <input class="grow" id="tpdTransport" placeholder="수단 (KTX/자동차/비행기…)" value="${esc(t.transport || "")}" />
      <input class="grow" id="tpdlodging" placeholder="숙소" value="${esc(t.lodging || "")}" />
      <input id="tpdCost" type="number" min="0" placeholder="총 경비(원)" value="${t.total_cost || ""}" style="width:130px" />
    </div>
    <input class="grow" id="tpdMembers" placeholder="동행 (쉼표구분)" value="${esc((t.members || []).join(", "))}" style="width:100%;margin-top:8px" />
    <textarea id="tpdNotes" placeholder="메모" style="margin-top:8px">${esc(t.notes || "")}</textarea>
    <div class="row" style="margin-top:10px;justify-content:flex-end">
      <button class="primary" id="tpdSave">${isNew ? "만들기" : "저장"}</button>
      <button class="ghost" id="tpdClose">닫기</button>
    </div>
    <div id="tpdMsg" style="color:var(--warn);margin-top:6px;font-size:13px"></div>
  </div></dialog>`);
  document.body.appendChild(dlg); dlg.showModal();
  const close = () => dlg.remove();
  $("#tpdX", dlg).onclick = close; $("#tpdClose", dlg).onclick = close;
  $("#tpdSave", dlg).onclick = async () => {
    const msg = $("#tpdMsg", dlg);
    const splitList = (s) => s.split(",").map((x) => x.trim()).filter(Boolean);
    const payload = {
      title: $("#tpdTitle", dlg).value.trim(),
      start_date: $("#tpdStart", dlg).value,
      end_date: $("#tpdEnd", dlg).value || $("#tpdStart", dlg).value,
      trip_type: $("#tpdType", dlg).value,
      regions: $("#tpdRegions", dlg).value.trim(),
      cities: splitList($("#tpdCities", dlg).value),
      transport: $("#tpdTransport", dlg).value.trim() || null,
      lodging: $("#tpdlodging", dlg).value.trim() || null,
      total_cost: $("#tpdCost", dlg).value ? Number($("#tpdCost", dlg).value) : null,
      members: splitList($("#tpdMembers", dlg).value),
      notes: $("#tpdNotes", dlg).value,
    };
    if (!payload.title) { msg.textContent = "제목을 입력하세요."; return; }
    if (!payload.start_date) { msg.textContent = "시작 날짜를 입력하세요."; return; }
    msg.textContent = "";
    try {
      if (isNew) { const r = await post("/trips", payload); close(); return openTrip(r.id); }
      else { await patch(`/trips/${t.id}`, payload); }
      close(); viewTrips();
    } catch (e) { msg.textContent = "저장 실패: " + (e.message || e); }
  };
}

// ── 일정(활동) 추가/수정_dialog ──────────────────────
function openActDialog(tid, a, lastDay) {
  const isNew = !a;
  a = a || { day_index: lastDay && lastDay.day_index ? lastDay.day_index : "", date: (lastDay && lastDay.date) || "", time_slot: "", category: "sight", title: "", detail: "", place_link: "", price: "" };
  const dlg = el(`<dialog><div class="body">
    <div class="row" style="justify-content:space-between"><h3 style="margin:0">${isNew ? "일정 추가" : "일정 수정"}</h3>
      <button class="ghost" id="tpaX" style="padding:2px 10px">✕</button></div>
    <div class="row" style="margin-top:10px">
      <input id="tpaDay" type="number" min="1" placeholder="N일차" value="${esc(a.day_index ?? "")}" style="width:90px" />
      <input id="tpaDate" type="date" value="${esc(a.date || "")}" style="width:160px" />
      <input id="tpaTime" placeholder="시간 (예: 09:00 / 10:30~12:00)" value="${esc(a.time_slot || "")}" class="grow" />
      <select id="tpaCat" style="width:110px">
        ${Object.entries(CATS).map(([k, [, lb]]) => `<option value="${k}" ${a.category === k ? "selected" : ""}>${lb}</option>`).join("")}
      </select>
    </div>
    <input id="tpaTitle" placeholder="장소/활동 제목 *" value="${esc(a.title || "")}" style="width:100%;margin-top:8px" />
    <textarea id="tpaDetail" placeholder="세부 내용 (메모·링크 메모 등)" style="margin-top:8px">${esc(a.detail || "")}</textarea>
    <div class="row" style="margin-top:8px">
      <input id="tpaLink" placeholder="지도 링크 (네이버/카카오)" value="${esc(a.place_link || "")}" class="grow" />
      <input id="tpaPrice" type="number" min="0" placeholder="비용(원)" value="${a.price ?? ""}" style="width:120px" />
    </div>
    <div class="row" style="margin-top:10px;justify-content:flex-end">
      <button class="primary" id="tpaSave">${isNew ? "추가" : "저장"}</button>
      <button class="ghost" id="tpaClose">닫기</button>
    </div>
    <div id="tpaMsg" style="color:var(--warn);margin-top:6px;font-size:13px"></div>
  </div></dialog>`);
  document.body.appendChild(dlg); dlg.showModal();
  const close = () => dlg.remove();
  $("#tpaX", dlg).onclick = close; $("#tpaClose", dlg).onclick = close;
  $("#tpaSave", dlg).onclick = async () => {
    const msg = $("#tpaMsg", dlg);
    const payload = {
      day_index: $("#tpaDay", dlg).value ? Number($("#tpaDay", dlg).value) : null,
      date: $("#tpaDate", dlg).value || null,
      time_slot: $("#tpaTime", dlg).value.trim() || null,
      category: $("#tpaCat", dlg).value,
      title: $("#tpaTitle", dlg).value.trim(),
      detail: $("#tpaDetail", dlg).value || null,
      place_link: $("#tpaLink", dlg).value.trim() || null,
      price: $("#tpaPrice", dlg).value ? Number($("#tpaPrice", dlg).value) : null,
    };
    if (!payload.title) { msg.textContent = "제목을 입력하세요."; return; }
    msg.textContent = "";
    try {
      if (isNew) await post(`/trips/${tid}/activities`, payload);
      else await patch(`/trips/activities/${a.id}`, payload);
      close(); viewTrips();
    } catch (e) { msg.textContent = "저장 실패: " + (e.message || e); }
  };
}