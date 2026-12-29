// ── 모듈 4: 부모 일기 ───────────────────────────
import {
  API, $, _cfg, el, esc, lightbox, lhOf, loadCfg, nl2br, pad2, patch, post, today, upload, view,
} from "./core.js";
import { api } from "./core.js";
import { buildCells, calBar, navMonth, weekHeader } from "./calgrid.js";
import { recordDialog, uploadVoice } from "./recorder.js";

let PACAL = { y: new Date().getFullYear(), m: new Date().getMonth() };
export async function viewParents() {
  const v = view();
  const y = PACAL.y, m = PACAL.m, sel = PACAL.sel || today();
  const from = `${y}-${pad2(m + 1)}-01`, to = `${y}-${pad2(m + 1)}-${pad2(new Date(y, m + 1, 0).getDate())}`;
  const d = await api(`/diary-parents/entries?from=${from}&to=${to}`);
  await loadCfg();
  const byDate = {};
  for (const e of d.entries) (byDate[e.diary_date] = byDate[e.diary_date] || []).push(e);
  // 모바일(≤600): 칩 클릭이 수정창을 열지 않음(날짜 선택만) — 수정창은 미리보기 제목에서. 색은 작성자별 구분(설정→부모 일기).
  const narrow = matchMedia("(max-width:600px)").matches;
  const colOf = (a) => {
    const c = a === "엄마" ? (_cfg.parent_color_mom || "") : a === "아빠" ? (_cfg.parent_color_dad || "") : "";
    if (/^#[0-9a-f]{6}$/i.test(c)) return c;
    return a === "엄마" ? "#e88f6a" : a === "아빠" ? "#7aa8e8" : "#8899aa";
  };
  const cells = buildCells(y, m, sel, (ds) => {
    const list = byDate[ds] || [];
    return list.slice(0, 2).map((e) => {
      const col = colOf(e.author);
      const open = narrow ? "" : ` data-open="${e.id}"`;
      return `<div class="ev"${open} title="${esc(e.title || "")}" style="border-left-color:${col};background:${col}1f">${esc(e.mood || "")} ${esc(e.author)}·${esc(e.title || "일기")}</div>`;
    }).join("") + (list.length > 2 ? `<div class="tag">+${list.length - 2}</div>` : "");
  });
  const dayList = byDate[sel] || [];
  const sp = sel.split("-");
  const rows = dayList.map((e) => {
    const cover = (e.media || []).find((m) => m.id === e.cover_media_id && m.kind === "photo") || (e.media || []).find((m) => m.kind === "photo");
    // 미리보기 인라인 재생기 (모바일·데스크톱 동일): 음성·영상 첨부를 바로 재생
    const players = [
      ...(e.media || []).filter((m) => m.kind === "voice").map((x) => `<audio controls preload="metadata" src="${API}/diary-parents/media/${x.id}" style="width:100%;margin-top:6px"></audio>`),
      ...(e.media || []).filter((m) => m.kind === "video").map((x) => `<video controls preload="metadata" src="${API}/diary-parents/media/${x.id}" style="max-width:100%;border-radius:10px;margin-top:6px"></video>`),
    ].join("");
    return `<li data-open="${e.id}" style="cursor:pointer">
      <span class="pill">${esc(e.author)}</span> ${esc(e.mood || "")} <b>${esc(e.title || "")}</b>
      ${cover ? `<div class="kid-cover"><img class="thumb" data-src="${API}/diary-parents/media/${cover.id}" src="${API}/diary-parents/media/${cover.id}" style="max-height:160px"></div>` : ""}
      <div class="muted pa-text" style="line-height:${lhOf(_cfg.pa_line_height)}">${nl2br(e.body || "")}</div>${players}</li>`;
  }).join("") || `<li class="muted">이 날의 일기 없음</li>`;
  v.innerHTML = `
    ${calBar("pa", y, m)}
    <div class="cal-legend"><span class="chip on" style="color:${colOf("엄마")};background:${colOf("엄마")}1f;border-color:${colOf("엄마")}"><span class="cal-dot" style="background:${colOf("엄마")}"></span>엄마</span><span class="chip on" style="color:${colOf("아빠")};background:${colOf("아빠")}1f;border-color:${colOf("아빠")}"><span class="cal-dot" style="background:${colOf("아빠")}"></span>아빠</span></div>
    <div class="cal-side">
      <div><div class="cal-week">${weekHeader()}</div><div class="cal-grid">${cells}</div></div>
      <div class="card">
        <div class="row" style="justify-content:space-between">
          <h3 style="margin:0">${parseInt(sp[1])}월 ${parseInt(sp[2])}일</h3>
          <button class="primary" id="paAdd">+ 일기</button>
        </div>
        <ul style="margin-top:10px">${rows}</ul>
      </div>
    </div>`;
  navMonth("pa", PACAL, viewParents);
  v.querySelectorAll("[data-date]").forEach((c) => c.onclick = (e) => {
    if (e.target.closest("[data-open]")) return;   // 칩 클릭은 열기
    PACAL.sel = c.dataset.date; viewParents();
  });
  v.querySelector("#paAdd").onclick = () => openParentDialog(sel);
  v.querySelectorAll("[data-open]").forEach((b) => b.onclick = (ev) => {
    ev.stopPropagation();
    if (ev.target.closest("audio,video")) return;   // 재생기 클릭은 수정창 열지 않음
    const im = ev.target.closest(".thumb");
    if (im) { lightbox(im.dataset.src); return; }
    openParentDialog(sel, b.dataset.open);
  });
}

async function openParentDialog(dateStr, editId) {
  let e = { author: "엄마", mood: "", title: "", body: "" };
  let edit = null;
  if (editId) { edit = await api(`/diary-parents/entries/${editId}`); e = edit; }
  dateStr = e.diary_date || dateStr;   // 기존 일기는 원래 날짜 유지
  const photos = (edit?.media || []).filter((m) => m.kind === "photo");
  const voices = (edit?.media || []).filter((m) => m.kind === "voice");
  const videos = (edit?.media || []).filter((m) => m.kind === "video");
  const coverId = e.cover_media_id;
  let coverSel = coverId || (photos[0] ? photos[0].id : null);   // 대표그림 선택값
  const dlg = el(`<dialog><div class="body">
    <div class="row">
      <select id="paAuthor" style="width:90px"><option${e.author === "엄마" ? " selected" : ""}>엄마</option><option${e.author === "아빠" ? " selected" : ""}>아빠</option></select>
      <select id="paMood" style="width:80px"><option value="">기분</option>${["😊", "😐", "😢", "😡", "🥰"].map((mm) => `<option${e.mood === mm ? " selected" : ""}>${mm}</option>`).join("")}</select>
      <input class="grow" id="paTitle" placeholder="제목" value="${esc(e.title || "")}" />
      <button class="ghost" id="paX" title="닫기" style="padding:4px 10px">✕</button>
    </div>
    <div class="row" style="margin-top:6px">
      <input type="date" id="paDate" style="width:160px" value="${dateStr}" />
    </div>
    <textarea id="paBody" placeholder="오늘의 기록" style="margin-top:8px">${esc(e.body || "")}</textarea>
    ${photos.length ? `<div class="imggrid" style="margin-top:8px">${photos.map((mm) => `<div class="kid-photo"><img class="thumb" data-src="${API}/diary-parents/media/${mm.id}" src="${API}/diary-parents/media/${mm.id}"><div class="kid-photo-bar"><label class="tag"><input type="radio" name="paCover" data-pcover="${mm.id}" ${mm.id === coverId ? "checked" : ""} style="width:auto"> 대표</label><button class="ghost" data-pdel="${mm.id}" title="삭제(저장 시 반영)">✕</button></div></div>`).join("")}</div>` : ""}
    ${voices.length ? `<div style="margin-top:6px">${voices.map((x) => `<div class="row" style="gap:6px;align-items:center;margin-bottom:4px"><audio controls src="${API}/diary-parents/media/${x.id}"></audio><button class="ghost" data-pvdel="${x.id}" title="이 음성 삭제(즉시)" style="color:var(--warn)">✕</button></div>`).join("")}</div>` : ""}
    ${videos.length ? `<div style="margin-top:6px">${videos.map((x) => `<div class="row" style="gap:6px;align-items:center;margin-bottom:6px"><video controls preload="metadata" src="${API}/diary-parents/media/${x.id}" style="max-width:100%;max-height:240px;border-radius:10px"></video><button class="ghost" data-pvid="${x.id}" title="이 영상 삭제(즉시)" style="color:var(--warn)">✕</button></div>`).join("")}</div>` : ""}
    <div class="muted" style="margin-top:8px">사진·음성·영상 첨부</div>
    <input type="file" accept="image/*,video/*" multiple id="paFiles" style="margin-top:4px" />
    <div class="row" style="margin-top:10px">
      <button class="ghost" id="paRec">🎙 음성</button>
      ${editId ? `<button class="ghost" id="paDel" style="color:var(--warn)">삭제</button>` : ""}
      <button class="primary" id="paSave">저장</button>
      <button class="ghost" id="paCancel">닫기</button>
    </div></div></dialog>`);
  document.body.appendChild(dlg); dlg.showModal();
  const readDate = () => {
    const v = (dlg.querySelector("#paDate").value || "").trim();
    return /^\d{4}-\d{2}-\d{2}$/.test(v) ? v : null;
  };
  const body = () => { const nd = readDate(); if (nd) dateStr = nd;
    return { author: dlg.querySelector("#paAuthor").value, diary_date: dateStr, title: dlg.querySelector("#paTitle").value, body: dlg.querySelector("#paBody").value, mood: dlg.querySelector("#paMood").value }; };
  const ensureId = async () => { if (editId) return editId; const r = await post("/diary-parents/entries", body()); editId = r.id; return r.id; };
  // 날짜는 <input type="date"> 캘린더 피커 사용
  dlg.querySelector("#paCancel").onclick = () => { dlg.remove(); viewParents(); };
  dlg.querySelector("#paX").onclick = () => { dlg.remove(); viewParents(); };   // 우상단 ✕ = 닫기와 동일
  const pendingDel = new Set();   // 저장 시 삭제할 사진(아이 일기와 동일 방식)
  const flushPhotos = async (id) => {
    const hadCoverDel = coverSel && pendingDel.has(coverSel);
    for (const mid of pendingDel) { try { await api(`/diary-parents/media/${mid}`, { method: "DELETE" }); } catch (e) {} }
    pendingDel.clear();
    const files = dlg.querySelector("#paFiles").files;
    if (files && files.length) await upload(`/diary-parents/entries/${id}/photos`, files);
    // 대표그림: 이번에 고른 값 반영(삭제됐으면 서버가 첫 사진으로 자동)
    try { await post(`/diary-parents/entries/${id}/cover`, { media_id: hadCoverDel ? null : coverSel }); } catch (e) {}
  };
  dlg.querySelector("#paSave").onclick = async () => {
    const id = await ensureId();
    if (editId) await patch(`/diary-parents/entries/${editId}`, body());
    await flushPhotos(id);
    dlg.remove(); viewParents();
  };
  // 사진 추가: 파일 선택 즉시 저장/업로드(아이 일기와 동일)
  dlg.querySelector("#paFiles").onchange = async (ev) => {
    if (!ev.target.files.length) return;
    const id = await ensureId();
    if (editId) await patch(`/diary-parents/entries/${editId}`, body());
    await flushPhotos(id);
    dlg.remove(); viewParents(); openParentDialog(dateStr, id);
  };
  dlg.querySelector("#paRec").onclick = async () => {
    const id = await ensureId();
    const blob = await recordDialog();
    if (blob) await uploadVoice(`/diary-parents/entries/${id}/voice`, blob, "voice.webm");
    dlg.remove(); viewParents(); openParentDialog(dateStr, id);
  };
  const delBtn = dlg.querySelector("#paDel");
  if (delBtn) delBtn.onclick = async () => { if (confirm("삭제할까요?")) { await api(`/diary-parents/entries/${editId}`, { method: "DELETE" }); dlg.remove(); viewParents(); } };
  // 사진 삭제: 즉시 삭제하지 않고 '삭제 예정' 토글 → 저장 시 반영
  dlg.querySelectorAll("[data-pdel]").forEach((b) => b.onclick = () => {
    const mid = b.dataset.pdel;
    const box = b.closest(".kid-photo");
    if (pendingDel.has(mid)) { pendingDel.delete(mid); box.style.opacity = ""; b.textContent = "✕"; }
    else { pendingDel.add(mid); box.style.opacity = ".35"; b.textContent = "↩︎"; }
  });
  dlg.querySelectorAll("[data-pcover]").forEach((r) => r.onchange = () => { coverSel = r.dataset.pcover; });
  dlg.querySelectorAll("img.thumb").forEach((im) => im.onclick = () => lightbox(im.dataset.src, dlg));
  // 음성 삭제: 즉시 삭제(아이 일기와 동일 — 음성은 녹음 직후 저장 완료)
  dlg.querySelectorAll("[data-pvdel]").forEach((b) => b.onclick = async () => {
    if (!confirm("이 음성을 삭제할까요? (복구할 수 없습니다)")) return;
    try { await api(`/diary-parents/media/${b.dataset.pvdel}`, { method: "DELETE" }); }
    catch (e) { alert("삭제 실패: " + (e.message || e)); return; }
    dlg.remove(); viewParents(); openParentDialog(dateStr, editId);
  });
  // 영상 삭제: 즉시 삭제(음성과 동일)
  dlg.querySelectorAll("[data-pvid]").forEach((b) => b.onclick = async () => {
    if (!confirm("이 영상을 삭제할까요? (복구할 수 없습니다)")) return;
    try { await api(`/diary-parents/media/${b.dataset.pvid}`, { method: "DELETE" }); }
    catch (e) { alert("삭제 실패: " + (e.message || e)); return; }
    dlg.remove(); viewParents(); openParentDialog(dateStr, editId);
  });
}
