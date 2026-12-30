// ── 모듈 13 작품(아이의 작품 게시판) ───────────────────────
import { API, $, api, del, el, esc, post, view } from "./core.js";

const _st = { cat: null, page: 1, size: 12, view: "grid2", openId: null };
const isMobile = () => window.matchMedia("(max-width: 600px)").matches;

const kindIcon = (k) => (k === "video" ? "🎬" : k === "audio" ? "🎵" : "🖼");
const thumbHtml = (a) => {
  const m = a.media.find((x) => x.kind === "photo") || a.media[0];
  if (!m) return `<div class="muted" style="padding:18px;text-align:center">📄 첨부 없음</div>`;
  if (m.kind === "photo")
    return `<img src="${API}/artworks/media/${m.id}" style="width:100%;display:block" loading="lazy" />`;
  if (m.kind === "video")
    return `<video src="${API}/artworks/media/${m.id}" controls style="width:100%;display:block" preload="metadata"></video>`;
  if (m.kind === "audio")
    return `<div style="padding:14px"><audio src="${API}/artworks/media/${m.id}" controls style="width:100%"></audio></div>`;
  return `<div style="padding:18px;text-align:center;font-size:28px">${kindIcon(m.kind)}</div>`;
};
const mediaHtml = (a) => a.media.map((m) => {
  const url = `${API}/artworks/media/${m.id}`;
  if (m.kind === "photo") return `<img src="${url}" style="width:100%;border-radius:8px;margin:6px 0" />`;
  if (m.kind === "video") return `<video src="${url}" controls style="width:100%;border-radius:8px;margin:6px 0"></video>`;
  return `<audio src="${url}" controls style="width:100%;margin:6px 0"></audio>`;
}).join("");
const pagerHtml = (total) => {
  const pages = Math.max(1, Math.ceil(total / _st.size));
  const nums = [];
  for (let p = 1; p <= pages; p++) nums.push(p);
  const btn = (label, p, dis = "") =>
    `<button class="ghost" data-page="${p}" ${dis} style="${p === _st.page ? "font-weight:700;text-decoration:underline" : ""}">${label}</button>`;
  return `<div class="row" style="gap:6px;align-items:center;flex-wrap:wrap">
    ${btn("‹ 이전", _st.page - 1, _st.page <= 1 ? "disabled" : "")}
    ${nums.map((p) => btn(String(p), p)).join("")}
    ${btn("다음 ›", _st.page + 1, _st.page >= pages ? "disabled" : "")}
    <span class="muted">총 ${total}개 · 페이지당 ${_st.size}개 · ${_st.page}/${pages}페이지</span></div>`;
};
const bindPager = () => {
  document.querySelectorAll("[data-page]").forEach((b) => b.onclick = () => {
    _st.page = Math.max(1, parseInt(b.dataset.page, 10) || 1);
    renderArtworks();
  });
};

export async function viewArtworks() {
  const v = view();
  v.innerHTML = `<div class="muted">불러오는 중…</div>`;
  const [cats, st] = await Promise.all([api("/artworks/categories"), api("/settings").catch(() => ({}))]);
  _st.size = st.artworks_page_size || 12;
  _st.view = st.artworks_view_mode || "grid2";
  if (isMobile() && (_st.view === "grid2" || _st.view === "grid4")) _st.view = "grid1";
  if (_st.cat == null && cats.categories.length) _st.cat = cats.categories[0].id;
  renderArtworks(cats.categories);
}

async function renderArtworks(cats) {
  const v = view();
  const d = await api(`/artworks?${_st.cat ? `category_id=${_st.cat}&` : ""}page=${_st.page}&size=${_st.size}`);
  const viewOpts = isMobile()
    ? [["grid1", "1열 미리보기"], ["list", "제목 나열형"]]
    : [["grid1", "1열 미리보기"], ["grid2", "2열 미리보기"], ["grid4", "4열 미리보기"], ["list", "제목 나열형"]];
  const gridCols = _st.view === "grid1" ? 1 : _st.view === "grid4" ? 4 : 2;
  let body = "";
  if (_st.view === "list") {
    body = d.items.map((a) => `
      <div class="card" style="margin-bottom:10px">
        <div class="row" data-open="${a.id}" style="cursor:pointer;align-items:center">
          <div style="width:64px;flex:none;overflow:hidden;border-radius:8px">${thumbHtml(a)}</div>
          <div style="flex:1"><b>${esc(a.title)}</b>
            <div class="muted">${esc(a.author || "")} ${esc((a.created_at || "").slice(0, 10))} · 첨부 ${a.media.length}개</div></div>
          <span class="muted">${_st.openId === a.id ? "▲" : "▼"}</span>
        </div>
        ${_st.openId === a.id ? `<div style="margin-top:10px">${esc(a.body || "")}${mediaHtml(a)}</div>` : ""}
      </div>`).join("") || `<div class="card muted">작품이 없습니다. 첫 작품을 올려보세요!</div>`;
  } else {
    body = `<div style="display:grid;grid-template-columns:repeat(${gridCols},1fr);gap:12px">
      ${d.items.map((a) => `
        <div class="card" style="margin:0;overflow:hidden">
          <div>${thumbHtml(a)}</div>
          <div style="padding:10px"><b>${esc(a.title)}</b>
            <div class="muted">${esc(a.author || "")} ${esc((a.created_at || "").slice(0, 10))} · 첨부 ${a.media.length}개</div>
            <div class="row" style="margin-top:8px">
              <button class="ghost" data-edit="${a.id}">✏️ 수정</button>
              <button class="ghost" data-del="${a.id}" style="color:var(--warn)">삭제</button>
            </div></div>
        </div>`).join("") || `<div class="muted">작품이 없습니다. 첫 작품을 올려보세요!</div>`}
      </div>`;
  }
  v.innerHTML = `
    <div class="card" style="margin-bottom:12px">
      <h3 style="margin:0">🎨 작품</h3>
      <div class="row" style="margin-top:10px;flex-wrap:wrap">${cats.map((c) => {
        const sel = c.id === _st.cat;
        return `<button data-cat="${c.id}" style="padding:8px 16px;border-radius:999px;border:1.5px solid ${sel ? "var(--accent)" : "var(--line)"};background:${sel ? "var(--accent)" : "var(--card2,#f4f8fb)"};color:${sel ? "#fff" : "inherit"};font-weight:${sel ? "700" : "400"};box-shadow:${sel ? "0 2px 8px rgba(77,166,232,.45)" : "none"}">${esc(c.name)}${sel ? " ✓" : ""}</button>`;
      }).join("")}</div>
      <div class="row" style="margin-top:10px;flex-wrap:wrap;align-items:center">
        ${viewOpts.map(([k, l]) => `<button class="ghost ${_st.view === k ? "active" : ""}" data-view="${k}">${l}</button>`).join("")}
        <button class="primary" id="awNew">＋ 새 작품</button>
      </div>
      <div id="awForm" style="display:none;margin-top:12px"></div>
    </div>
    ${pagerHtml(d.total)}
    <div style="margin:12px 0">${body}</div>
    ${d.total > _st.size ? `<div class="row"><button class="ghost" id="awNext">다음 페이지 ›</button></div>` : ""}`;
  bindPager();
  v.querySelectorAll("[data-cat]").forEach((b) => b.onclick = () => { _st.cat = parseInt(b.dataset.cat, 10); _st.page = 1; _st.openId = null; renderArtworks(cats); });
  v.querySelectorAll("[data-view]").forEach((b) => b.onclick = async () => {
    _st.view = b.dataset.view;
    _st.page = 1;
    try { await api("/settings", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ artworks_view_mode: _st.view }) }); } catch (e) { /* 표시만 변경 */ }
    renderArtworks(cats);
  });
  const next = $("#awNext");
  if (next) next.onclick = () => { _st.page += 1; renderArtworks(cats); };
  v.querySelectorAll("[data-open]").forEach((el2) => el2.onclick = () => {
    const id = parseInt(el2.dataset.open, 10);
    _st.openId = _st.openId === id ? null : id;
    renderArtworks(cats);
  });
  v.querySelectorAll("[data-del]").forEach((b) => b.onclick = async () => {
    if (!confirm("이 작품을 삭제할까요? 첨부 파일도 함께 삭제돼요.")) return;
    await del(`/artworks/${b.dataset.del}`);
    renderArtworks(cats);
  });
  v.querySelectorAll("[data-edit]").forEach((b) => b.onclick = () => editArtwork(parseInt(b.dataset.edit, 10), d.items.find((x) => x.id === parseInt(b.dataset.edit, 10)), cats));
  $("#awNew").onclick = () => newArtwork(cats);
}

function formHtml(a, cats) {
  return `<div class="row" style="flex-wrap:wrap">
    <input id="awTitle" placeholder="제목" style="flex:2;min-width:200px" value="${esc(a?.title || "")}" />
    <input id="awAuthor" placeholder="작성자(선택)" style="width:120px" value="${esc(a?.author || "")}" />
    <select id="awCat">${cats.map((c) => `<option value="${c.id}" ${c.id === (a?.category_id ?? _st.cat) ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select>
  </div>
  <textarea id="awBody" placeholder="내용 (선택)" rows="4" style="width:100%;margin-top:8px">${esc(a?.body || "")}</textarea>
  <div class="row" style="margin-top:8px;flex-wrap:wrap">
    <input type="file" id="awFiles" multiple accept="image/*,video/*,audio/*" />
    <button class="primary" id="awSave">${a ? "수정 저장" : "올리기"}</button>
    <button class="ghost" id="awCancel">취소</button>
  </div>`;
}

async function newArtwork(cats) {
  const f = $("#awForm"); f.style.display = "block";
  f.innerHTML = formHtml(null, cats);
  $("#awCancel").onclick = () => { f.style.display = "none"; };
  $("#awSave").onclick = async (ev) => {
    const b = ev.currentTarget; b.disabled = true; b.textContent = "올리는 중…";
    const fd = new FormData();
    fd.append("title", $("#awTitle").value);
    fd.append("body", $("#awBody").value);
    fd.append("author", $("#awAuthor").value);
    fd.append("category_id", $("#awCat").value);
    for (const file of $("#awFiles").files) fd.append("media", file);
    try {
      await api("/artworks", { method: "POST", body: fd });
      renderArtworks(cats);
    } catch (e) { alert("작품 등록 실패: " + (e.message || e)); b.disabled = false; b.textContent = "올리기"; }
  };
}

function editArtwork(id, a, cats) {
  const f = $("#awForm"); f.style.display = "block"; f.scrollIntoView({ behavior: "smooth" });
  f.innerHTML = formHtml(a, cats);
  $("#awCancel").onclick = () => { f.style.display = "none"; };
  $("#awSave").onclick = async (ev) => {
    const b = ev.currentTarget; b.disabled = true; b.textContent = "저장 중…";
    try {
      await api(`/artworks/${id}`, { method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: $("#awTitle").value, body: $("#awBody").value, author: $("#awAuthor").value, category_id: parseInt($("#awCat").value, 10) }) });
      renderArtworks(cats);
    } catch (e) { alert("수정 실패: " + (e.message || e)); b.disabled = false; b.textContent = "수정 저장"; }
  };
}
