// MyFamilyPortal SPA 진입점 — 해시 라우팅 + 탭 렌더링.
// (구 app.js 분할 — 원본 백업: app.js.bak. 모듈 파일은 ./js/ 참고)
import { $, el, esc, view, api, API } from "./core.js";
import { viewHome } from "./home.js";
import { viewCalendar } from "./calendar.js";
import { viewKid } from "./kid.js";
import { viewParents } from "./parents.js";
import { viewProgress } from "./progress.js";
import { viewEnglish } from "./english.js";
import { viewBoard } from "./board.js";
import { viewNotes } from "./notes.js";
import { viewSearch } from "./search.js";
import { viewAlbum } from "./album.js";
import { viewTrips } from "./trips.js";
import { viewSettings } from "./settings.js";

const TABS = [
  ["home", "홈"], ["calendar", "캘린더"], ["kid", "아이 일기"], ["parents", "부모 일기"],
  ["progress", "성장"], ["english", "영어"], ["board", "게시판"], ["notes", "노트"],
  ["search", "검색"], ["album", "앨범"], ["trips", "여행"], ["settings", "⚙️"],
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

const ROUTES = { home: viewHome, calendar: viewCalendar, kid: viewKid, parents: viewParents, progress: viewProgress, english: viewEnglish, board: viewBoard, notes: viewNotes, search: viewSearch, album: viewAlbum, trips: viewTrips, settings: viewSettings };
async function route() {
  renderTabs();
  const key = (location.hash.slice(1) || new URLSearchParams(location.search).get("view") || "home").split("?")[0];
  const fn = ROUTES[key] || viewHome;
  view().innerHTML = `<div class="muted">불러오는 중…</div>`;
  try { await fn(); } catch (e) { view().innerHTML = `<div class="card" style="color:var(--warn)">오류: ${esc(e.message)}</div>`; }
  if (key !== "board" && window._sse) { window._sse.close(); window._sse = null; }
}
window.addEventListener("hashchange", route);
// 헤더 로고(🏠 MyFamilyPortal) 클릭 → 홈. 이미 홈이면 재렌더(새로고침 효과).
const brand = $("#brand");
if (brand) brand.onclick = () => {
  if ((location.hash.slice(1) || "home") === "home") route();

  else location.hash = "home";
};
// 모바일 브레이크포인트(≤600px) 경계를 넘으면 현재 뷰 재렌더 — 점 뱃지·컬럼 적층 등이 폭에 의존
matchMedia("(max-width:600px)").addEventListener("change", () => route());
route();
// 앰비언트 모드(?ambient=1) — 라즈베리파이 홈스크린용. 아이 일기 + 여행 사진을 순환 표시.
// 간격은 설정 home.ambient_minutes(기본 5분), 테스트용 ?sec=N(초) 오버라이드.
(async () => {
  const q = new URLSearchParams(location.search);
  if (!q.has("ambient")) return;
  const box = $("#ambient"); if (!box) return;
  try {
    const d = await api("/home/ambient");
    const secs = Number(q.get("sec")) || 300;
    const list = d.photos || [];
    if (!list.length) return;
    let i = 0;
    const show = () => {
      const p = list[i % list.length]; i++;
      $("#ambientImg").src = p.kind === "trip" ? `${API}/trips/photos/${p.id}` : `${API}/diary-kid/media/${p.id}`;
      const kd = (d.key_dates || []).find((k) => k.dday && k.dday.startsWith("D-"));
      $("#ambientDday").textContent = kd ? `${kd.label} ${kd.dday}` : "";
    };
    box.style.display = "flex";
    show();
    setInterval(show, secs * 1000);
  } catch { /* 앰비언트 실패는 본 화면을 막지 않는다 */ }
})();
