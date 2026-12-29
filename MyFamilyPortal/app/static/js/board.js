// ── 모듈 7: 게시판 ──────────────────────────────
import { API, $, _cfg, api, el, esc, lightbox, lhOf, nl2br, patch, post, upload, view } from "./core.js";

// 게시판 글 종류 라벨(post=일반 게시물 / memo=짧은 한 줄 메모 / notice=고정 공지)
const BOARD_KIND = { post: "📝 글", memo: "🗒 메모", notice: "📢 공지", poll: "🗳 투표", checklist: "✅ 체크" };
const boardKind = (k) => BOARD_KIND[k] || k;
const fmtTime = (iso) => (iso || "").replace("T", " ").slice(0, 16);

export async function viewBoard() {
  const d = await api("/board/posts");
  const st = await api("/settings").catch(() => ({}));
  Object.assign(_cfg, st);
  const authors = (st.board_authors && st.board_authors.length) ? st.board_authors : ["엄마", "아빠", "시연"];
  const v = view();
  v.innerHTML = `
    <div class="card" style="margin-bottom:16px">
      <h3>새 글</h3>
      <div class="row">
        <select style="width:110px" id="bdAuthor">${authors.map((a) => `<option>${esc(a)}</option>`).join("")}</select>
        <select style="width:150px" id="bdKind">
          <option value="post">📝 글 (사진·본문 게시물)</option>
          <option value="memo">🗒 메모 (짧은 한 줄)</option>
          <option value="notice">📢 공지 (고정·강조)</option>
        </select>
        <label class="tag"><input type="checkbox" id="bdPin" style="width:auto"> 고정</label>
      </div>
      <textarea id="bdBody" placeholder="내용" style="margin-top:8px"></textarea>
      <div class="row" style="margin-top:8px"><button class="primary" id="bdAdd">올리기</button>
      <input type="file" id="bdImg" accept="image/*" multiple></div>
    </div>
    <div id="bdList" class="grid"></div>`;
  $("#bdAdd").onclick = async () => {
    const r = await post("/board/posts", { author: $("#bdAuthor").value, kind: $("#bdKind").value, body: $("#bdBody").value, pinned: $("#bdPin").checked });
    if ($("#bdImg").files.length) await upload(`/board/posts/${r.id}/media`, $("#bdImg").files);
    viewBoard();
  };
  const list = $("#bdList");
  for (const p of d.posts) {
    const card = el(`<div class="card" style="${p.pinned ? "border-color:var(--accent)" : ""}">
      <div class="row"><span class="pill">${esc(boardKind(p.kind))}</span><b>${esc(p.author)}</b> ${p.pinned ? "📌" : ""}
        <span class="tag" style="margin-left:auto">${esc(fmtTime(p.posted_at))}</span></div>
      <div class="bd-view">
        <div class="bd-text" style="line-height:${lhOf(_cfg.bd_line_height)}">${nl2br(p.body)}</div>
        ${(p.media || []).map((m) => `<img class="thumb" data-src="${API}/board/media/${m.id}" src="${API}/board/media/${m.id}">`).join("")}
      </div>
      <div class="bd-edit" hidden style="margin-top:6px">
        <div class="row">
          <select style="width:150px" data-ekind>
            <option value="post">📝 글</option><option value="memo">🗒 메모</option><option value="notice">📢 공지</option>
          </select>
          <label class="tag"><input type="checkbox" data-epin style="width:auto" ${p.pinned ? "checked" : ""}> 고정</label>
        </div>
        <textarea data-ebody style="margin-top:6px">${esc(p.body)}</textarea>
      </div>
      <div class="row" style="margin-top:6px">
        <button class="ghost" data-edit>수정</button>
        <button class="ghost" data-save hidden>💾 저장</button>
        <button class="ghost" data-cancel hidden>취소</button>
        <button class="ghost" data-pin>${p.pinned ? "고정해제" : "고정"}</button>
        <button class="ghost" data-del>삭제</button>
      </div></div>`);
    const viewEl = card.querySelector(".bd-view"), editEl = card.querySelector(".bd-edit");
    card.querySelector("[data-ekind]").value = p.kind;   // 현재 종류로 시작
    const bEdit = card.querySelector("[data-edit]"), bSave = card.querySelector("[data-save]"), bCancel = card.querySelector("[data-cancel]");
    bEdit.onclick = () => { viewEl.hidden = true; editEl.hidden = false; bEdit.hidden = true; bSave.hidden = false; bCancel.hidden = false; };
    bCancel.onclick = () => { viewEl.hidden = false; editEl.hidden = true; bEdit.hidden = false; bSave.hidden = true; bCancel.hidden = true; };
    bSave.onclick = async () => {
      await patch(`/board/posts/${p.id}`, {
        body: card.querySelector("[data-ebody]").value,
        kind: card.querySelector("[data-ekind]").value,
        pinned: card.querySelector("[data-epin]").checked,
      });
      viewBoard();
    };
    card.querySelectorAll(".bd-view img").forEach((im) => im.onclick = () => lightbox(im.dataset.src));
    card.querySelector("[data-pin]").onclick = async () => { await post(`/board/posts/${p.id}/pin`, { pinned: !p.pinned }); viewBoard(); };
    card.querySelector("[data-del]").onclick = async () => { if (confirm("삭제할까요?")) { await api(`/board/posts/${p.id}`, { method: "DELETE" }); viewBoard(); } };
    list.appendChild(card);
  }
  // SSE 실시간 갱신
  if (window._sse) window._sse.close();
  try {
    const es = new EventSource(`${API}/board/events`);
    es.onmessage = () => viewBoard();
    window._sse = es;
  } catch (e) {}
}
