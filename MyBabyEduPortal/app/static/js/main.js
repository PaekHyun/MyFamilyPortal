// MyBabyEduPortal SPA 진입점 — 홈은 캘린더 화면.
import { $, el, esc, view, api, API } from "./core.js";
import { viewCalendar } from "./calendar.js";
import { viewProgress } from "./progress.js";
import { viewEnglish } from "./english.js";
import { viewSettings } from "./settings.js";

const TABS = [
  ["home", "홈"], ["progress", "성장"], ["english", "영어"], ["settings", "⚙️"],
];

function renderTabs() {
  const cur = location.hash.slice(1) || "home";
  const nav = $("#tabs");
  nav.innerHTML = "";
  for (const [key, label] of TABS) {
    const b = el(`<button class="${key === cur ? "active" : ""}">${label}</button>`);
    b.onclick = () => { location.hash = key; };
    nav.appendChild(b);
  }
}

const ROUTES = { home: viewCalendar, calendar: viewCalendar, progress: viewProgress, english: viewEnglish, settings: viewSettings };
async function route() {
  renderTabs();
  const key = (location.hash.slice(1) || new URLSearchParams(location.search).get("view") || "home").split("?")[0];
  const fn = ROUTES[key] || viewCalendar;
  view().innerHTML = `<div class="muted">불러오는 중…</div>`;
  try { await fn(); } catch (e) { view().innerHTML = `<div class="card" style="color:var(--warn)">오류: ${esc(e.message)}</div>`; }
}
window.addEventListener("hashchange", route);
route();
