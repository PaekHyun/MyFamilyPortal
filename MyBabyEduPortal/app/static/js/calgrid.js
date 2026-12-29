// 월 그리드 공용 헬퍼 — 모듈 3(아이 일기)·4(부모 일기) 캘린더형 화면에서 공용.
import { pad2, today } from "./core.js";

const dstr = (dt) => `${dt.getFullYear()}-${pad2(dt.getMonth() + 1)}-${pad2(dt.getDate())}`;
export function buildCells(y, m, sel, inner) {
  const first = new Date(y, m, 1).getDay();
  const dim = new Date(y, m + 1, 0).getDate();
  const cells = [];
  const push = (dt, out) => {
    const ds = dstr(dt);
    const cls = ["cal-cell", out ? "out" : "", ds === today() ? "today" : "", ds === sel ? "sel" : ""].filter(Boolean).join(" ");
    cells.push(`<div class="${cls}" data-date="${ds}"><div class="dnum">${dt.getDate()}</div>${inner(ds)}</div>`);
  };
  for (let i = 0; i < first; i++) push(new Date(y, m, i - first + 1), true);
  for (let d = 1; d <= dim; d++) push(new Date(y, m, d), false);
  const tail = (7 - ((first + dim) % 7)) % 7;
  for (let k = 1; k <= tail; k++) push(new Date(y, m + 1, k), true);
  return cells.join("");
}
export function weekHeader() {
  return ["일", "월", "화", "수", "목", "금", "토"].map((w, i) => `<div class="${i === 0 ? "sun" : i === 6 ? "sat" : ""}">${w}</div>`).join("");
}
export function calBar(prefix, y, m) {
  return `<div class="cal-bar">
    <button class="sw" id="${prefix}Prev">‹</button>
    <div class="m">${y}년 ${m + 1}월</div>
    <button class="sw" id="${prefix}Next">›</button>
    <button class="ghost" id="${prefix}Today">오늘</button></div>`;
}
export function navMonth(prefix, st, render) {
  document.getElementById(prefix + "Prev").onclick = () => { st.m--; if (st.m < 0) { st.m = 11; st.y--; } render(); };
  document.getElementById(prefix + "Next").onclick = () => { st.m++; if (st.m > 11) { st.m = 0; st.y++; } render(); };
  document.getElementById(prefix + "Today").onclick = () => { const n = new Date(); st.y = n.getFullYear(); st.m = n.getMonth(); st.sel = today(); render(); };
}
