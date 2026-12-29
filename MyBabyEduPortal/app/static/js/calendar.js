// ── 모듈 2: 캘린더 (월 그리드) ──────────────────
import { API, api, $, el, esc, pad2, patch, post, today, upload, view } from "./core.js";

let CAL = { y: new Date().getFullYear(), m: new Date().getMonth(), sel: null, hidden: {}, catalog: [], labels: {}, colors: {} };
const CAL_COLORS = ["#e88f6a", "#7aa8e8", "#7ac78f", "#c58ff0", "#e8bd5f", "#e87aa8"];
const calIndex = (cid) => {
  if (!cid || cid === "local") return -1;
  const i = CAL.catalog.findIndex((c) => c.id === cid);
  return i < 0 ? -1 : i;
};
const calName = (cid) => {
  if (!cid || cid === "local") return "로컬";
  if (CAL.labels[cid]) return CAL.labels[cid];
  const i = CAL.catalog.findIndex((c) => c.id === cid);
  if (i >= 0) return CAL.catalog[i].name || "캘린더";
  return "@" in cid ? cid.split("@")[0].slice(0, 12) + "…" : cid;
};
// 일정이 해당 날짜에 걸쳐 있는지(기간 일정 포함). 날짜는 YYYY-MM-DD 문자열 비교.
const coversDate = (e, ds) => {
  const s = (e.start_at || "").slice(0, 10);
  if (!s) return false;
  let en = (e.end_at || e.start_at || "").slice(0, 10) || s;
  // 구글 종일(all-day) 일정은 종료일이 배타적(다음날) → 하루 앞으로 보정
  if (e.is_all_day && en > s) {
    const d = new Date(en + "T00:00"); d.setDate(d.getDate() - 1);
    en = `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
  }
  return s <= ds && ds <= (en < s ? s : en);
};
// datetime-local 입력용 변환 및 +1시간 계산
const toInput = (iso) => (iso && iso.includes("T")) ? iso.replace(" ", "T").slice(0, 16) : "";
const addHour = (s) => {
  if (!s || s.length < 16) return "";
  const d = new Date(s);
  if (isNaN(d.getTime())) return "";
  d.setHours(d.getHours() + 1);
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}T${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
};

export async function viewCalendar() {
  const v = view();
  const y = CAL.y, m = CAL.m;
  const first = new Date(y, m, 1);
  const startDow = first.getDay();
  const daysInMonth = new Date(y, m + 1, 0).getDate();
  const from = `${y}-${pad2(m + 1)}-01`;
  const to = `${y}-${pad2(m + 1)}-${pad2(daysInMonth)}`;
  const d = await api(`/calendar/events?from=${from}&to=${to}T23:59`);
  const kd = await api("/calendar/key-dates");
  const cat = await api("/calendar/calendars").catch(() => ({ catalog: [] }));
  CAL.catalog = (cat.catalog && cat.catalog.length) ? cat.catalog : (cat.discovered || []);
  CAL.labels = {};
  CAL.catalog.forEach((c) => { CAL.labels[c.id] = c.name || "캘린더"; });
  const evs = d.events.filter((e) => !CAL.hidden[e.calendar_id]), kds = kd.key_dates;
  // 매일 성장 바: /progress/daily의 total(만근 합=1.0). 1.0 → 캘린더 셀 높이의 절반.
  const growth = {};
  try {
    const gd = await api(`/progress/daily?from=${from}&to=${to}`);
    (gd.days || []).forEach((day) => { growth[day.date] = day.total; });
  } catch { /* 성장 API 실패 시 바만 생략 */ }
  const td = today();
  const sel = CAL.sel || td;
  // 구글 연결 문제 배너 — 캘린더 이름이 ID로 보이는 원인 안내(2026-12-16).
  const calErr = cat.error
    ? `<div class="card" style="background:#fdecea;border-left:4px solid #e05c5c;padding:10px 14px;margin:8px 0">
        ⚠️ <b>구글 캘린더 연결 문제</b> — ${esc(cat.error)}<br>
        <small>캘린더 이름이 ID로 표시될 수 있습니다. 구글 재연결 후 "🔄 구글 동기화"를 누르세요.
        이름이 여전히 ID면 <code>data/secrets/google_calendar.json</code>의
        <code>calendar_labels</code> 키가 <code>calendar_ids.main</code>의 ID와
        <b>정확히 동일한지</b> 확인하세요.</small><br>
      <a href="/api/v1/calendar/oauth/start" target="_blank" rel="noopener" style="display:inline-block;margin-top:6px;padding:5px 12px;background:#d9534f;color:#fff;border-radius:8px;text-decoration:none;font-size:13px;font-weight:600">🔄 구글 재연결(새 창)</a>
      </div>`
    : "";

  const cells = [];
  for (let i = 0; i < startDow; i++) {
    const dt = new Date(y, m, i - startDow + 1);
    cells.push(cellHTML(dt, true, evs, kds, td, sel, growth));
  }
  for (let day = 1; day <= daysInMonth; day++) {
    cells.push(cellHTML(new Date(y, m, day), false, evs, kds, td, sel, growth));
  }
  while (cells.length % 7 !== 0) {
    const dt = new Date(y, m, daysInMonth + (cells.length - startDow - daysInMonth) + 1);
    cells.push(cellHTML(dt, true, evs, kds, td, sel, growth));
  }

  // 선택한 날짜의 일정(오른쪽 패널)
  const dayEvs = evs.filter((e) => coversDate(e, sel));
  const dayKds = kds.filter((k) => k.date === sel || (k.recurring && (k.date || "").slice(5) === sel.slice(5)));
  const sp = sel.split("-");
  const dowName = ["일", "월", "화", "수", "목", "금", "토"][new Date(sel + "T00:00").getDay()];
  const dayRows = dayEvs.map((e) => `<li data-ev="${esc(e.id)}" style="cursor:pointer">
      <b>${esc((e.start_at || "").slice(11, 16) || "종일")}</b> ${esc(e.summary || "(제목없음)")}
      <span class="tag">${esc(calName(e.calendar_id))}</span>
      ${e.location ? `<span class="tag">· ${esc(e.location)}</span>` : ""}
      ${(e.attachments && e.attachments.length) ? `📎${e.attachments.length}` : ""}
    </li>`).join("") || `<li class="muted">일정 없음</li>`;
  const dayKdRows = dayKds.map((k) => `<li>🎉 <b>${esc(k.label)}</b> <span class="tag">${esc(k.dday || "")}</span></li>`).join("");
  const krows = kds.map((k) => `<li>${esc(k.date)} <b>${esc(k.label)}</b> <span class="tag">${esc(k.dday || "")}</span>${k.recurring ? ' <span class="tag">매년</span>' : ""} <button class="ghost" data-kddel="${k.id}">x</button></li>`).join("") || `<li class="muted">없음</li>`;

  v.innerHTML = `
    <div class="cal-bar">
      <button class="sw" id="calPrev">‹</button>
      <div class="m">${y}년 ${m + 1}월</div>
      <button class="sw" id="calNext">›</button>
      <button class="ghost" id="calToday">오늘</button>
      <button class="ghost" id="calSync" title="구글 캘린더 + 일기를 다시 맞춥니다">🔄 구글 동기화</button>
      <span class="muted">날짜를 클릭하면 그 날의 일정이 표시됩니다.</span>
    </div>
    <div class="cal-legend">${CAL.catalog.map((c, i) => {
      const on = !CAL.hidden[c.id];
      const col = CAL_COLORS[i % CAL_COLORS.length];
      const inkStyle = on ? `color:${col};background:${col}1f;border-color:${col}` : "";
      return `<span class="chip ${on ? "on" : "off"}" data-cat="${esc(c.id)}" style="${inkStyle}"><span class="dot" style="background:${col}"></span>${esc(c.name || "캘린더")}</span>`;
    }).join("")}</div>
    ${calErr}
    <div class="cal-side">
      <div>
        <div class="cal-week">${["일", "월", "화", "수", "목", "금", "토"].map((w, i) => `<div class="${i === 0 ? "sun" : i === 6 ? "sat" : ""}">${w}</div>`).join("")}</div>
        <div class="cal-grid">${cells.join("")}</div>
      </div>
      <div>
        <div class="card" style="margin-bottom:16px">
          <div class="row" style="justify-content:space-between">
            <h3 style="margin:0">${parseInt(sp[1])}월 ${parseInt(sp[2])}일 (${dowName})</h3>
            <button class="primary" id="calAddBtn">+ 일정</button>
          </div>
          <ul style="margin-top:10px">${dayRows}</ul>
          ${dayKdRows ? `<ul>${dayKdRows}</ul>` : ""}
        </div>
        <div class="card">
          <h3>기념일 · D-Day</h3>
          <ul>${krows}</ul>
          <div class="row" style="margin-top:10px">
            <input class="grow" id="kdLabel" placeholder="기념일 이름" />
            <input id="kdY" inputmode="numeric" placeholder="년" maxlength="4" style="flex:0 0 72px;text-align:center" />
            <input id="kdM" inputmode="numeric" placeholder="월" maxlength="2" style="flex:0 0 52px;text-align:center" />
            <input id="kdD" inputmode="numeric" placeholder="일" maxlength="2" style="flex:0 0 52px;text-align:center" />
            <label class="muted" style="display:flex;align-items:center;gap:4px"><input type="checkbox" id="kdRecurring" checked /> 매년</label>
            <button class="ghost" id="kdAdd">추가</button>
          </div>
        </div>
      </div>
    </div>`;

  v.querySelector("#calPrev").onclick = () => { CAL.m--; if (CAL.m < 0) { CAL.m = 11; CAL.y--; } viewCalendar(); };
  v.querySelector("#calNext").onclick = () => { CAL.m++; if (CAL.m > 11) { CAL.m = 0; CAL.y++; } viewCalendar(); };
  v.querySelector("#calToday").onclick = () => { const n = new Date(); CAL.y = n.getFullYear(); CAL.m = n.getMonth(); CAL.sel = td; viewCalendar(); };
  v.querySelector("#calSync").onclick = async (ev) => {
    const b = ev.currentTarget; b.disabled = true; const old = b.textContent; b.textContent = "동기화 중…";
    try {
      const r = await api("/calendar/sync?calendar=main&full=true", { method: "POST" });
      const d = r.diary || {};
      const extra = (d.kid_mirrored != null) ? ` · 일기(등록 ${(d.kid_mirrored || 0) + (d.parent_mirrored || 0)}, 반영 ${(d.kid_edited || 0) + (d.parent_edited || 0)})` : "";
      const cl = r.cleanup || {};
      const cln = (cl.calendar || 0) + (cl.kid || 0) + (cl.parents || 0) + (cl.dead_rows || 0) + (cl.stray_files || 0);
      b.textContent = `완료(${r.upserted})${extra}${cln ? ` · 정리 ${cln}` : ""}`;
    } catch (e) { b.textContent = "실패"; alert("동기화 실패: " + (e.message || e)); }
    setTimeout(() => { b.textContent = old; b.disabled = false; viewCalendar(); }, 1500);
  };
  v.querySelector("#calAddBtn").onclick = () => openEventDialog(sel);
  v.querySelectorAll("[data-cat]").forEach((ch) => ch.onclick = () => {
    const id = ch.dataset.cat;
    if (CAL.hidden[id]) delete CAL.hidden[id]; else CAL.hidden[id] = true;
    viewCalendar();
  });
  v.querySelectorAll("[data-date]").forEach((c) => c.onclick = (e) => {
    if (e.target.closest("[data-ev]")) return;
    CAL.sel = c.dataset.date; viewCalendar();
  });
  v.querySelectorAll("[data-ev]").forEach((b) => b.onclick = (e) => { e.stopPropagation(); openEventDetail(b.dataset.ev); });
  v.querySelector("#kdAdd").onclick = async () => {
    const label = $("#kdLabel").value.trim();
    const y = $("#kdY").value, m = $("#kdM").value, dd = $("#kdD").value;
    if (!label) return alert("기념일 이름을 입력하세요");
    if (!y || !m || !dd) return alert("연/월/일을 모두 입력하세요");
    const dateVal = `${y.padStart(4, "0")}-${m.padStart(2, "0")}-${dd.padStart(2, "0")}`;
    await post("/calendar/key-dates", { label, date: dateVal, recurring: $("#kdRecurring").checked });
    viewCalendar();
  };
  // 연/월/일 자동 이동(4자리 채우면 월로, 2자리 채우면 일로)
  [["#kdY", 4, "#kdM"], ["#kdM", 2, "#kdD"], ["#kdD", 2, null]].forEach(([sel, mx, nxt]) => {
    const inp = v.querySelector(sel); if (!inp) return;
    inp.oninput = () => {
      inp.value = inp.value.replace(/[^0-9]/g, "").slice(0, mx);
      if (nxt && inp.value.length === mx) v.querySelector(nxt).focus();
    };
  });
  v.querySelectorAll("[data-kddel]").forEach((b) => b.onclick = async () => {
    await api(`/calendar/key-dates/${b.dataset.kddel}`, { method: "DELETE" }); viewCalendar();
  });
}

// 모바일(≤600px): 칸의 제목 칩 대신 점 뱃지 — 상세는 하단 패널이 표시(2026-12-17 사용자 보고).
const NARROW_MQ = matchMedia("(max-width:600px)");
const dotColor = (cid) => {
  const ci = calIndex(cid);
  return ci >= 0 ? CAL_COLORS[ci % CAL_COLORS.length] : "#8899aa";
};

function cellHTML(dt, out, evs, kds, td, sel, growth) {
  const ds = `${dt.getFullYear()}-${pad2(dt.getMonth() + 1)}-${pad2(dt.getDate())}`;
  const dow = dt.getDay();
  const dayEvs = evs.filter((e) => coversDate(e, ds));
  const dayKds = kds.filter((k) => k.date === ds || (k.recurring && (k.date || "").slice(5) === ds.slice(5)));
  const narrow = NARROW_MQ.matches;
  const evHtml = narrow
    ? (dayEvs.length ? `<div class="evdots">${dayEvs.slice(0, 4).map((e) => `<span class="cal-dot" style="background:${dotColor(e.calendar_id)}" title="${esc(e.summary || "(제목없음)")}${(e.attachments && e.attachments.length) ? " 📎" : ""}"></span>`).join("")}${dayEvs.length > 4 ? `<span class="more">+${dayEvs.length - 4}</span>` : ""}</div>` : "")
    : dayEvs.slice(0, 3).map((e) => {
        const ci = calIndex(e.calendar_id);
        return `<div class="ev" data-ev="${esc(e.id)}" data-cal="${ci}" title="${esc(e.summary)}">${(e.attachments && e.attachments.length) ? "📎" : ""}${esc(e.summary || "(제목없음)")}</div>`;
      }).join("");
  const kdHtml = narrow
    ? (dayKds.length ? `<div class="evdots"><span class="more" title="${esc(dayKds.map((k) => k.label).join(", "))}">🎉${dayKds.length > 1 ? dayKds.length : ""}</span></div>` : "")
    : dayKds.map((k) => `<div class="ev kd">🎉 ${esc(k.label)} <span class="tag">${esc(k.dday || "")}</span></div>`).join("");
  const more = (!narrow && dayEvs.length > 3) ? `<div class="tag">+${dayEvs.length - 3}</div>` : "";
  const g = growth ? growth[ds] : null;
  const gHtml = (g != null && g > 0)
    ? `<div class="growth-bar" style="height:${Math.min(g, 1) * 50}%" title="매일 성장 ${g} (1.0 = 만근)"></div>` : "";
  const cls = ["cal-cell", out ? "out" : "", ds === td ? "today" : "", ds === sel ? "sel" : ""].filter(Boolean).join(" ");
  const col = dow === 0 ? "color:#c0392b" : dow === 6 ? "color:#2b6cb0" : "";
  return `<div class="${cls}" data-date="${ds}"><div class="dnum" style="${col}">${dt.getDate()}</div>${kdHtml}${evHtml}${more}${gHtml}</div>`;
}

function openEventDialog(dateStr) {
  const dlg = el(`<dialog><div class="body">
    <div class="row" style="justify-content:space-between;align-items:center"><h3 style="margin:0">일정 추가</h3><button class="ghost" id="evX" title="닫기" style="padding:4px 10px">✕</button></div>
    <div class="row"><input class="grow" id="evTitle" placeholder="제목" /></div>
    <div class="row" style="margin-top:8px">
      <select id="evCal" style="flex:0 0 150px;padding:10px 12px;border:1px solid var(--line);border-radius:12px;background:#fff">
        ${(CAL.catalog || []).map((c, i) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join("")}
      </select>
      <input type="datetime-local" id="evStart" step="300" value="${dateStr}T09:00" style="flex:1 1 200px" />
      <input type="datetime-local" id="evEnd" step="300" value="${dateStr}T10:00" style="flex:1 1 200px" />
    </div>
    <div class="row" style="margin-top:8px"><input class="grow" id="evLoc" placeholder="장소(선택)" /></div>
    <textarea id="evDesc" placeholder="메모(선택)" style="margin-top:8px"></textarea>
    <div class="muted" style="margin-top:8px">파일 첨부(일정 저장 후 자동 업로드)</div>
    <input type="file" id="evFiles" multiple style="margin-top:4px" />
    <div id="evProg" class="muted" style="margin-top:6px;display:none"></div>
    <div class="row" style="margin-top:12px;justify-content:flex-end">
      <button class="primary" id="evSave">저장</button>
      <button class="ghost" id="evCancel">취소</button>
    </div>
  </div></dialog>`);
  document.body.appendChild(dlg);
  dlg.showModal();
  const start = dlg.querySelector("#evStart"), end = dlg.querySelector("#evEnd");
  let endTouched = false;
  end.oninput = () => { endTouched = true; };
  start.oninput = () => { if (!endTouched) end.value = addHour(start.value); };
  dlg.querySelector("#evCancel").onclick = () => dlg.remove();
  dlg.querySelector("#evX").onclick = () => dlg.remove();   // 우상단 ✕ = 취소와 동일
  dlg.querySelector("#evSave").onclick = async () => {
    const summary = dlg.querySelector("#evTitle").value.trim();
    if (!summary) return alert("제목을 입력하세요");
    const r = await post("/calendar/events", {
      summary, start_at: start.value, end_at: end.value || null,
      calendar_id: dlg.querySelector("#evCal").value || undefined,
      location: dlg.querySelector("#evLoc").value, description: dlg.querySelector("#evDesc").value,
    });
    const files = dlg.querySelector("#evFiles").files;
    const prog = dlg.querySelector("#evProg");
    if (files && files.length) {
      prog.style.display = "block"; prog.textContent = "업로드 중… 0%";
      await upload(`/calendar/events/${r.id}/attachments`, files, (p) => { prog.textContent = `업로드 중… ${p}%`; });
      prog.style.display = "none";
    }
    dlg.remove(); viewCalendar();
    if (r && r.google_error) alert("구글 캘린더에는 저장되지 않았습니다:\n" + r.google_error + "\n(로컬에는 저장됨)");
  };
}

async function openEventDetail(id) {
  const e = await api(`/calendar/events/${id}`);
  const atts = (e.attachments || []).map((a) => `<div class="att"><a href="${API}/calendar/attachments/${a.id}" target="_blank">📎 ${esc(a.file_name)}</a><button class="ghost" data-adel="${a.id}">삭제</button></div>`).join("") || `<div class="muted">첨부 없음</div>`;
  const dlg = el(`<dialog><div class="body">
    <div class="row" style="justify-content:space-between;align-items:center"><h3 style="margin:0">일정 수정</h3><button class="ghost" id="edX" title="닫기" style="padding:4px 10px">✕</button></div>
    <div class="row"><input class="grow" id="edTitle" placeholder="제목" value="${esc(e.summary || "")}" /></div>
    <div class="row" style="margin-top:8px">
      <input type="datetime-local" id="edStart" step="300" value="${toInput(e.start_at)}" style="flex:1 1 200px" />
      <input type="datetime-local" id="edEnd" step="300" value="${toInput(e.end_at)}" style="flex:1 1 200px" />
    </div>
    <div class="row" style="margin-top:8px"><input class="grow" id="edLoc" placeholder="장소(선택)" value="${esc(e.location || "")}" /></div>
    <textarea id="edDesc" placeholder="메모(선택)" style="margin-top:8px">${esc(e.description || "")}</textarea>
    <div class="row" style="margin-top:10px;justify-content:flex-end">
      <button class="ghost" id="evDel" style="color:var(--warn)">일정 삭제</button>
      <button class="primary" id="edSave">저장</button>
      <button class="ghost" id="edCancel">닫기</button>
    </div>
    <h3 style="margin-top:16px">첨부 파일</h3>${atts}
    <input type="file" id="detFiles" multiple style="margin-top:8px" />
    <div id="detProg" class="muted" style="margin-top:6px;display:none"></div>
    <div class="row" style="margin-top:8px;justify-content:flex-end">
      <button class="ghost" id="detUp">첨부 추가</button>
    </div>
  </div></dialog>`);
  document.body.appendChild(dlg);
  dlg.showModal();
  const st = dlg.querySelector("#edStart"), en = dlg.querySelector("#edEnd");
  st.oninput = () => { if (en.value && en.value < st.value) en.value = addHour(st.value); };
  dlg.querySelector("#edCancel").onclick = () => { dlg.remove(); viewCalendar(); };
  dlg.querySelector("#edX").onclick = () => { dlg.remove(); viewCalendar(); };   // 우상단 ✕ = 닫기와 동일
  dlg.querySelector("#edSave").onclick = async () => {
    const r = await patch(`/calendar/events/${id}`, {
      summary: dlg.querySelector("#edTitle").value.trim(),
      start_at: st.value, end_at: en.value || null,
      location: dlg.querySelector("#edLoc").value, description: dlg.querySelector("#edDesc").value,
    });
    dlg.remove(); viewCalendar();
    if (r && r.google_error) alert("구글 수정 반영 실패:\n" + r.google_error + "\n(로컬에는 반영됨)");
  };
  dlg.querySelector("#detUp").onclick = async () => {
    const files = dlg.querySelector("#detFiles").files;
    const prog = dlg.querySelector("#detProg");
    if (files && files.length) {
      prog.style.display = "block"; prog.textContent = "업로드 중… 0%";
      await upload(`/calendar/events/${id}/attachments`, files, (p) => { prog.textContent = `업로드 중… ${p}%`; });
      prog.style.display = "none";
      dlg.remove(); openEventDetail(id);
    }
  };
  dlg.querySelectorAll("[data-adel]").forEach((b) => b.onclick = async () => {
    // data- 속성명은 파싱 시 소문자화된다(data-aDel → data-adel) → dataset.adel로 읽어야 한다.
    await api(`/calendar/attachments/${b.dataset.adel}`, { method: "DELETE" }); dlg.remove(); openEventDetail(id);
  });
  dlg.querySelector("#evDel").onclick = async () => {
    if (confirm("이 일정을 삭제할까요?")) { await api(`/calendar/events/${id}`, { method: "DELETE" }); dlg.remove(); viewCalendar(); }
  };
}
