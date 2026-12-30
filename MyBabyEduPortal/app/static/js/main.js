// MyBabyEduPortal SPA 진입점 — 홈은 캘린더 화면.
import { $, el, esc, view, api, API } from "./core.js";
import { viewCalendar } from "./calendar.js";
import { viewProgress } from "./progress.js";
import { viewEnglish } from "./english.js";
import { viewSettings } from "./settings.js";
import { viewAlbum } from "./album.js";
import { viewArtworks } from "./artworks.js";
import { viewSearch } from "./search.js";

const TABS = [
  ["home", "🏠 홈"], ["english", "🔤 영어"], ["progress", "📈 성장"], ["artworks", "🎨 작품"], ["album", "📖 앨범"], ["search", "🔍 검색"], ["settings", "⚙️ 설정"],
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

const ROUTES = { home: viewCalendar, calendar: viewCalendar, progress: viewProgress, english: viewEnglish, album: viewAlbum, artworks: viewArtworks, search: viewSearch, settings: viewSettings };
async function route() {
  renderTabs();
  const key = (location.hash.slice(1) || new URLSearchParams(location.search).get("view") || "home").split("?")[0];
  const fn = ROUTES[key] || viewCalendar;
  view().innerHTML = `<div class="muted">불러오는 중…</div>`;
  try { await fn(); } catch (e) { view().innerHTML = `<div class="card" style="color:var(--warn)">오류: ${esc(e.message)}</div>`; }
}
window.addEventListener("hashchange", route);
// 헤더 로고(🏠 My Baby Edu Portal) 클릭 → 홈. 이미 홈이면 재렌더(새로고침 효과).
const brand = $("#brand");
if (brand) brand.onclick = () => {
  if ((location.hash.slice(1) || "home").split("?")[0] === "home") route();
  else location.hash = "home";
};
route();
