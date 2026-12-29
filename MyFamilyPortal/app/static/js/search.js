// ── 모듈 9: 검색 ────────────────────────────────
import { $, api, esc, view } from "./core.js";

export async function viewSearch() {
  const v = view();
  v.innerHTML = `
    <div class="search-hero">
      <input id="sq" placeholder="검색 (한국어 초성 가능: ㅅㅍ)" autofocus />
      <div class="row ssort-row" style="margin-top:10px">
        <select style="width:160px" id="ssort"><option value="relevance">정확도순</option><option value="recent">최신순</option></select>
      </div>
    </div>
    <div id="sr"></div>`;
  const run = async () => {
    const q = $("#sq").value;
    if (!q) { $("#sr").innerHTML = ""; return; }
    const d = await api(`/search?q=${encodeURIComponent(q)}&sort=${$("#ssort").value}`);
    $("#sr").innerHTML = `<div class="muted" style="margin-bottom:10px">총 ${d.total}건</div>` +
      (d.groups.map((g) => `<div class="card" style="margin-bottom:12px"><h3>${esc(g.module)}</h3><ul>${g.items.map((it) => `<li>${esc(it.title || "")} <span class="tag">${esc(it.snippet || "")}</span></li>`).join("")}</ul></div>`).join("") || "<div class='muted'>결과 없음</div>");
  };
  $("#sq").oninput = () => { clearTimeout(window._sd); window._sd = setTimeout(run, 250); };
  $("#ssort").onchange = run;
}
