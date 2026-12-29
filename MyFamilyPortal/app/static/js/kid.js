// ── 모듈 3: 아이 일기 ───────────────────────────
import { API, $, _cfg, el, esc, lightbox, pad2, patch, post, today, view } from "./core.js";
import { api } from "./core.js";
import { buildCells, calBar, navMonth, weekHeader } from "./calgrid.js";
import { recordDialog, uploadVoice } from "./recorder.js";

// 아이 일기 미디어를 사진 그룹(원본+크롭+썸네일)으로 묶고, 표시용/대표 여부 계산
function kidPhotoGroups(media, coverId) {
  const g = {};
  for (const m of (media || [])) {
    if (m.role === "voice" || m.role === "video") continue;
    const k = m.group_id || ("solo" + m.id);
    (g[k] = g[k] || []).push(m);
  }
  return Object.entries(g).map(([gid, list]) => {
    const pick = (r) => list.find((x) => x.role === r);
    const disp = pick("cropped") || pick("original") || pick("thumb") || list[0];
    const thumb = pick("thumb");
    const anyId = list.map((x) => x.id);
    // thumbId: 그리드/카드용 썸네일(480px JPEG) — 원본(수 MB) 대신 로드해 모바일 속도를 살리고,
    // 브라우저가 못 그리는 포맷(HEIC 원본)도 썸네일은 항상 표시되게 한다(2026-12-23). 확대(라이트박스)는 disp 유지.
    return { gid, list, disp, thumbId: thumb ? thumb.id : null, isCover: anyId.includes(coverId) };
  });
}

let KIDCAL = { y: new Date().getFullYear(), m: new Date().getMonth() };
export async function viewKid() {
  await api("/settings").then((s) => Object.assign(_cfg, s)).catch(() => {});   // 최근 저장된 옵션 반영
  // 모바일(≤600): 달력 칩은 이모지만(제목 미표시), 칩 클릭은 수정창 대신 날짜 선택만 — 수정창은 미리보기 제목에서.
  const narrow = matchMedia("(max-width:600px)").matches;
  const v = view();
  const y = KIDCAL.y, m = KIDCAL.m, sel = KIDCAL.sel || today();
  const from = `${y}-${pad2(m + 1)}-01`, to = `${y}-${pad2(m + 1)}-${pad2(new Date(y, m + 1, 0).getDate())}`;
  const d = await api(`/diary-kid/entries?from=${from}&to=${to}`);
  const entries = d.entries;
  const byDate = {};
  for (const e of entries) (byDate[e.diary_date] = byDate[e.diary_date] || []).push(e);
  const cells = buildCells(y, m, sel, (ds) => {
    const list = byDate[ds] || [];
    const kids = list.slice(0, 2).map((e) => {
      const ms = e.media || [];
      const hasPhoto = ms.some((x) => x.role !== "voice" && x.role !== "video");
      const hasVoice = ms.some((x) => x.role === "voice");
      const hasVideo = ms.some((x) => x.role === "video");
      return narrow
        ? `<div class="ev" title="${esc(e.title || "")}">${_cfg.kid_calendar_emoji || "🖍"}${hasPhoto ? "📷" : ""}${hasVoice ? "🎙" : ""}${hasVideo ? "🎬" : ""}</div>`
        : `<div class="ev" data-open="${e.id}" title="${esc(e.title || "")}">🖍 ${esc(e.title || "일기")}${hasVoice ? " 🎙" : ""}${hasVideo ? " 🎬" : ""}</div>`;
    }).join("");
    return kids + (list.length > 2 ? `<div class="tag">+${list.length - 2}</div>` : "");
  });
  const dayList = byDate[sel] || [];
  const sp = sel.split("-");
  const rows = dayList.map((e) => {
    const gs = kidPhotoGroups(e.media, e.cover_media_id);
    const cover = gs.find((g) => g.isCover) || gs[0];
    const imgHtml = cover
      ? `<div class="kid-img"><img class="thumb" data-src="${API}/diary-kid/media/${cover.disp.id}" src="${API}/diary-kid/media/${cover.thumbId || cover.disp.id}"></div>`
      : `<span class="muted">사진 없음</span>`;
    // 미리보기 인라인 재생기 (모바일·데스크톱 동일): 음성·영상 첨부를 바로 재생
    const players = [
      ...(e.media || []).filter((x) => x.role === "voice").map((x) => `<audio controls preload="metadata" src="${API}/diary-kid/media/${x.id}" style="width:100%;margin-top:6px"></audio>`),
      ...(e.media || []).filter((x) => x.role === "video").map((x) => `<video controls preload="metadata" src="${API}/diary-kid/media/${x.id}" style="max-width:100%;border-radius:10px;margin-top:6px"></video>`),
    ].join("");
    return `<li data-open="${e.id}" style="cursor:pointer"><div class="kid-cover"><b>${esc(e.title || "그림일기")}</b></div>
      <div class="kid-imgs">${imgHtml}</div>
      <span class="tag">${(e.media || []).some((x) => x.role === "voice") ? "🎙 음성 " : ""}${(e.media || []).some((x) => x.role === "video") ? "🎬 영상" : ""}</span>${players}</li>`;
  }).join("") || `<li class="muted">이 날의 일기 없음</li>`;
  v.innerHTML = `
    ${calBar("kid", y, m)}
    <div class="cal-side">
      <div><div class="cal-week">${weekHeader()}</div><div class="cal-grid">${cells}</div></div>
      <div class="card">
        <div class="row" style="justify-content:space-between">
          <h3 style="margin:0">${parseInt(sp[1])}월 ${parseInt(sp[2])}일</h3>
          <button class="primary" id="kidAdd">+ 일기</button>
        </div>
        <ul style="margin-top:10px">${rows}</ul>
      </div>
    </div>`;
  navMonth("kid", KIDCAL, viewKid);
  v.querySelectorAll("[data-date]").forEach((c) => c.onclick = (e) => {
    if (e.target.closest("[data-open]")) return;   // 제목(칩) 클릭은 열기
    KIDCAL.sel = c.dataset.date; viewKid();
  });
  v.querySelector("#kidAdd").onclick = () => openKid(null, sel);   // 저장 시에만 생성
  // 제목/칩 클릭 → 일기 내용 열기; 이미지 클릭 → 확대(라이트박스)
  v.querySelectorAll("[data-open]").forEach((b) => b.onclick = (ev) => {
    ev.stopPropagation();
    if (ev.target.closest("audio,video")) return;   // 재생기 클릭은 수정창 열지 않음
    const im = ev.target.closest(".kid-img");
    if (im) { lightbox(im.querySelector("img").dataset.src); return; }
    openKid(b.dataset.open);
  });
}
// 청크 업로드: 2MB 단위로 보내 끊겨도 그 청크만 재시도(409면 서버 수신 위치로 동기화).
async function uploadChunked(eid, file, crop, setStatus) {
  const init = await post(`/diary-kid/entries/${eid}/upload/init`,
    { filename: file.name, size: file.size, mime: file.type || null });
  const { upload_id, chunk_size } = init;
  let offset = 0;
  while (offset < file.size) {
    const slice = file.slice(offset, offset + chunk_size);
    let done = false;
    for (let attempt = 0; attempt < 3 && !done; attempt++) {
      setStatus(`📤 업로드 중… ${file.name} (${Math.round(offset / file.size * 100)}%)`);
      try {
        const r = await fetch(`${API}/diary-kid/entries/${eid}/upload/chunk?upload_id=${upload_id}&offset=${offset}`,
          { method: "POST", body: slice });
        if (r.status === 409) {   // 서버 수신 위치와 어긋남 → 서버 값으로 재동기화
          const j = await r.json().catch(() => ({}));
          const m = String(j.detail || "").match(/(\d+)바이트/);
          if (m) { offset = Number(m[1]); done = true; }
          continue;
        }
        if (!r.ok) throw new Error(`chunk ${r.status}`);
        offset += slice.size; done = true;
      } catch (e) {
        if (e instanceof TypeError && attempt < 2) { await new Promise((r2) => setTimeout(r2, 1000 * (attempt + 1))); continue; }
        throw e;
      }
    }
    if (!done) throw new Error(`청크 업로드 실패: ${file.name}`);
  }
  return post(`/diary-kid/entries/${eid}/upload/complete`, { upload_id, crop });
}

// 죽은 연결을 깨우고 새 연결을 확립(실패 시 최대 2회 재시도).
async function warmConnection() {
  let lastErr;
  for (let i = 0; i < 3; i++) {
    try { await fetch(`${API}/health`, { cache: "no-store" }); return; }
    catch (e) { lastErr = e; await new Promise((r) => setTimeout(r, 1500)); }
  }
  throw lastErr || new Error("연결 확인 실패");
}

async function openKid(id, draftDate) {
  const isNew = !id;
  let e = { diary_date: draftDate || today(), title: "", note: "", media: [] };
  if (!isNew) e = await api(`/diary-kid/entries/${id}`);
  let dateStr = e.diary_date || draftDate || today();   // 기존 일기는 원래 날짜 유지(수정 가능하도록 let)
  const voices = (e.media || []).filter((m) => m.role === "voice");
  const videos = (e.media || []).filter((m) => m.role === "video");
  const groups = kidPhotoGroups(e.media, e.cover_media_id);
  const pendingDel = new Set();   // 저장 시 삭제할 사진(그룹)
  let coverSel = (groups.find((g) => g.isCover) || {}).disp ? groups.find((g) => g.isCover).disp.id : null;
  const groupHtml = groups.map((g) => `<div class="kid-photo">
      <img class="thumb" data-src="${API}/diary-kid/media/${g.disp.id}" src="${API}/diary-kid/media/${g.thumbId || g.disp.id}">
      <div class="kid-photo-bar">
        <label class="tag"><input type="radio" name="kidCover" data-cover="${g.disp.id}" ${g.isCover ? "checked" : ""} style="width:auto"> 대표</label>
        <button class="ghost" data-kdel="${g.disp.id}" title="삭제(저장 시 반영)">✕</button>
      </div></div>`).join("");
  const dlg = el(`<dialog><div class="body">
    <div class="row"><input class="grow" id="kidTitle" placeholder="제목" value="${esc(e.title || "")}" />
      <input type="date" id="kidDate" style="width:160px" value="${dateStr}" />
      <button class="ghost" id="kidX" title="닫기" style="padding:4px 10px">✕</button></div>
    <div class="imggrid" style="margin-top:10px">${groupHtml}</div>
    <div class="row" style="margin-top:8px">
      <input type="file" accept="image/*,video/*,audio/*" multiple id="kidImgs" style="flex:1" />
      <label class="muted" style="display:flex;align-items:center;gap:4px"><input type="checkbox" id="kidCrop" style="width:auto" ${_cfg.kid_crop_default ? "checked" : ""}> 원근 보정</label>
    </div>
    <div id="kidUploadStatus" class="muted" style="margin-top:6px;min-height:1.2em"></div>
    <textarea id="kidNote" placeholder="메모" style="margin-top:8px">${esc(e.note || "")}</textarea>
    <div class="row" style="margin-top:10px">
      <button class="ghost" id="kidRec">🎙 음성 녹음</button>
      ${isNew ? "" : `<button class="ghost" id="kidDel" style="color:var(--warn)">삭제</button>`}
      <button class="primary" id="kidSave">${isNew ? "저장" : "저장"}</button>
      <button class="ghost" id="kidClose">닫기</button>
    </div>
    ${voices.length ? `<div style="margin-top:8px">${voices.map((x) => `<div class="row" style="gap:6px;align-items:center;margin-bottom:4px"><audio controls src="${API}/diary-kid/media/${x.id}"></audio><button class="ghost" data-kvdel="${x.id}" title="이 음성 삭제(즉시)" style="color:var(--warn)">✕</button></div>`).join("")}</div>` : ""}
    ${videos.length ? `<div style="margin-top:8px">${videos.map((x) => `<div class="row" style="gap:6px;align-items:center;margin-bottom:6px"><video controls preload="metadata" src="${API}/diary-kid/media/${x.id}" style="max-width:100%;max-height:240px;border-radius:10px"></video><button class="ghost" data-kvid="${x.id}" title="이 영상 삭제(즉시)" style="color:var(--warn)">✕</button></div>`).join("")}</div>` : ""}
  </div></dialog>`);
  document.body.appendChild(dlg); dlg.showModal();

  // 저장 시에만 실제 생성한다(빈 일기 생성 방지). 생성 후에는 이 id 로 계속 사용.
  const readDate = () => {
    const v = (dlg.querySelector("#kidDate").value || "").trim();
    return /^\d{4}-\d{2}-\d{2}$/.test(v) ? v : null;
  };
  const save = async () => {
    const nd = readDate();
    if (nd) dateStr = nd;
    const payload = { diary_date: dateStr, title: dlg.querySelector("#kidTitle").value, note: dlg.querySelector("#kidNote").value };
    let r;
    if (id) { r = await patch(`/diary-kid/entries/${id}`, payload); }
    else { r = await post("/diary-kid/entries", payload); id = r.id; }
    // 표시된 삭제(pendingDel)를 이제 반영
    const survivors = groups.filter((g) => !pendingDel.has(g.disp.id));
    const coverDel = coverSel && pendingDel.has(coverSel);
    for (const mid of pendingDel) {
      try { await api(`/diary-kid/media/${mid}`, { method: "DELETE" }); } catch (e) {}
    }
    pendingDel.clear();
    // 대표그림: 고른 값을 **항상** 전송 — 예전에는 대표만 바꾼 저장이 무시됐던 버그 수정(부모 일기와 동일하게)
    // 고른 대표가 삭제됐으면 남은 첫 사진, 사진이 없으면 해제
    const wantCover = !coverDel && coverSel ? coverSel : (survivors[0] ? survivors[0].disp.id : null);
    try { await post(`/diary-kid/entries/${id}/cover`, { media_id: wantCover }); } catch (e) {}
    return id;
  };
  // 날짜는 <input type="date"> 캘린더 피커를 사용(모바일 입력 편의)
  dlg.querySelector("#kidSave").onclick = async () => { await save(); dlg.remove(); viewKid(); };
  dlg.querySelector("#kidClose").onclick = () => { dlg.remove(); viewKid(); };   // 닫기=저장 안 함(신규는 아예 생성 안 됨)
  dlg.querySelector("#kidX").onclick = () => { dlg.remove(); viewKid(); };       // 우상단 ✕ = 닫기와 동일
  if (!isNew) dlg.querySelector("#kidDel").onclick = async () => {
    if (confirm("삭제할까요?")) { await api(`/diary-kid/entries/${id}`, { method: "DELETE" }); dlg.remove(); viewKid(); }
  };
  dlg.querySelector("#kidImgs").onchange = async (ev) => {
    if (!ev.target.files.length) return;
    const files = [...ev.target.files];   // 핸들러 시작 시 값 스냅샷(재선택·재시도 안전)
    ev.target.value = "";                  // 같은 파일 다시 고를 수 있게 즉시 리셋
    // 업로드 실패를 조용히 삼키지 않는다(2026-12-23) — 기존엔 예외가 화면에 안 뜨고 사진만 안 보였음.
    try {
      const statusEl = dlg.querySelector("#kidUploadStatus");
      const setStatus = (s) => { if (statusEl) statusEl.textContent = s; };
      // 파일 선택 시 폰이 잠시 백그라운드로 가며 연결이 끊길 수 있다. POST는 브라우저가
      // 죽은 keep-alive 소켓으로 재시도하지 않으므로( GET은 재시도함), 먼저 가벼운
      // GET으로 새 연결을 확립한 뒤 저장한다.
      setStatus("📤 연결 확인 중…");
      await warmConnection();
      setStatus("📤 저장 중…");
      try {
        await save();   // 첨부 전에 일기 생성/저장
      } catch (e) {
        // 네트워크 끊김(TypeError) 1회 재시도 — 응답 유실로 빈 일기가 중복될 수 있지만
        // 업로드 자체가 안 되는 것보다는 낫다(사용자가 지울 수 있음).
        if (!(e instanceof TypeError)) { console.error("[kid] save failed before upload", e); alert("일기 저장에 실패했어요: " + ((e && e.message) || e) + "\n네트워크 연결을 확인한 뒤 다시 시도하세요."); return; }
        await new Promise((r) => setTimeout(r, 1500));
        try { await save(); }
        catch (e2) {
          console.error("[kid] save retry failed", e2);
          alert("일기 저장에 실패했어요: " + ((e2 && e2.message) || e2) + "\n네트워크 연결을 확인한 뒤 다시 시도하세요.");
          return;
        }
      }
      // 한 번에 고른 파일 중 음성(audio/*)은 녹음과 동일 경로(/voice, role='voice'),
      // 사진·영상은 /images로 나눠 업로드 — 음성도 <audio> 재생기로 표시된다.
      const isAudio = (f) => (f.type || "").startsWith("audio/") || /\.(webm|ogg|opus|m4a|aac|flac|mp3|wav)$/i.test(f.name || "");
      const media = files.filter((f) => !isAudio(f));
      const audios = files.filter(isAudio);
      if (media.length) {
        // 2MB 초과 이미지는 청크 업로드(불안정 링크에서 끊겨도 그 청크만 재시도),
        // 그 외는 파일 1개씩 단건 업로드. 네트워크 끊김(TypeError)은 최대 2회 재시도.
        const cropOn = dlg.querySelector("#kidCrop").checked ? "true" : "false";
        const failed = [];
        for (const f of media) {
          let ok = false;
          for (let attempt = 0; attempt < 3 && !ok; attempt++) {
            try {
              if (f.size > 2 * 1024 * 1024 && (f.type || "").startsWith("image/")) {
                await uploadChunked(id, f, cropOn === "true", setStatus);
              } else {
                setStatus(`📤 업로드 중… ${f.name}`);
                const fd = new FormData(); fd.append("files", f);
                await api(`/diary-kid/entries/${id}/images?crop=${cropOn}`, { method: "POST", body: fd });
              }
              ok = true;
            } catch (e) {
              if (e instanceof TypeError && attempt < 2) { await new Promise((r) => setTimeout(r, 1000 * (attempt + 1))); continue; }
              failed.push(f.name);
              break;
            }
          }
        }
        if (failed.length) throw new Error(`업로드 실패한 파일: ${failed.join(", ")}`);
      }
      for (const f of audios) await uploadVoice(`/diary-kid/entries/${id}/voice`, f, f.name);
      dlg.remove(); viewKid(); openKid(id);
    } catch (e) {
      console.error("[kid] upload failed", e);
      const hint = e instanceof TypeError
        ? "네트워크 연결이 끊긴 것으로 보입니다. (Tailscale 경로·Wi-Fi 확인, 서버 재시작 후 다시 시도)"
        : "서버 응답 오류입니다.";
      alert("파일 업로드에 실패했어요: " + ((e && e.message) || e) + `\n${hint}`);
    }
  };
  // 사진 삭제: 즉시 삭제하지 않고 '삭제 예정' 토글 → 저장 시 반영. 대표그림 선택도 로컬 기록.
  dlg.querySelectorAll("[data-kdel]").forEach((b) => b.onclick = () => {
    const gid = b.dataset.kdel;
    const box = b.closest(".kid-photo");
    if (pendingDel.has(gid)) { pendingDel.delete(gid); box.style.opacity = ""; b.textContent = "✕"; }
    else { pendingDel.add(gid); box.style.opacity = ".35"; b.textContent = "↩︎"; }
  });
  dlg.querySelectorAll("[data-cover]").forEach((r) => r.onchange = () => { coverSel = r.dataset.cover; });
  dlg.querySelectorAll("img.thumb").forEach((im) => im.onclick = () => lightbox(im.dataset.src, dlg));
  // 음성 삭제: 즉시 삭제(음성은 녹음 직후 저장 완료 — 사진 같은 '삭제 예정' 개념 없음)
  dlg.querySelectorAll("[data-kvdel]").forEach((b) => b.onclick = async () => {
    if (!confirm("이 음성을 삭제할까요? (복구할 수 없습니다)")) return;
    try { await api(`/diary-kid/media/${b.dataset.kvdel}`, { method: "DELETE" }); }
    catch (e) { alert("삭제 실패: " + (e.message || e)); return; }
    dlg.remove(); viewKid(); openKid(id);
  });
  // 영상 삭제: 즉시 삭제(음성과 동일 — 업로드 직후 저장 완료)
  dlg.querySelectorAll("[data-kvid]").forEach((b) => b.onclick = async () => {
    if (!confirm("이 영상을 삭제할까요? (복구할 수 없습니다)")) return;
    try { await api(`/diary-kid/media/${b.dataset.kvid}`, { method: "DELETE" }); }
    catch (e) { alert("삭제 실패: " + (e.message || e)); return; }
    dlg.remove(); viewKid(); openKid(id);
  });
  dlg.querySelector("#kidRec").onclick = async () => {
    const blob = await recordDialog();
    if (!blob) return;
    await save();
    dlg.querySelector("#kidRec").disabled = true;
    try { await uploadVoice(`/diary-kid/entries/${id}/voice`, blob, "voice.webm"); }
    catch (e) { alert("음성 업로드에 실패했어요: " + ((e && e.message) || e)); return; }
    finally { dlg.querySelector("#kidRec").disabled = false; }
    dlg.remove(); viewKid(); openKid(id);
  };
}
