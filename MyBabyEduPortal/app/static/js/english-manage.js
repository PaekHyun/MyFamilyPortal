// ── 모듈 6: 영어 — 자료관리 서브탭(시리즈/책/페이지 업로드·트리·OCR·AI 단계) ──
import { API, $, api, esc, lightbox, patch, post, upload, _cfg } from "./core.js";
import { enContestManage } from "./contest-manage.js";

const picN = () => Math.max(1, Number(_cfg.pic_level_count) || 5);   // 사용 단계 수(설정→영어)
// 3단계 상태 점: 전부●(초록) / 일부◐(주황 반칸) / 없음○(회색) — CSS 드로잉(폰트 글리프 무관)
const triDot = (n, label) => {
  const N = picN();
  const s = "display:inline-block;width:11px;height:11px;border-radius:50%;flex:none;vertical-align:-1px";
  const t = `${label}: ${n >= N ? "모든 단계 있음" : n > 0 ? "일부 없음" : "없음"}`;
  if (n >= N) return `<span title="${t}" style="${s};background:var(--ok)"></span>`;
  if (n > 0) return `<span title="${t}" style="${s};border:1.5px solid var(--accent);background:linear-gradient(90deg,var(--accent) 50%,transparent 50%)"></span>`;
  return `<span title="${t}" style="${s};border:1.5px solid var(--sub)"></span>`;
};

let ENMANKIND = "read";   // 자료관리: read(따라 읽기) / picture(그림 보고 말하기)
let ENMTREE = {};          // 자료관리 트리 펼침(기본 접힘)
let ENMSEL = {};           // 일괄 재처리: 체크박스 선택된 페이지(id → true)
let ENMSER = null;         // 페이지 카드: 선택된 시리즈 id(캐스케이드 선택 기억 — 재렌더에도 유지)
let ENMPBOOK = null;       // 페이지 카드: 선택된 책 id
let selPage = null;        // 트리에서 선택한 페이지(id) — 텍스트 수정 대상(재실행에도 유지)
let ENMMOVE = null;        // 이동 폼을 펼친 페이지 id — ⇄ 누르면 이 페이지 아래에 책 선택 행이 뜬다

export async function enManage() {
  const kind = ENMANKIND;                       // read | picture | contest
  if (kind === "contest") return await enContestManage();
  const series = await api(`/english/series?kind=${kind}`);
  const books = await api(`/english/books?kind=${kind}`);
  const isPic = kind === "picture";
  const body = $("#enBody");
  if (!body) return;   // await 중 화면이 다른 탭으로 바뀌면 DOM이 사라짐 — null 오류 방지
  body.innerHTML = `
    <div class="row" style="margin-bottom:10px"><span class="muted">자료 종류</span>
      <select id="enManKind" style="width:230px">
        <option value="read" ${kind === "read" ? "selected" : ""}>📖 따라 읽기 (그림+영어+번역)</option>
        <option value="picture" ${kind === "picture" ? "selected" : ""}>🖼 그림 보고 말하기 (그림만)</option>
        <option value="contest" ${kind === "contest" ? "selected" : ""}>🏆 말하기 대회 (주제·대본)</option>
      </select></div>
    <div class="card"><h3>시리즈</h3>
      <div class="row"><input class="grow" id="enSeries" placeholder="시리즈명 (예: Activity)"><button class="primary" id="enSeriesAdd">시리즈 추가</button></div>
      <div style="margin-top:6px">${series.series.map((s2) => `<span class="tag" style="display:inline-flex;align-items:center;gap:4px">${esc(s2.name)}<button class="ghost" data-rns="${s2.id}" data-rnname="${esc(s2.name)}" title="시리즈 이름 수정" style="padding:0 5px;font-size:11px;line-height:1.5">✏</button></span>`).join("") || "<span class='muted'>없음</span>"}</div></div>
    <div class="card" style="margin-top:12px"><h3>책 (${isPic ? "그림" : "따라 읽기"}) 만들기</h3>
      <div class="row"><select class="grow" id="enBookSeries">${series.series.map((s2) => `<option value="${s2.id}"${s2.id === ENMSER ? " selected" : ""}>${esc(s2.name)}</option>`).join("")}</select>
        <input class="grow" id="enBook" placeholder="책 이름 (예: Activity 1)">
        <button class="primary" id="enBookAdd">책 추가</button></div></div>
    <div class="card" style="margin-top:12px" id="enPagesBox"></div>
    <div class="card" style="margin-top:12px" id="enManTree"></div>`;

  $("#enManKind").onchange = (ev) => { ENMANKIND = ev.target.value; ENMSEL = {}; enManage(); };
  $("#enSeriesAdd").onclick = async () => {
    const n = $("#enSeries").value.trim();
    if (!n) { alert("시리즈 이름을 입력하세요"); return; }
    try {
      const r = await post("/english/series", { name: n, kind });
      // 새 시리즈를 작업 시리즈로 선택(책 만들기 폼 + 페이지 카드) — 시리즈 추가 → 책 추가 흐름 연속성
      if (r && r.id) { ENMSER = r.id; ENMPBOOK = null; }
    }
    catch (e) { alert(e.message || "시리즈 추가 실패"); return; }
    enManage();
  };
  $("#enBookAdd").onclick = async () => {
    const name = $("#enBook").value.trim();
    if (!name) { alert("책 이름을 입력하세요"); return; }
    const sid = $("#enBookSeries").value; if (!sid) { alert("시리즈를 먼저 추가하세요"); return; }
    let r;
    try { r = await post("/english/books", { series_id: parseInt(sid, 10), name, kind }); }
    catch (e) { alert(e.message || "책 추가 실패"); return; }
    // 새 책을 페이지 카드에 바로 선택(시리즈 → 책 → 파일 순서 흐름 유지)
    ENMSER = parseInt(sid, 10); ENMPBOOK = (r && r.id) || null;
    enManage();
  };
  // 시리즈/책 이름 수정: ✏ → 인라인 입력(저장→PATCH, 취소/ESC→다시 렌더)
  async function startRename(btn) {
    const isSeries = !!btn.dataset.rns;
    const id = btn.dataset.rns || btn.dataset.rnb;
    const input = document.createElement("input");
    input.value = btn.dataset.rnname || "";
    input.style.cssText = "width:170px;font-size:13px;padding:3px 8px";
    const save = document.createElement("button");
    save.className = "ghost"; save.textContent = "✓"; save.title = "저장";
    const cancel = document.createElement("button");
    cancel.className = "ghost"; cancel.textContent = "✕"; cancel.title = "취소";
    btn.replaceWith(input, save, cancel);
    input.focus(); input.select();
    const done = async () => {
      const name = input.value.trim();
      if (name) {
        try { await patch(`/english/${isSeries ? "series" : "books"}/${id}`, { name }); }
        catch (e) { alert("이름 수정 실패: " + (e.message || e)); return; }
      }
      enManage();
    };
    save.onclick = done;
    cancel.onclick = () => enManage();
    input.onkeydown = (ev) => { if (ev.key === "Enter") done(); else if (ev.key === "Escape") enManage(); };
  }
  body.querySelectorAll("[data-rns]").forEach((x) => x.onclick = () => startRename(x));

  await renderBookPages();
  await renderTree();

  async function renderBookPages(selBook) {
    const bks = (await api(`/english/books?kind=${kind}`)).books || [];
    const srs = (await api(`/english/series?kind=${kind}`)).series || [];
    const box = $("#enPagesBox");
    if (!box) return;   // 업로드 처리 중 화면 이탈 — DOM이 사라짐 (null 오류 방지)
    if (!bks.length) { box.innerHTML = `<h3>페이지</h3><div class="muted">위에서 책을 먼저 추가하세요.</div>`; return; }
    // 시리즈 → 책 → 파일 캐스케이드: 이전 선택(ENMSER/ENMPBOOK) 기억.
    // 책 이름 중복은 시리즈별로 허용됨(백엔드 고유키 series_id+name) — 시리즈를 먼저 골라야 같은 이름의 다른 책을 정확히 고를 수 있음.
    if (selBook) ENMPBOOK = selBook;
    const bkOf = (id) => bks.find((x) => x.id === id) || null;
    if (bkOf(ENMPBOOK)) ENMSER = bkOf(ENMPBOOK).series_id;
    if (!srs.some((s2) => s2.id === ENMSER)) ENMSER = bkOf(bks[0].id).series_id;
    const serBooks = bks.filter((x) => x.series_id === ENMSER).slice().sort((a, b) => (a.name || "").localeCompare(b.name || ""));
    if (!serBooks.some((x) => x.id === ENMPBOOK)) ENMPBOOK = serBooks.length ? serBooks[0].id : null;
    // 책 만들기 카드의 시리즈 셀렉트도 확정된 ENMSER와 동기화(렌더 순서 무관 — 캐스케이드 fallback 후에도 일치)
    const bsForm = $("#enBookSeries"); if (bsForm && ENMSER != null) bsForm.value = String(ENMSER);
    const bid = ENMPBOOK;
    const ser = srs.find((s2) => s2.id === ENMSER) || null;
    const book = bkOf(bid);
    const pgs = (bid ? (await api(`/english/pages?book_id=${bid}`)).pages || [] : [])
      .slice().sort((a, z) => (a.page_no || 0) - (z.page_no || 0) || a.id - z.id);
    box.innerHTML = `<h3>페이지 <span class="muted">(${esc((ser && ser.name) || "")}${book ? " / " + esc(book.name) : ""})</span></h3>
      <div class="row"><span class="muted">시리즈</span>
        <select id="enPSeries" style="width:170px">${srs.map((s2) => `<option value="${s2.id}" ${s2.id === ENMSER ? "selected" : ""}>${esc(s2.name)}</option>`).join("") || "<option value=''> (시리즈 없음)</option>"}</select>
        <span class="muted">책</span>
        <select id="enPBook" style="width:200px" ${book ? "" : "disabled"}>${serBooks.map((x) => `<option value="${x.id}" ${x.id === bid ? "selected" : ""}>${esc(x.name)}</option>`).join("") || "<option value=''>(이 시리즈에 책 없음)</option>"}</select>
        <input type="file" id="enPFiles" accept="image/*" multiple ${bid ? "" : "disabled"}>
        <button class="primary" id="enPAdd" ${bid ? "" : "disabled"}>${isPic ? "+ 그림 추가" : "+ 페이지(그림) 추가"}</button>
        ${isPic ? `<label class="tag"><input type="checkbox" id="enPDesc" style="width:auto" checked> AI로 단계별 미리 읽어주기</label>` : `<label class="tag"><input type="checkbox" id="enPOcr" style="width:auto" checked> OCR → 번역 → TTS 자동</label>`}</div>
      <div class="muted" style="margin-top:4px"><b>시리즈 → 책 → 파일</b> 순서로 등록합니다. 책 이름이 같아도 <b>다른 시리즈라면 별다른 책</b>으로 등록돼요.
여러 장 선택 시 <b>파일명 순서</b>대로 추가됩니다.${isPic ? ` 체크하면 업로드 직후 <b>1~${picN()}단계 AI 설명</b>을 만들어 저장합니다.` : " 체크하면 업로드 직후 <b>OCR(영어 추출) → 번역 → TTS</b>를 자동 실행합니다."}<br>첫 업로드의 OCR은 모델 로딩(최초 실행 시 다운로드)으로 수 분 걸릴 수 있어요. 처리 중에도 서버는 다른 요청에 정상 응답하며, 진행 상태에 경과 시간이 표시됩니다. 오래 걸리면 서버 콘솔의 <b>[proc]/[ocr]/[tts]</b> 로그로 단계를 확인하세요.</div>
      <div id="enPStatus" class="muted" style="margin-top:4px"></div>
      ${!isPic ? `<div class="row" style="margin-top:6px;gap:6px"><button class="ghost" id="enMergeBtn" disabled>🔗 선택한 페이지 합치기</button><span class="muted">체크한 페이지를 순서대로 합쳐 새 페이지를 만듭니다(원본은 유지).</span></div><div id="enMergeBox" style="margin-top:6px"></div>`
               : `<div class="muted" style="margin-top:6px">🔗 페이지 합치기는 <b>따라 읽기</b> 모드에서만 사용할 수 있습니다.</div>`}
      <div style="margin-top:8px">${pgs.map((pg) => {
        let mf = null; try { mf = JSON.parse(pg.merged_from || "null"); } catch (e) { mf = null; }
        return `<div class="row" style="align-items:center;padding:2px 0">
        ${mf ? `<span class="tag" title="원본 페이지: ${mf.join(", ")}">🔗 합친 페이지 (${mf.length}개)</span>`
             : `<img class="thumb" data-src="${API}/english/pages/${pg.id}/image" src="${API}/english/pages/${pg.id}/image" style="width:44px;height:44px;object-fit:cover;border-radius:6px" onerror="this.onerror=null;this.src+='&_r='+Date.now()">`}
        ${!isPic && !mf ? `<input type="checkbox" class="enMergeCk" data-pid="${pg.id}" data-name="${esc(pg.orig_name || ("페이지 " + pg.page_no))}" data-text="${esc((pg.ocr_text || pg.text_en || "").slice(0, 60))}" style="width:auto" aria-label="합치기 선택">` : ""}
        <span>${esc(pg.orig_name || pg.text_en || pg.ocr_text || ("페이지 " + pg.page_no))}</span>
        ${mf ? `<span class="muted" style="margin-left:6px">원본: ${mf.map((id) => "페이지 " + id).join(", ")}</span>` : ""}
        ${!isPic ? `<span class="muted" style="margin-left:6px">${pg.ocr_text ? esc(pg.ocr_text.slice(0, 40)) : "(텍스트 없음)"}</span>` : ""}</div>`; }).join("") || "<div class='muted'>페이지 없음</div>"}</div>`;
    $("#enPSeries").onchange = (ev) => { ENMSER = parseInt(ev.target.value, 10); ENMPBOOK = null; const bs = $("#enBookSeries"); if (bs) bs.value = ev.target.value; renderBookPages(); };
    $("#enPBook").onchange = (ev) => { ENMPBOOK = parseInt(ev.target.value, 10) || null; renderBookPages(); };
    if (!isPic) {
      const ckRefresh = () => {
        const n = box.querySelectorAll(".enMergeCk:checked").length;
        const btn = $("#enMergeBtn"); if (btn) btn.disabled = n < 2;
      };
      box.querySelectorAll(".enMergeCk").forEach((ck) => ck.onchange = ckRefresh);
      const mb = $("#enMergeBtn");
      if (mb) mb.onclick = () => {
        const picked = [...box.querySelectorAll(".enMergeCk:checked")].map((ck) => ({ pid: ck.dataset.pid, name: ck.dataset.name, text: ck.dataset.text }));
        const mbox = $("#enMergeBox"); if (!mbox) return;
        const draw = () => {
          mbox.innerHTML = `<div class="card"><b>합칠 순서</b>
            <div class="row" style="margin:6px 0"><span class="muted">제목</span>
              <input class="grow" id="enMergeTitle" value="합친 페이지 (${picked.length}페이지)"></div>
            <div style="margin:6px 0">${picked.map((p, i) => `<div class="row" style="padding:3px 0">
            <button class="ghost" data-up="${i}" ${i === 0 ? "disabled" : ""}>↑</button>
            <button class="ghost" data-dn="${i}" ${i === picked.length - 1 ? "disabled" : ""}>↓</button>
            <span style="flex:1">${i + 1}. <b>${esc(p.name || "")}</b> <span class="muted">${esc(p.text || "(텍스트 없음)")}</span></span></div>`).join("")}</div>
            <div class="row"><button class="primary" id="enMergeGo">이 순서대로 합치기</button>
            <button class="ghost" id="enMergeCancel">취소</button></div>
            <div id="enMergeProg" class="muted" style="margin-top:6px"></div></div>`;
          mbox.querySelectorAll("[data-up]").forEach((b) => b.onclick = () => { const i = +b.dataset.up; [picked[i - 1], picked[i]] = [picked[i], picked[i - 1]]; draw(); });
          mbox.querySelectorAll("[data-dn]").forEach((b) => b.onclick = () => { const i = +b.dataset.dn; [picked[i + 1], picked[i]] = [picked[i], picked[i + 1]]; draw(); });
          $("#enMergeCancel").onclick = () => { mbox.innerHTML = ""; };
          $("#enMergeGo").onclick = async () => {
            const go = $("#enMergeGo"), prog = $("#enMergeProg");
            const title = ($("#enMergeTitle").value || "").trim();
            go.disabled = true; go.textContent = "합치는 중…";
            const t0 = Date.now();
            try {
              const { job_id } = await post("/english/pages/merge", { page_ids: picked.map((p) => +p.pid), title: title || undefined });
              const tick = setInterval(() => { prog.textContent = `⏳ 합치는 중… ${Math.round((Date.now() - t0) / 1000)}초 경과`; }, 1000);
              while (true) {
                const st = await api(`/english/pages/merge/${job_id}`);
                prog.textContent = `⏳ ${st.step} (${Math.round((Date.now() - t0) / 1000)}초 경과)`;
                if (st.state === "done") {
                  clearInterval(tick);
                  alert(st.result.audio ? "합친 페이지를 만들고 TTS까지 생성했습니다." : "합친 페이지를 만들었습니다. (TTS 생성 실패 — 나중에 재생성 가능)");
                  renderBookPages(bid);
                  break;
                }
                if (st.state === "error") { clearInterval(tick); throw new Error(st.step || "알 수 없는 오류"); }
                await new Promise((r) => setTimeout(r, 1000));
              }
            } catch (e) { alert("합치기 실패: " + (e.message || e)); go.disabled = false; go.textContent = "이 순서대로 합치기"; }
          };
        };
        draw();
      };
    }
    box.querySelectorAll(".thumb").forEach((im) => im.onclick = () => lightbox(im.dataset.src));
    $("#enPAdd").onclick = async () => {
      if (!bid) { alert("책을 먼저 추가하세요."); return; }
      const f = $("#enPFiles").files; if (!f || !f.length) { alert("그림을 선택하세요"); return; }
      const desc = isPic && $("#enPDesc") && $("#enPDesc").checked;
      const useOcr = !isPic && $("#enPOcr") && $("#enPOcr").checked;
      const st2 = $("#enPStatus");
      const total = f.length;
      for (let i = 0; i < total; i++) {
        const base = `업로드 ${i + 1}/${total} · ${f[i].name}` +
          ((isPic && desc) ? " — AI 단계 생성 중…" : (useOcr ? " — OCR · 번역 · TTS 중…" : "…"));
        const t0 = Date.now();
        st2.textContent = base;
        const tick = setInterval(() => { st2.textContent = base + ` (${Math.round((Date.now() - t0) / 1000)}초 경과)`; }, 1000);
        try { await upload(`/english/books/${bid}/images?describe=${desc ? "true" : "false"}`, [f[i]]); }
        finally { clearInterval(tick); }
      }
      st2.textContent = `완료 (${total}장)`;
      renderBookPages(bid); renderTree();
    };
  }

  // 시리즈 > 책 > 페이지 트리(모두 기본 접힘). 페이지 선택 → AI 단계별 읽어주기.
  async function renderTree() {
    const box = $("#enManTree");
    if (!box) return;   // await 중 화면 이탈 — DOM이 사라짐 (null 오류 방지)
    const ser = (await api(`/english/series?kind=${kind}`)).series.slice().sort((x, y) => (x.name || "").localeCompare(y.name || ""));
    const bks = (await api(`/english/books?kind=${kind}`)).books.slice().sort((x, y) => (x.name || "").localeCompare(y.name || ""));
    const rows = [];
    const serById = {}; ser.forEach((s2) => { serById[s2.id] = s2.name; });
    for (const s2 of ser) {
      const sBooks = bks.filter((bk) => bk.series_id === s2.id);
      const open = ENMTREE["s" + s2.id] === true;
      rows.push(`<div style="margin-top:4px"><button class="ghost" data-mts="${s2.id}" style="padding:2px 4px">${open ? "▾" : "▸"} 📚 ${esc(s2.name)} <span class="muted">(${sBooks.length})</span></button>
        <button class="ghost" data-rns="${s2.id}" data-rnname="${esc(s2.name)}" title="시리즈 이름 수정" style="padding:1px 4px">✏</button>
        <button class="ghost" data-dseries="${s2.id}" style="padding:1px 4px;color:var(--warn)">✕</button></div>`);
      if (!open) continue;
      for (const bk of sBooks) {
        const bo = ENMTREE["b" + bk.id] === true;
        rows.push(`<div style="margin-left:14px"><button class="ghost" data-mtb="${bk.id}" style="padding:1px 4px">${bo ? "▾" : "▸"} 📕 ${esc(bk.name)}</button>
          <button class="ghost" data-rnb="${bk.id}" data-rnname="${esc(bk.name)}" title="책 이름 수정" style="padding:1px 4px">✏</button>
          <button class="ghost" data-dbook="${bk.id}" style="padding:1px 4px;color:var(--warn)">✕</button></div>`);
        if (!bo) continue;
        const pgs = (await api(`/english/pages?book_id=${bk.id}`)).pages.slice().sort((x, y) => (x.page_no || 0) - (y.page_no || 0));
        const picStat = isPic ? (((await api(`/english/pic-status?book_id=${bk.id}`).catch(() => ({}))) || {}).status || {}) : {};
        const badge = (ok, title) => `<span title="${title}: ${ok ? "있음" : "없음"}" style="font-size:12px;opacity:${ok ? 1 : 0.28}">${ok ? "●" : "○"}</span>`;
        for (const pg of pgs) {
          const on = selPage === pg.id;
          const en = (pg.ocr_text || pg.text_en || "").replace(/\s+/g, " ").trim();
          const ko = (pg.translation || pg.text_ko || "").trim();
          const hasImg = !!(pg.image_path && pg.image_path.trim());
          const hasTts = !!(pg.audio_path && pg.audio_path.trim());
          const pst = picStat[String(pg.id)] || { text: 0, audio: 0 };
          const badges = isPic
            ? `<span title="문장(단계 텍스트)">📝</span>${triDot(pst.text, `문장 ${pst.text}/${picN()} 단계`)}` +
              `<span title="음성(mp3)">🔊</span>${triDot(pst.audio, `음성 ${pst.audio}/${picN()} 단계`)}`
            : `<span title="그림">🖼</span>${badge(hasImg, "그림")}` +
              `<span title="번역(한글)">🌐</span>${badge(!!ko, "번역")}` +
              `<span title="말하기(mp3)">🔊</span>${badge(hasTts, "말하기")}`;
          rows.push(`<div style="margin-left:30px;display:flex;align-items:center;gap:6px;padding:2px 0;${on ? "background:var(--accent-soft);border-radius:6px" : ""}">
            <input type="checkbox" data-ssel="${pg.id}" style="width:auto;margin:0;padding:3px;flex:none" title="일괄 처리 선택" ${ENMSEL[pg.id] ? "checked" : ""}>
            <img class="thumb" data-src="${API}/english/pages/${pg.id}/image" src="${API}/english/pages/${pg.id}/image" style="width:34px;height:26px;object-fit:cover;border-radius:4px" onerror="this.onerror=null;this.src+='&_r='+Date.now()">
            <button class="ghost" data-tsel="${pg.id}" style="padding:1px 4px;font-size:13px;max-width:120px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(pg.orig_name || ("p" + (pg.page_no || "")))}">${esc(pg.orig_name || ("p" + (pg.page_no || "")))}</button>
            <span title="OCR/원문: ${esc(en.slice(0, 200))}" style="font-size:12px;color:${en ? "var(--muted,#888)" : "var(--warn)"};max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${en ? esc(en.slice(0, 46)) : "(OCR 없음)"}</span>
            ${badges}
            <button class="ghost" data-movepg="${pg.id}" style="padding:1px 4px" title="다른 책으로 이동">⇄</button>
            <button class="ghost" data-dpage="${pg.id}" style="padding:1px 4px;color:var(--warn)">✕</button></div>`);
          if (ENMMOVE === pg.id) {
            const others = bks.filter((b2) => b2.id !== bk.id);
            rows.push(`<div style="margin-left:30px;padding:2px 0 4px">
              <select id="enMoveSel" style="max-width:220px">${others.map((b2) => `<option value="${b2.id}">${esc((serById[b2.series_id] || "") + (serById[b2.series_id] ? " / " : "") + b2.name)}</option>`).join("") || "<option value=''>다른 책이 없어요</option>"}</select>
              <button class="primary" data-domove="${pg.id}" style="padding:1px 8px" ${others.length ? "" : "disabled"}>이동</button>
              <button class="ghost" data-movepg="${pg.id}" style="padding:1px 4px">취소</button></div>`);
          }
          if (isPic && on) {
            const lv = (await api(`/english/pages/${pg.id}/levels`)).levels || [];
            const byL = {}; lv.forEach((x) => byL[x.level] = x);
            for (let l = 1; l <= picN(); l++) {
              const d = byL[l];
              const txt = d && d.text_en ? esc(String(d.text_en).replace(/\s+/g, " ").slice(0, 50)) : "(없음)";
              rows.push(`<div style="margin-left:54px;display:flex;align-items:center;gap:6px;padding:1px 0;font-size:13px">
                <span style="width:34px" class="muted">${l}단계</span>
                <span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:${d && d.text_en ? "inherit" : "var(--warn)"}" title="${d && d.text_en ? esc(d.text_en) : ""}">${txt}</span>
                <span title="말하기(mp3)">🔊</span>${badge(!!(d && d.has_audio), "단계 mp3")}</div>`);
            }
          }
        }
      }
    }
    box.innerHTML = `<h3>🗂 시리즈 / 책 / 페이지</h3>${rows.join("") || "<div class='muted'>자료가 없습니다.</div>"}
      ${isPic ? `<div class="row" style="margin-top:8px;flex-wrap:wrap;gap:6px">
        <label class="tag"><input type="checkbox" id="enSelAll" style="width:auto"> 전체선택</label>
        <span class="muted" id="enSelCount"></span>
        <label class="tag" title="체크하면 이미 있는 단계도 다시 생성·합성해 덮어씁니다"><input type="checkbox" id="enPicForce" style="width:auto"> 🔁 모두 다시 (덮어쓰기)</label>
        <button class="primary" id="enBatchPicAll">🔊 AI로 읽어주기 (통합)</button>
        <button class="ghost" id="enBatchPicText">✍️ AI로 그림을 글자로 읽어주기</button>
        <button class="ghost" id="enBatchPicTrans">🈳 번역</button>
        <button class="ghost" id="enBatchPicTts">🔊 TTS 재처리</button></div>
      <div class="muted" style="margin-top:6px">페이지를 체크하고 순차 처리합니다. <b>통합</b>=없는 단계의 글자+mp3 생성(있는 단계는 재사용), <b>글자</b>=AI 설명 글자+번역만(mp3 없음), <b>번역</b>=기존 영어 글자를 한국어로 번역(mp3 불변), <b>TTS</b>=기존 글자로 mp3 재합성(글자 없는 단계는 건너뜀). <b>🔁 모두 다시</b>를 체크하면 이미 있는 단계도 다시 만들어 덮어씁니다. 실패해도 기존 값은 유지됩니다.</div>
      <div class="muted" id="enTreeMsg" style="margin-top:4px"></div>`
      : `<div class="row" style="margin-top:8px;flex-wrap:wrap;gap:6px">
        <label class="tag"><input type="checkbox" id="enSelAll" style="width:auto"> 전체선택</label>
        <span class="muted" id="enSelCount"></span>
        <button class="primary" id="enBatchAll">🔁 전부 재처리</button>
        <button class="ghost" id="enBatchOcr">📄 OCR 재처리</button>
        <button class="ghost" id="enBatchTr">🌐 번역 재처리</button>
        <button class="ghost" id="enBatchTts">🔊 TTS 재처리</button></div>
      <div class="muted" style="margin-top:6px">페이지를 체크하고 순차 재처리합니다. <b>전부</b>=OCR·번역·TTS 다시, <b>OCR</b>=이미지에서 영어 재추출(번역·TTS는 유지 — 필요하면 이어서 번역/TTS 재처리나 '전부' 실행), <b>번역</b>=기존 영어로 재번역, <b>TTS</b>=기존 영어로 mp3 재합성. 실패해도 기존 값은 유지됩니다.</div>
      <div class="muted" id="enTreeMsg" style="margin-top:4px"></div>`}
      <div class="row" style="margin-top:10px;flex-wrap:wrap;gap:6px;align-items:center">
        <span class="muted">체크한 페이지 일괄 이동</span>
        <select id="enMoveAllSel" style="max-width:240px">${bks.map((b2) => `<option value="${b2.id}">${esc((serById[b2.series_id] || "") + (serById[b2.series_id] ? " / " : "") + b2.name)}</option>`).join("") || '<option value="">책이 없어요</option>'}</select>
        <button class="primary" id="enMoveAll" ${bks.length ? "" : "disabled"}>⇄ 선택한 페이지 이동</button>
        <span class="muted" id="enMoveAllMsg"></span>
      </div>
      <div class="muted" style="margin-top:4px">체크박스로 페이지를 여러 장 선택한 뒤, 위에서 옮길 책을 골라 <b>선택한 페이지 이동</b>을 누르세요. (한 장씩 옮기려면 행의 ⇄ 버튼도 있어요.)</div>
      ${(!isPic && selPage) ? `<div class="row" style="margin-top:8px"><button class="ghost" id="enEditTxt">✏ 텍스트 수정</button><button class="ghost" id="enRedo">🔁 다시 번역·읽기</button></div>
      <div id="enEdit" style="display:none;margin-top:8px"><textarea id="enEditArea" style="width:100%;min-height:110px;font-family:inherit"></textarea>
      <div class="row" style="margin-top:6px"><button class="primary" id="enEditSave">저장</button><button class="primary" id="enEditSave2">저장 + 다시 번역·읽기</button><button class="ghost" id="enEditCancel">취소</button></div><div class="muted" id="enEditMsg"></div></div>` : ""}`;
    if (!isPic && selPage) { const _pg = (await api(`/english/pages/${selPage}`)).page; if (_pg && $("#enEditArea")) $("#enEditArea").value = _pg.ocr_text || ""; }
    box.querySelectorAll(".thumb").forEach((im) => im.onclick = () => lightbox(im.dataset.src));
    box.querySelectorAll("[data-mts]").forEach((x) => x.onclick = () => { const k = "s" + x.dataset.mts; ENMTREE[k] = ENMTREE[k] !== true; renderTree(); });
    box.querySelectorAll("[data-mtb]").forEach((x) => x.onclick = () => { const k = "b" + x.dataset.mtb; ENMTREE[k] = ENMTREE[k] !== true; renderTree(); });
    box.querySelectorAll("[data-tsel]").forEach((x) => x.onclick = () => { selPage = parseInt(x.dataset.tsel, 10); renderTree(); });
    box.querySelectorAll("[data-dseries]").forEach((x) => x.onclick = async () => {
      if (!confirm("시리즈와 그 안의 책·페이지를 모두 삭제할까요?")) return;
      await api(`/english/series/${x.dataset.dseries}`, { method: "DELETE" }).catch(() => {});
      selPage = null; renderBookPages(); renderTree();
    });
    box.querySelectorAll("[data-dbook]").forEach((x) => x.onclick = async () => {
      if (!confirm("이 책과 페이지를 삭제할까요?")) return;
      await api(`/english/books/${x.dataset.dbook}`, { method: "DELETE" }).catch(() => {});
      selPage = null; renderBookPages(); renderTree();
    });
    box.querySelectorAll("[data-movepg]").forEach((x) => x.onclick = () => {
      const id = parseInt(x.dataset.movepg, 10);
      ENMMOVE = ENMMOVE === id ? null : id;   // 다시 누르면 취소
      renderTree();
    });
    box.querySelectorAll("[data-domove]").forEach((x) => x.onclick = async () => {
      const sel = box.querySelector("#enMoveSel");
      const target = sel ? parseInt(sel.value, 10) : NaN;
      if (!target) return;
      try {
        await patch(`/english/pages/${x.dataset.domove}`, { book_id: target });
      } catch (e) { alert("이동 실패: " + (e.message || e)); return; }
      ENMMOVE = null;
      // 이동한 책을 바로 선택해 페이지 카드에 미리보기까지 보이도록 한다(원본 책이 비어 보이던 문제 방지).
      const tb = (await api(`/english/books?kind=${kind}`).catch(() => ({ books: [] }))).books || [];
      const tbook = tb.find((b2) => b2.id === target);
      if (tbook) { ENMPBOOK = target; ENMSER = tbook.series_id; }
      await renderBookPages(target); await renderTree();
    });
    box.querySelectorAll("[data-dpage]").forEach((x) => x.onclick = async () => {
      if (!confirm("이 페이지를 삭제할까요?")) return;
      await api(`/english/pages/${x.dataset.dpage}`, { method: "DELETE" }).catch(() => {});
      if (selPage === parseInt(x.dataset.dpage, 10)) selPage = null;
      renderBookPages(); renderTree();
    });
    // 이름 수정(트리 시리즈/책 ✏)
    box.querySelectorAll("[data-rns],[data-rnb]").forEach((x) => x.onclick = () => startRename(x));
    // ── 일괄 재처리(따라읽기): 체크박스 선택 → 종류별 버튼 ──
    const updCount = () => {
      const c2 = box.querySelector("#enSelCount");
      const n = Object.keys(ENMSEL).filter((k) => ENMSEL[k]).length;
      if (c2) c2.textContent = `선택 ${n}장`;
    };
    box.querySelectorAll("[data-ssel]").forEach((cb) => cb.onchange = () => {
      const id = cb.dataset.ssel;
      if (cb.checked) ENMSEL[id] = true; else delete ENMSEL[id];
      updCount();
    });
    if ($("#enSelAll")) $("#enSelAll").onchange = (ev) => {
      box.querySelectorAll("[data-ssel]").forEach((cb) => {
        cb.checked = ev.target.checked;
        const id = cb.dataset.ssel;
        if (cb.checked) ENMSEL[id] = true; else delete ENMSEL[id];
      });
      updCount();
    };
    updCount();
    // ── 체크한 페이지 일괄 이동 ──
    const bMoveAll = box.querySelector("#enMoveAll");
    if (bMoveAll) bMoveAll.onclick = async () => {
      const ids = Object.keys(ENMSEL).filter((k) => ENMSEL[k]).map(Number);
      const msg = box.querySelector("#enMoveAllMsg");
      if (!ids.length) { if (msg) msg.textContent = "체크박스로 페이지를 먼저 선택하세요."; return; }
      const target = parseInt((box.querySelector("#enMoveAllSel") || {}).value, 10);
      if (!target) { if (msg) msg.textContent = "옮길 책을 선택하세요."; return; }
      if (!confirm(`선택한 페이지 ${ids.length}장을 다른 책으로 이동할까요?`)) return;
      try {
        const r = await post("/english/pages/move", { page_ids: ids, book_id: target });
        ENMSEL = {};   // 이동한 페이지 선택 해제
        // 이동한 책을 바로 선택해 미리보기가 보이도록 한다.
        const tb = (await api(`/english/books?kind=${kind}`).catch(() => ({ books: [] }))).books || [];
        const tbook = tb.find((b2) => b2.id === target);
        if (tbook) { ENMPBOOK = target; ENMSER = tbook.series_id; }
        await renderBookPages(target); await renderTree();
        const m2 = box.querySelector("#enMoveAllMsg");
        if (m2) m2.textContent = `${r.moved ?? ids.length}장 이동했어요.`;
      } catch (e) { if (msg) msg.textContent = "이동 실패: " + (e.message || e); }
    };
    const runBatch = async (step, label, extraQ) => {
      const ids = Object.keys(ENMSEL).filter((k) => ENMSEL[k]).map(Number).sort((a, b) => a - b);
      const msg = box.querySelector("#enTreeMsg");
      if (!ids.length) { if (msg) msg.textContent = "체크박스로 페이지를 먼저 선택하세요."; return; }
      const btns = ["#enBatchAll", "#enBatchOcr", "#enBatchTr", "#enBatchTts"].map((s2) => box.querySelector(s2));
      btns.forEach((b) => b && (b.disabled = true));
      let ok = 0, bad = 0, firstErr = "";
      for (let i = 0; i < ids.length; i++) {
        if (msg) msg.textContent = `${label} ${i + 1}/${ids.length} 처리 중…`;
        try {
          const r = await api(`/english/pages/${ids[i]}/process?step=${step}${extraQ || ""}`, { method: "POST" });
          if (r && r.result && r.result.ok) ok++;
          else { bad++; firstErr = firstErr || (r && r.result && r.result.reason) || ""; }
        } catch (e) { bad++; firstErr = firstErr || String(e.message || e).slice(0, 80); }
      }
      const finalMsg = `완료: 성공 ${ok} · 실패 ${bad}${firstErr ? " — " + firstErr : ""}`;
      btns.forEach((b) => b && (b.disabled = false));
      await renderBookPages(); await renderTree();
      const m2 = box.querySelector("#enTreeMsg");
      if (m2) m2.textContent = finalMsg;
    };
    const bAll = box.querySelector("#enBatchAll"); if (bAll) bAll.onclick = () => runBatch("all", "전부 재처리(OCR·번역·TTS)", "&force=true");
    const bOcr = box.querySelector("#enBatchOcr"); if (bOcr) bOcr.onclick = () => runBatch("ocr", "OCR 재처리(영어 재추출)", "");
    const bTr = box.querySelector("#enBatchTr"); if (bTr) bTr.onclick = () => runBatch("translate", "번역 재처리", "");
    const bTts = box.querySelector("#enBatchTts"); if (bTts) bTts.onclick = () => runBatch("tts", "TTS 재처리", "");
    // ── 일괄 처리(그림 보고 말하기): 체크박스 선택 → 통합 / 글자만 / TTS ──
    const runBatchPic = async (step, label) => {
      const ids = Object.keys(ENMSEL).filter((k) => ENMSEL[k]).map(Number).sort((a, b) => a - b);
      const msg = box.querySelector("#enTreeMsg");
      if (!ids.length) { if (msg) msg.textContent = "체크박스로 페이지를 먼저 선택하세요."; return; }
      const forceQ = ($("#enPicForce") && $("#enPicForce").checked) ? "&force=true" : "";
      const btns = ["#enBatchPicAll", "#enBatchPicText", "#enBatchPicTrans", "#enBatchPicTts"].map((s2) => box.querySelector(s2));
      btns.forEach((b) => b && (b.disabled = true));
      let ok = 0, bad = 0, firstErr = "", nText = 0, nAudio = 0, nTrans = 0;
      for (let i = 0; i < ids.length; i++) {
        if (msg) msg.textContent = `${label} ${i + 1}/${ids.length} 처리 중…`;
        try {
          const r = await api(`/english/pages/${ids[i]}/describe-all?step=${step}${forceQ}`, { method: "POST" });
          const progressed = step === "tts" ? (r && r.audio > 0)
            : step === "trans" ? (r && (r.trans || 0) > 0)
            : (r && r.done > 0);
          if (progressed) { ok++; nText += (r && r.done) || 0; nAudio += (r && r.audio) || 0; nTrans += (r && r.trans) || 0; }
          else {
            bad++;
            const lv = (r && r.levels) || [];
            firstErr = firstErr || (lv.find((x) => x.ok === false) || {}).reason || "진행 없음";
          }
        } catch (e) { bad++; firstErr = firstErr || String(e.message || e).slice(0, 80); }
      }
      const stepStat = step === "trans" ? `번역 ${nTrans}단계` : `글자 ${nText}단계 · mp3 ${nAudio}단계`;
      const finalMsg = `완료: 페이지 성공 ${ok} · 실패 ${bad} — ${stepStat}${firstErr ? " — " + firstErr : ""}`;
      btns.forEach((b) => b && (b.disabled = false));
      await renderBookPages(); await renderTree();
      const m2 = box.querySelector("#enTreeMsg");
      if (m2) m2.textContent = finalMsg;
    };
    const bpAll = box.querySelector("#enBatchPicAll"); if (bpAll) bpAll.onclick = () => runBatchPic("all", "AI로 읽어주기(통합)");
    const bpText = box.querySelector("#enBatchPicText"); if (bpText) bpText.onclick = () => runBatchPic("text", "그림을 글자로 읽어주기");
    const bpTrans = box.querySelector("#enBatchPicTrans"); if (bpTrans) bpTrans.onclick = () => runBatchPic("trans", "번역");
    const bpTts = box.querySelector("#enBatchPicTts"); if (bpTts) bpTts.onclick = () => runBatchPic("tts", "TTS 재처리");
    if ($("#enEditTxt")) {
      const msg = () => box.querySelector("#enEditMsg");
      $("#enEditTxt").onclick = () => { const b = $("#enEdit"); b.style.display = b.style.display === "none" ? "block" : "none"; };
      $("#enEditCancel").onclick = () => { $("#enEdit").style.display = "none"; };
      $("#enEditSave").onclick = async () => {
        await api(`/english/pages/${selPage}`, { method: "PATCH", body: JSON.stringify({ ocr_text: $("#enEditArea").value }) });
        msg().textContent = "저장했습니다."; renderTree();
      };
      $("#enEditSave2").onclick = async () => {
        msg().textContent = "저장 후 번역·읽기 생성 중…";
        await api(`/english/pages/${selPage}`, { method: "PATCH", body: JSON.stringify({ ocr_text: $("#enEditArea").value }) });
        await api(`/english/pages/${selPage}/process?force=true`, { method: "POST" }).catch(() => {});
        renderTree();
      };
      $("#enRedo").onclick = async () => {
        msg().textContent = "번역·읽기 다시 생성 중…";
        await api(`/english/pages/${selPage}/process?force=true`, { method: "POST" }).catch(() => {});
        renderTree();
      };
    }
  }
}
