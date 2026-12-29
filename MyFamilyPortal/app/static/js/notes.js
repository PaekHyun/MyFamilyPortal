// ── 모듈 8: 노트 ────────────────────────────────
import { api, el, esc, patch, post, $, view } from "./core.js";

export async function viewNotes() {
  const d = await api("/notes/docs");
  const v = view();
  v.innerHTML = `
    <div class="card" style="margin-bottom:16px">
      <div class="row"><input class="grow" id="ntTitle" placeholder="새 노트 제목"><button class="primary" id="ntAdd">노트 만들기</button></div>
    </div>
    <div id="ntList" class="grid"></div>`;
  $("#ntAdd").onclick = async () => { const r = await post("/notes/docs", { title: $("#ntTitle").value }); openNote(r.id); };
  const list = $("#ntList");
  for (const n of d.docs) {
    const card = el(`<div class="card"><b>${esc(n.title)}</b><div class="muted">${esc((n.body_md || "").slice(0, 80))}</div><button class="ghost" data-open="${n.id}">열기</button></div>`);
    card.querySelector("[data-open]").onclick = () => openNote(n.id);
    list.appendChild(card);
  }
}
async function openNote(id) {
  const n = await api(`/notes/docs/${id}`);
  const dlg = el(`<dialog><div class="body"><h3>${esc(n.title)}</h3>
    <textarea id="ntBody" style="min-height:240px">${esc(n.body_md || "")}</textarea>
    <div class="row" style="margin-top:10px"><button class="primary" id="ntSave">저장</button><button class="ghost" id="ntDel">삭제</button><button class="ghost" id="ntClose">닫기</button></div></div></dialog>`);
  document.body.appendChild(dlg); dlg.showModal();
  $("#ntSave", dlg).onclick = async () => { await patch(`/notes/docs/${id}`, { title: n.title, body_md: $("#ntBody", dlg).value }); dlg.close(); viewNotes(); };
  $("#ntDel", dlg).onclick = async () => { await api(`/notes/docs/${id}`, { method: "DELETE" }); dlg.close(); viewNotes(); };
  $("#ntClose", dlg).onclick = () => { dlg.close(); viewNotes(); };
}
