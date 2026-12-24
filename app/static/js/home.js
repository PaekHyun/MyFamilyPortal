// ── 모듈 1: 홈 ────────────────────────────────
import { api, $, esc, fmtWhen, view } from "./core.js";
import { gotoTrip, renderTripMap } from "./trips.js";

export async function viewHome() {
  const d = await api("/home/widgets");
  const v = view();
  const kd = d.key_dates.map((k) => `<li><span class="pill">${esc(k.dday || "")}</span>${esc(k.label)} <span class="tag">${esc(k.date)}</span></li>`).join("") || `<li class="muted">예정된 기념일 없음</li>`;
  const ev = d.events.map((e) => `<li>${esc(e.summary || "(제목없음)")} <span class="tag">${esc(fmtWhen(e.start_at))}</span></li>`).join("") || `<li class="muted">일정 없음</li>`;
  const ki = d.diary_kid.map((x) => `<li>${esc(x.diary_date)} ${esc(x.title || "")}</li>`).join("") || `<li class="muted">없음</li>`;
  const pa = d.diary_parents.map((x) => `<li>${esc(x.diary_date)} ${esc(x.author)} ${esc(x.title || "")}</li>`).join("") || `<li class="muted">없음</li>`;
  const bd = d.board.map((x) => `<li>${esc(x.author)} ${esc((x.body || "").slice(0, 50))}</li>`).join("") || `<li class="muted">없음</li>`;
  const gm = d.gamification.map((g) => `<li>Lv.${g.level} · ${g.points}pt</li>`).join("") || `<li class="muted">기록 없음</li>`;
  v.innerHTML = `
    <div class="card" style="margin-bottom:16px">
      <div class="big">${esc(d.today)}</div>
      <div class="muted">가족 허브 · 왼쪽 탭에서 각 모듈로 이동</div>
    </div>
    <div class="grid">
      ${d.next_trip ? `<div class="card"><h3>✈️ 다음 여행 · D-Day</h3><ul><li><span class="pill">${esc(d.next_trip.dday || "")}</span><b>${esc(d.next_trip.title)}</b> <span class="tag">${esc(d.next_trip.start_date || "")}${d.next_trip.end_date && d.next_trip.end_date !== d.next_trip.start_date ? " ~ " + esc(d.next_trip.end_date) : ""}</span></li></ul></div>` : ""}
      <div class="card"><h3>기념일 · D-Day</h3><ul>${kd}</ul></div>
      <div class="card"><h3>다가오는 일정</h3><ul>${ev}</ul></div>
      <div class="card"><h3>아이 일기</h3><ul>${ki}</ul></div>
      <div class="card"><h3>부모 일기</h3><ul>${pa}</ul></div>
      <div class="card"><h3>가족 게시판</h3><ul>${bd}</ul></div>
      <div class="card"><h3>영어 진행</h3><ul>${gm}</ul></div>
    </div>
    <div class="card" style="margin-top:16px" id="hmTrips">
      <div class="row" style="justify-content:space-between">
        <h3 style="margin:0">✈️ 여행</h3>
        <button class="ghost" id="hmTripsGo" style="padding:4px 12px">여행 탭 열기 →</button>
      </div>
      <div class="hm-trips">
        <div><h3 class="hm-sub">🇰🇷 국내 · 여행</h3><div class="hm-up-past"><div class="hm-up-col"><div class="hm-col-title">다가올 여행</div><ul id="hmUpcoming-domestic"><li class="muted">불러오는 중…</li></ul></div><div class="hm-past-col"><div class="hm-col-title">지난 여행</div><ul id="hmPast-domestic" class="hm-past"><li class="muted">불러오는 중…</li></ul></div></div></div>
        <div><h3 class="hm-sub">🗺 국내 방문 지도</h3><div id="hmMap-domestic" class="muted">불러오는 중…</div></div>
        <div><h3 class="hm-sub">📊 국내 여행 통계</h3><div id="hmStats-domestic" class="muted">불러오는 중…</div></div>
        <div><h3 class="hm-sub">🌍 해외 · 여행</h3><div class="hm-up-past"><div class="hm-up-col"><div class="hm-col-title">다가올 여행</div><ul id="hmUpcoming-overseas"><li class="muted">불러오는 중…</li></ul></div><div class="hm-past-col"><div class="hm-col-title">지난 여행</div><ul id="hmPast-overseas" class="hm-past"><li class="muted">불러오는 중…</li></ul></div></div></div>
        <div><h3 class="hm-sub">🗺 해외 방문 지도</h3><div id="hmMap-overseas" class="muted">불러오는 중…</div></div>
        <div><h3 class="hm-sub">📊 해외 여행 통계</h3><div id="hmStats-overseas" class="muted">불러오는 중…</div></div>
      </div>
    </div>`;
  $("#hmTripsGo").onclick = () => { location.hash = "trips"; };
  loadTripWidget();
}

// 여행 위젯(2행×3열) — 국내 행 / 해외 행: 다가올 여행(최대 3)·지난 여행(전체) / 방문 지도 / 통계.
async function loadTripWidget() {
  let w;
  try { w = await api("/trips/widget"); } catch (e) {
    ["domestic", "overseas"].forEach((tt) => {
      const u = $(`#hmUpcoming-${tt}`), m = $(`#hmMap-${tt}`), s = $(`#hmStats-${tt}`);
      if (u) u.innerHTML = `<li class="muted" style="color:var(--warn)">불러오기 실패: ${esc(e.message || String(e))}</li>`;
      if (m) m.innerHTML = `<span style="color:var(--warn)">불러오기 실패</span>`;
      if (s) s.innerHTML = `<span class="muted" style="color:var(--warn)">불러오기 실패</span>`;
    });
    return;
  }
  for (const tt of ["domestic", "overseas"]) {
    const cell = w[tt] || {};
    const up = cell.upcoming || [];
    const upEl = $(`#hmUpcoming-${tt}`);
    upEl.innerHTML = up.map((t) =>
      `<li data-ttid="${t.id}" style="cursor:pointer"><span class="pill">${esc(t.dday || "")}</span> ${esc(t.title)}<div class="muted">${esc(t.start_date || "")}${t.end_date && t.end_date !== t.start_date ? " ~ " + esc(t.end_date) : ""}</div></li>`).join("")
      || `<li class="muted">다가올 여행 없음</li>`;
    upEl.querySelectorAll("[data-ttid]").forEach((li) => li.onclick = () => gotoTrip(Number(li.dataset.ttid)));
    // 지난 여행은 전부 표시(스크롤)
    const pastEl = $(`#hmPast-${tt}`);
    pastEl.innerHTML = (cell.past || []).map((t) =>
      `<li data-ttid="${t.id}" style="cursor:pointer"><span class="tag">${esc(t.start_date || "")}</span> ${esc(t.title)}</li>`).join("")
      || `<li class="muted">지난 여행 없음</li>`;
    pastEl.querySelectorAll("[data-ttid]").forEach((li) => li.onclick = () => gotoTrip(Number(li.dataset.ttid)));
    // 지도: 국내=한국 지도, 해외=세계지도
    renderTripMap($(`#hmMap-${tt}`), { mapData: cell.map }, undefined, tt);
    // 통계: 유형별 분리 집계
    const st = cell.stats || {};
    const top = (st.top_cities || []).slice(0, 5).map((c) => `<span class="tag">${esc(c.city)} ${c.count}회</span>`).join(" ");
    const years = Object.entries(st.by_year || {}).map(([y, n]) => `${y}(${n})`).join(" · ");
    $(`#hmStats-${tt}`).innerHTML = `
      <div class="big" style="font-size:20px">총 ${st.total_trips || 0}회</div>
      <div class="muted">도시 ${st.distinct_cities || 0}개${st.total_cost ? ` · 경비 ${Number(st.total_cost).toLocaleString("ko-KR")}원` : ""}</div>
      <div style="margin-top:8px">${top || `<span class="muted">방문 도시 없음</span>`}</div>
      <div class="muted" style="margin-top:6px">연도별: ${esc(years) || "—"}</div>`;
  }
}
