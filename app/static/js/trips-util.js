// 여행 순수 헬퍼 — 포맷·카테고리·지도 색상·일정/경비 행 렌더 (리팩토링 5단계로 trips.js에서 분리).
import { esc, nl2br } from "./core.js";

const CATS = { sight: ["🎡", "관람"], food: ["🍽", "식사"], stay: ["🏨", "숙소"], transit: ["🚗", "이동"], etc: ["📌", "기타"], manual: ["✏️", "직접 입력"] };
const catOf = (c) => CATS[c] || CATS.etc;

// 화면 상태 — 필터(전체/국내/해외)·검색어·열린 여행(상세). 모듈 재진입 시 유지된다.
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

export { CATS };
export { catOf };
export { MAP_COLORS };
export { mapColor };
export { koDate };
export { fmtRange };
export { won };
export { placeRow };
export { costRow };
export { costBars };
export { baseName };
