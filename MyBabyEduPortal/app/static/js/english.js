// ── 모듈 6: 영어 — 학습(따라 읽기 / 그림 보고 말하기 / 단어장) ──
// 자료관리(업로드·트리·OCR·AI 단계)는 english-manage.js 로 분리.
import { API, $, _cfg, api, el, esc, lhOf, nl2br, post, view } from "./core.js";
import { enManage } from "./english-manage.js";
import { enContest } from "./contest.js";
import { createMicRecorder } from "./recorder.js";

let ENSUB = "learn";   // 영어 탭 서브탭: learn(학습) / manage(자료관리)
let ENPAGE = null;      // 학습 중인 페이지 인덱스
let ENMODE = "read";       // 학습 모드: read(따라 읽기, 기본) / picture / vocab
let ENPLAYERS = {};        // 학습 트리: 시리즈 펼침
let ENBOOKOPEN = {};       // 학습 트리: 책 펼침(페이지 썸네일)
let ENREFMODE = "full";    // 그림 모드 채점 참고: full(AI 설명 전문) / short(짧은 목표 문장) / free(자유 말하기)
let ENREC = null;          // 진행 중인 제자리 녹음기(createMicRecorder)
let ENBLOB = null;         // 녹음된 WAV(전송 대기)
let ENPROFILE = null;      // 채점 프로필(게이미피케이션) — null이면 자동 선택
let _attemptAudio = null;  // 이력 재생/정지 오디오
let ENLEVEL = 1;           // 그림 모드 단계(1~5)
let ENVOPEN = {};          // 단어장 A/B/C 펼침(기본 접힘)
let ENVSEL = null;         // 선택한 단어 id
let ENVBLIND = true;       // 단어 뜻 가리기
let ENVBLINDX = 0;         // (예약)
let ENPICMASK = true;      // 그림 모드: 영어·한글 글자 모자이크 가리기(기본 ON, 체크 해제하면 보임)
let ENREADMASK = true;     // 따라읽기 모드: 번역(한글) 모자이크 가리기(그림 모드와 동일 방식)
const LEVEL_HINT = { 1: "3~5단어", 2: "5~8단어", 3: "7~12단어", 4: "10~15단어", 5: "12~20단어" };   // 단계 힌트(1~5단계, 기본 프롬프트 기준)
const koFs = () => Number(_cfg.en_ko_font_size) || 22;   // 번역(한글) 글자 크기 px (설정→영어에서 조절)
const picCount = () => Math.max(1, Number(_cfg.pic_level_count) || 5);   // 사용 단계 수(설정→영어→그림 단계 프롬프트)

export async function viewEnglish() {
  const v = view();
  v.innerHTML = `<div class="row" style="margin-bottom:12px" id="enTabs"></div><div id="enBody"></div>`;
  const tabs = $("#enTabs");
  for (const [k, label] of [["learn", "🎧 학습"], ["manage", "🗂 자료관리"]]) {
    const b = el(`<button class="${k === ENSUB ? "active" : ""}">${label}</button>`);
    b.onclick = () => { ENSUB = k; viewEnglish(); };
    tabs.appendChild(b);
  }
  if (ENSUB === "manage") return await enManage();
  return await enLearn();
}

// ── 학습 모드 디스패처(그림 / 따라읽기 / 단어장) ──
async function enLearn() {
  const st = await api("/settings").catch(() => ({}));
  Object.assign(_cfg, st);
  const body = $("#enBody");
  if (!body) return;   // await 중 화면이 다른 탭으로 바뀌면 DOM이 사라짐 — null 오류 방지
  body.innerHTML = `<div class="row" style="margin-bottom:12px" id="enModeTabs"></div><div id="enModeBody"></div>`;
  const tabs = $("#enModeTabs");
  for (const [k, label] of [["read", "📖 따라 읽기"], ["picture", "🖼 그림 보고 말하기"], ["contest", "🏆 말하기 대회"], ["vocab", "📓 단어장"]]) {
    const b = el(`<button class="${k === ENMODE ? "active" : ""}">${label}</button>`);
    b.onclick = () => { ENMODE = k; enLearn(); };
    tabs.appendChild(b);
  }
  if (ENMODE === "vocab") return await enVocab(st);
  if (ENMODE === "contest") return await enContest();
  return await enPages(st);
}

// ── 모드 A/B: 그림 보고 말하기 / 따라 읽기 ──
async function enPages(st) {
  const kind = ENMODE === "picture" ? "picture" : "read";   // 모드별 자료 분리
  const series = await api(`/english/series?kind=${kind}`);
  const books = await api(`/english/books?kind=${kind}`);
  const pages = await api(`/english/pages?kind=${kind}`);
  series.series.sort((x, y) => (x.name || "").localeCompare(y.name || ""));
  books.books.sort((x, y) => (x.name || "").localeCompare(y.name || ""));
  const gam = await api("/english/gamification");
  const body = $("#enModeBody");
  if (!body) return;   // await 중 화면 이탈 — DOM이 사라짐 (null 오류 방지)
  const list = pages.pages;
  const azReady = !!st.speaking_available;
  const recReady = !!st.speaking_ready;   // Azure PA 또는 LLM 폴백 — 하나라도 가능하면 녹음 활성
  const recHint = !recReady
    ? "설정→영어에서 LLM 또는 Azure 발음 API를 설정하면 녹음·채점이 활성화됩니다."
    : azReady
      ? "녹음 후 Azure 발음 점수(정확도·유창함·완전성·억양)와 AI 피드백이 표시됩니다."
      : "녹음 후 전사 비교 '참조 점수'와 AI 피드백이 표시됩니다. (설정→영어에서 발음 평가를 Azure로 설정하면 정확한 채점)";
  if (ENPROFILE == null) ENPROFILE = gam.all.length ? gam.all[0].profile_id : 1;
  const profOpts = (gam.all.length ? gam.all : [{ profile_id: 1 }]).map((g) =>
    `<option value="${g.profile_id}" ${ENPROFILE === g.profile_id ? "selected" : ""}>프로필 ${g.profile_id}</option>`).join("");
  if (!list.length) {
    body.innerHTML = `<div class="card"><div class="muted">학습할 자료가 없습니다. 🗂 자료관리에서 먼저 추가하세요.</div></div>`;
    return;
  }
  if (ENPAGE == null || ENPAGE >= list.length) ENPAGE = 0;
  if (ENMODE === "picture" && ENLEVEL > picCount()) ENLEVEL = 1;   // 사용 단계 수 줄이면 클램프
  const p = list[ENPAGE];
  const curBookId = p.book_id;
  const bookList = list.filter((x) => String(x.book_id) === String(curBookId))
    .slice().sort((a, z) => (a.page_no || 0) - (z.page_no || 0) || a.id - z.id);
  const inBookIdx = Math.max(0, bookList.findIndex((x) => x.id === p.id));
  const bookName = (books.books.find((b) => b.id === p.book_id) || {}).name || "(책)";
  // 오른쪽 트리: 시리즈 > 책 > (펼치면 페이지 작은 썸네일)
  // 펼침/접힘은 트리 영역(#enTree)만 다시 그린다 — enLearn() 전체 재렌더(화면 깜빡임·썸네일 재로드 방지)
  // 펼침/접힘은 DOM을 다시 그리지 않고 패널 display만 토글한다(썸네일 재로드·깜빡임 방지).
  // 기본은 전부 접힘. 현재 페이지 강조는 렌더 시에만 표시한다.
  const renderTree = () => series.series.map((s) => {
    const bs = books.books.filter((b) => b.series_id === s.id).sort((x, y) => (x.name || "").localeCompare(y.name || ""));
    if (!bs.length) return "";
    const sOpen = ENPLAYERS[s.id] === true;
    return `<div style="margin-top:4px"><button class="ghost" data-src="${s.id}" style="padding:2px 4px;text-align:left;overflow-wrap:anywhere"><span class="en-arrow">${sOpen ? "▾" : "▸"}</span> 📚 ${esc(s.name)}</button>` +
      `<div data-panel="s-${s.id}" style="display:${sOpen ? "" : "none"}">${bs.map((b) => {
        const bpages = list.filter((x) => x.book_id === b.id).sort((a, z) => (a.page_no || 0) - (z.page_no || 0));
        const bOpen = ENBOOKOPEN[b.id] === true;
        return `<div style="margin-left:10px"><button class="ghost" data-book="${b.id}" style="padding:1px 4px;text-align:left;overflow-wrap:anywhere"><span class="en-arrow">${bOpen ? "▾" : "▸"}</span> 📕 ${esc(b.name)}</button>` +
          `<div data-panel="b-${b.id}" style="display:${bOpen ? "" : "none"}">${bpages.map((pg) => `<div data-pgrow="${pg.id}" style="margin-left:12px;display:flex;align-items:center;gap:6px;padding:1px 0;${String(pg.id) === String(p.id) ? "background:var(--accent-soft);border-radius:6px" : ""}">
            <img class="thumb" data-src="${API}/english/pages/${pg.id}/image" src="${API}/english/pages/${pg.id}/image" style="width:34px;height:26px;object-fit:cover;border-radius:4px" onerror="this.style.visibility='hidden'">
            <button class="ghost" data-go="${pg.id}" style="padding:1px 4px;text-align:left">${esc(pg.orig_name || ("p" + (pg.page_no || "")))}</button></div>`).join("")}</div></div>`;
      }).join("")}</div></div>`;
  }).join("");
  const togglePanel = (btn, store, id) => {
    store[id] = !store[id];
    const prefix = btn.hasAttribute("data-src") ? "s" : "b";
    const panel = btn.parentElement.querySelector(`[data-panel="${prefix}-${id}"]`);
    if (panel) panel.style.display = store[id] ? "" : "none";
    const arrow = btn.querySelector(".en-arrow"); if (arrow) arrow.textContent = store[id] ? "▾" : "▸";
  };
  const bindTree = () => {
    const treeBox = $("#enTree"); if (!treeBox) return;
    treeBox.querySelectorAll("button[data-src]").forEach((b) => b.onclick = () => togglePanel(b, ENPLAYERS, b.dataset.src));
    treeBox.querySelectorAll("[data-book]").forEach((b) => b.onclick = () => togglePanel(b, ENBOOKOPEN, b.dataset.book));
    treeBox.querySelectorAll("[data-go]").forEach((b) => b.onclick = () => {
      const i2 = list.findIndex((x) => String(x.id) === String(b.dataset.go)); if (i2 >= 0) { ENPAGE = i2; enLearn(); }
    });
  };
  body.innerHTML = `
    <div class="en-study">
      <div>
        <div class="card" style="margin-bottom:12px">
          <div class="row" style="justify-content:space-between">
            <button class="ghost" id="enPrev" ${(inBookIdx === 0 && !_cfg.en_wrap_pages) ? "disabled" : ""}>◀</button>
            <b>${esc(bookName)} · ${inBookIdx + 1}/${bookList.length}</b>
            <button class="ghost" id="enNext" ${(inBookIdx === bookList.length - 1 && !_cfg.en_wrap_pages) ? "disabled" : ""}>▶</button>
          </div>
          <div id="enStage" style="margin-top:10px"></div>
          <div class="row" style="margin-top:10px">
            <button class="ghost" id="enPlayBtn">🔊 AI가 읽어주기</button>
            <button class="ghost" id="enStopBtn">⏹ 정지</button>
            <span class="muted">속도</span>
            <select id="enRate">
              <option value="0.5">0.5×</option><option value="0.8">0.8×</option><option value="1" selected>1.0×</option><option value="1.25">1.25×</option></select>
            ${ENMODE === "picture" ? `<span class="muted">단계</span>
              <select id="enLevel" style="width:96px">${Array.from({ length: picCount() }, (_, i) => i + 1).map((l) => `<option value="${l}" ${ENLEVEL === l ? "selected" : ""}>${l}단계</option>`).join("")}</select>
              <span class="muted">${LEVEL_HINT[ENLEVEL] || ""}</span>
              <label class="tag" style="margin-left:auto" title="체크하면 아래 영어·한글 글자가 모자이크로 가려집니다">🙈 <input type="checkbox" id="enPicMask" style="width:auto" ${ENPICMASK ? "checked" : ""}> 글자 가리기</label>` : ""}
            ${ENMODE === "read" ? `<label class="tag" style="margin-left:auto" title="체크하면 아래 번역(한글)이 모자이크로 가려집니다">🙈 <input type="checkbox" id="enReadMask" style="width:auto" ${ENREADMASK ? "checked" : ""}> 번역 가리기</label>` : ""}
          </div>
          <div class="row" style="margin-top:8px">
            <button class="primary" id="enRecStart" ${recReady ? "" : "disabled"}>🎙 녹음 시작</button>
            <button class="ghost" id="enRecStop" disabled>■ 정지</button>
            <button class="primary" id="enRecSend" disabled>📤 전송&분석</button>
            ${recReady ? `<span class="muted" style="margin-left:auto">채점 프로필</span><select id="enProfile" style="width:96px">${profOpts}</select>` : ""}
          </div>
          <div class="muted" id="enRecState" style="margin-top:4px">${recHint}</div>
          ${ENMODE === "picture" && recReady ? `<div class="row" style="margin-top:6px"><span class="muted">채점 참고</span>
            <select id="enRefMode" style="width:190px">
              <option value="full" ${ENREFMODE === "full" ? "selected" : ""}>AI 설명 전문</option>
              <option value="short" ${ENREFMODE === "short" ? "selected" : ""}>짧은 목표 문장</option>
              <option value="free" ${ENREFMODE === "free" ? "selected" : ""}>자유 말하기 (참고 없음)</option>
            </select></div>` : ""}
          <div id="enResult" style="margin-top:8px"></div>
          <div id="enHistory" style="margin-top:8px"></div>
        </div>
        <div class="card"><h3>게이미피케이션</h3>
          <div>${gam.all.map((g) => `<span class="tag">프로필 ${g.profile_id} · Lv.${g.level} · ${g.points}pt</span>`).join(" ") || "<span class='muted'>기록 없음</span>"}</div></div>
      </div>
      <div class="card"><h3>📚 시리즈 / 책</h3><div id="enTree">${renderTree()}</div></div>
    </div>`;
  const stage = $("#enStage");
  const img = p.image_path ? `<img class="thumb" style="width:auto;max-width:100%;max-height:320px;height:auto;object-fit:contain" src="${API}/english/pages/${p.id}/image">` : "";
  if (ENMODE === "picture") {
    stage.innerHTML = img + `<div class="muted" style="margin-top:6px">사진을 보고 영어로 말해 보세요.</div><div id="enPicText" style="margin-top:8px"></div>`;
    loadPictureDesc(p, stage);
  } else {
    stage.innerHTML = img + `<div class="kid-cover" style="font-size:20px;line-height:${lhOf(_cfg.en_line_height)}">${nl2br(p.ocr_text || "(빈 페이지)")}</div>` +
      `<div id="enReadKo" class="muted" style="margin-top:6px;font-size:${koFs()}px;line-height:${lhOf(_cfg.en_ko_line_height, 1.8)}">${nl2br(p.translation || "")}</div>`;
    applyReadMask();
  }
  bindTree();
  $("#enPrev").onclick = () => {
    if (inBookIdx <= 0) { if (!_cfg.en_wrap_pages) return; ENPAGE = list.indexOf(bookList[bookList.length - 1]); }
    else ENPAGE = list.indexOf(bookList[inBookIdx - 1]);
    enLearn();
  };
  $("#enNext").onclick = () => {
    if (inBookIdx >= bookList.length - 1) { if (!_cfg.en_wrap_pages) return; ENPAGE = list.indexOf(bookList[0]); }
    else ENPAGE = list.indexOf(bookList[inBookIdx + 1]);
    enLearn();
  };
  $("#enPlayBtn").onclick = async () => {
    const sel = parseFloat($("#enRate").value) || 1;   // 화면 표시 속도 — 서버가 속도별 mp3를 네이티브 합성해 서빙(2026-12-22)
    // 브라우저 TTS 폴백용 체감 속도 — 서버 rate 매핑(_tts_rate_for)과 동일 규칙: 1.0×=자연의 75%, 클램프 [-50%,+25%]
    const ratePct = Math.max(-50, Math.min(25, Math.round((sel * 0.75 - 1) * 100)));
    const eff = 1 + ratePct / 100;
    const voice = _cfg.en_tts_voice === "male" ? "male" : "female";
    if (ENMODE === "picture") {
      const d = await getPictureDesc(p.id, ENLEVEL);   // 캐시/생성
      const box = stage.querySelector("#enPicText");
      if (d && box) box.innerHTML = d.text_en ? `<div class="kid-cover" style="font-size:20px;line-height:${lhOf(_cfg.en_line_height)}">${nl2br(d.text_en)}</div>` + (d.text_ko ? `<div class="muted" style="margin-top:4px;font-size:${koFs()}px;line-height:${lhOf(_cfg.en_ko_line_height)}">${nl2br(d.text_ko)}</div>` : "") + `<div class="muted" style="margin-top:4px">${d.cached ? "저장된 설명(캐시)" : "AI가 생성해 저장함"}</div>` : "";
      applyPicMask();
      if (d && d.text_en) {
        // 재생 배속(playbackRate) 없음 — mp3가 속도별 네이티브 합성(타임스트레칭 아티팩트 제거). 변형 합성 실패 시 브라우저 TTS.
        const la = new Audio(`${API}/english/pages/${p.id}/audio-level/${ENLEVEL}?rate=${sel}&t=${Date.now()}`);
        window._enAudio = la;
        la.play().catch(() => speakText(d.text_en, eff, voice));
        return;
      }
    }
    const a = new Audio(`${API}/english/pages/${p.id}/audio?rate=${sel}&t=${Date.now()}`);
    window._enAudio = a;
    a.play().catch(() => speakText(p.ocr_text || "", eff, voice));
  };
  if ($("#enStopBtn")) $("#enStopBtn").onclick = () => {
    try { if (window._enAudio) { window._enAudio.pause(); window._enAudio.currentTime = 0; } } catch (e) {}
    try { window.speechSynthesis && speechSynthesis.cancel(); } catch (e) {}
  };
  if ($("#enLevel")) $("#enLevel").onchange = (ev) => { ENLEVEL = parseInt(ev.target.value, 10); enLearn(); };
  if ($("#enPicMask")) $("#enPicMask").onchange = (ev) => { ENPICMASK = ev.target.checked; applyPicMask(); };
  if ($("#enReadMask")) $("#enReadMask").onchange = (ev) => { ENREADMASK = ev.target.checked; applyReadMask(); };
  // 제자리 3버튼 녹음(새창 없음): 시작 → (무음 3초 자동 정지 | ■ 정지) → 전송&분석(WAV 업로드)
  $("#enRecStart").onclick = async () => {
    if (ENREC) return;
    ENBLOB = null;
    const sb = $("#enRecSend"); if (sb) sb.disabled = true;
    ENREC = createMicRecorder({
      onState: () => {
        const box = $("#enRecState");
        if (box) { box.textContent = "● 녹음 중… (■ 정지 버튼, 또는 무음 3초 지속 시 자동 정지)"; box.style.color = "var(--warn)"; }
        const b1 = $("#enRecStart"); if (b1) b1.disabled = true;
        const b2 = $("#enRecStop"); if (b2) b2.disabled = false;
      },
      onError: (msg) => {
        const box = $("#enRecState");
        if (box) { box.innerHTML = msg; box.style.color = "var(--warn)"; }
        ENREC = null;
        const b1 = $("#enRecStart"); if (b1) b1.disabled = false;
        const b2 = $("#enRecStop"); if (b2) b2.disabled = true;
      },
      onDone: (blob, secs, auto) => {
        ENBLOB = blob; ENREC = null;
        const box = $("#enRecState");
        if (box) {
          box.textContent = (auto ? "🔇 무음 감지 — " : "") + `녹음 완료 (${secs.toFixed(1)}초 · ${Math.round(blob.size / 1024)}KB) — 📤 전송&분석을 누르세요`;
          box.style.color = "var(--ok)";
        }
        const b1 = $("#enRecStart"); if (b1) b1.disabled = false;
        const b2 = $("#enRecStop"); if (b2) b2.disabled = true;
        const b3 = $("#enRecSend"); if (b3) b3.disabled = false;
      },
    });
    await ENREC.start();
  };
  $("#enRecStop").onclick = () => { if (ENREC) ENREC.stop(false); };
  if ($("#enProfile")) $("#enProfile").onchange = (ev) => { ENPROFILE = parseInt(ev.target.value, 10) || null; };
  if ($("#enRefMode")) $("#enRefMode").onchange = (ev) => { ENREFMODE = ev.target.value; };
  $("#enRecSend").onclick = () => sendAssess(p, st);
  loadHistory(p);   // 지난 시도 이력(재생·정지·삭제)
}

// ── 녹음 채점: 전송&분석 / 결과 카드 / 이력(재생·정지·삭제) ──────────
async function sendAssess(p, st) {
  const box = $("#enResult");
  if (!box || !ENBLOB) return;
  // 참고 텍스트 결정(모드·선택에 따라)
  let ref = "", refLabel = "";
  if (ENMODE === "picture") {
    if (ENREFMODE === "free") { ref = ""; refLabel = "자유 말하기"; }
    else if (ENREFMODE === "short") {
      box.innerHTML = `<div class="muted">짧은 목표 문장을 만드는 중…</div>`;
      try {
        const r = await post("/english/target-sentence", { page_id: p.id, level: ENLEVEL });
        ref = r.sentence || ""; refLabel = "목표 문장";
      } catch (e) {
        box.innerHTML = `<div class="muted" style="color:var(--warn)">목표 문장을 만들 수 없어요: ${esc(e.message || e)}<br>'AI 설명 전문' 또는 '자유 말하기'로 시도해 보세요.</div>`;
        return;
      }
      if (!ref) { box.innerHTML = `<div class="muted" style="color:var(--warn)">목표 문장이 비어 있어요.</div>`; return; }
    } else {
      const d = await getPictureDesc(p.id, ENLEVEL);
      ref = (d && d.text_en) || ""; refLabel = "AI 설명";
      if (!ref.trim()) {
        box.innerHTML = `<div class="muted" style="color:var(--warn)">AI 설명이 아직 없어요 — '🔊 AI가 읽어주기'를 먼저 눌러 설명을 생성하세요.</div>`;
        return;
      }
    }
  } else {
    ref = p.ocr_text || ""; refLabel = "페이지 원문";
    if (!ref.trim()) { box.innerHTML = `<div class="muted" style="color:var(--warn)">페이지 영어 원문이 없어요 — 자료관리에서 텍스트(OCR)를 확인하세요.</div>`; return; }
  }
  box.innerHTML = `<div class="muted">📨 분석 중… (${esc(refLabel)} 기준 — Azure 채점은 몇 초 걸릴 수 있어요)</div>`;
  const sb = $("#enRecSend"); if (sb) sb.disabled = true;
  try {
    const fd = new FormData();
    fd.append("file", ENBLOB, "rec.wav");
    fd.append("reference_text", ref);
    fd.append("mode", ENMODE);
    fd.append("page_id", p.id);
    fd.append("level", ENLEVEL || 0);
    if (ENPROFILE) fd.append("profile_id", ENPROFILE);
    const r = await api("/english/assess", { method: "POST", body: fd });
    renderAssessResult(r, ref, refLabel);
    ENBLOB = null;
    const stBox = $("#enRecState");
    if (stBox) { stBox.textContent = "✅ 분석 완료 — 🎙 녹음 시작으로 다시 녹음할 수 있어요."; stBox.style.color = ""; }
    loadHistory(p);
  } catch (e) {
    box.innerHTML = `<div class="muted" style="color:var(--warn)">분석 실패: ${esc(e.message || e)}</div>`;
  } finally {
    const sb2 = $("#enRecSend"); if (sb2) sb2.disabled = !ENBLOB;
  }
}

// ── 발음 결과 공용 렌더(결과 카드/이력 상세 📊) — 4차원 막대 + 단어별 ErrorType 색 칩(🔍 음소별 점수) ──
function paBars(s) {
  const bar = (label, v) => v == null ? "" :
    `<div style="display:flex;align-items:center;gap:8px;margin-top:4px">
      <span class="muted" style="width:70px;font-size:13px">${label}</span>
      <div style="flex:1;height:10px;background:#eee;border-radius:5px;overflow:hidden"><div style="width:${Math.max(0, Math.min(100, v))}%;height:100%;background:${v >= 80 ? "#a8d5ba" : v >= 60 ? "#ffe0a3" : "#f4b8b0"}"></div></div>
      <b style="width:34px;text-align:right;font-size:13px">${v}</b>
    </div>`;
  const hasBars = s.accuracy != null || s.fluency != null || s.completeness != null || s.prosody != null;
  return hasBars
    ? `<div style="margin-top:8px">${bar("발음 정확도", s.accuracy)}${bar("유창함", s.fluency)}${bar("완전성", s.completeness)}${bar("억양·리듬", s.prosody)}</div>` : "";
}
function paWordChips(words) {
  const wordColor = (w) => {
    const e = w.error || "None";
    if (e === "Mispronunciation") return "#f4b8b0";
    if (e === "Omission" || e === "Insertion") return "#e0e0e0";
    if (e === "UnexpectedBreak" || e === "MissingBreak" || e === "Monotone") return "#ffe0a3";
    const a = w.accuracy;
    if (a == null) return "#c8e6c9";
    return a >= 80 ? "#c8e6c9" : a >= 60 ? "#ffe0a3" : "#f4b8b0";
  };
  return (words || []).length
    ? `<div style="margin-top:8px;line-height:2.1">${(words || []).map((w) => {
        const ph = (w.phonemes || []).length
          ? ` <details style="display:inline"><summary style="display:inline;cursor:pointer;font-size:11px">🔍</summary><div style="margin-top:2px">${w.phonemes.map((pp) => `<span class="tag" style="font-size:11px;background:${(pp.accuracy ?? 100) >= 80 ? "#c8e6c9" : (pp.accuracy ?? 0) >= 60 ? "#ffe0a3" : "#f4b8b0"}">${esc(pp.phoneme)} ${pp.accuracy ?? "-"}</span>`).join(" ")}</div></details>`
          : "";
        return `<span class="tag" style="background:${wordColor(w)}" title="${esc(w.error)}${w.accuracy != null ? " " + w.accuracy : ""}">${esc(w.word)}${w.accuracy != null ? ` <b>${w.accuracy}</b>` : ` <span style="font-size:11px">${esc(w.error)}</span>`}</span>${ph}`;
      }).join(" ")}</div>
      <div class="muted" style="font-size:12px;margin-top:2px">초록=좋음 · 노랑=어색함 · 빨강=오발음 · 🔍=음소별 점수</div>` : "";
}

function renderAssessResult(r, ref, refLabel) {
  const box = $("#enResult");
  if (!box) return;
  const s = r.scores || {};
  const pron = s.pron;
  const isAzure = r.source === "azure";
  // 종합 점수 배지(PronScore) + 부여 포인트
  let badge = "";
  if (pron != null) {
    const face = pron >= 90 ? "🌟" : pron >= 70 ? "👍" : "💪";
    const bg = pron >= 90 ? "#ffe9a8" : pron >= 70 ? "#c8e6c9" : "#ffccbc";
    badge = `<div style="display:flex;align-items:center;gap:10px">
      <div style="width:64px;height:64px;border-radius:50%;background:${bg};display:flex;align-items:center;justify-content:center;font-size:22px;font-weight:700">${pron}</div>
      <div><div style="font-size:17px">${face} ${pron}점${isAzure ? "" : " (참조 점수)"}</div>
      <div class="muted" style="font-size:12px">${isAzure ? "Azure 발음 평가" : "STT 비교 참조 점수 — 대략적인 추정이에요"}</div></div>
      ${r.awarded ? `<span class="tag" style="margin-left:auto">🎉 +${r.awarded}pt</span>` : ""}
    </div>`;
  }
  // 4차원 막대 + 단어 칩(🔍 음소별 점수) — 이력 상세 📊와 공용 렌더(paBars/paWordChips)
  const bars = paBars(s);
  const chips = paWordChips(r.words || []);
  const rec = r.recognized ? `<div class="muted" style="margin-top:8px;font-size:13px">🗣 인식된 말: "${esc(r.recognized)}"</div>` : "";
  const fb = r.feedback ? `<div style="margin-top:8px;padding:8px 10px;background:#fdf6e3;border-radius:8px;font-size:${_cfg.en_fb_font_size || 18}px;line-height:${lhOf(_cfg.en_fb_line_height)}">🤖 ${nl2br(r.feedback)}</div>` : "";
  // AI 피드백 생성 실패(템플릿 폴백) → 경고 표시 — API 오류를 조용히 삼키지 않음(2026-12-22)
  const fbWarn = (r.feedback && r.fb_engine === "template")
    ? `<div class="muted" style="margin-top:6px;font-size:12px;color:var(--warn)">⚠ AI 피드백 생성 실패 — 기본 템플릿 피드백이에요. 설정 → 영어 → LLM(따라읽기) 엔진·AI 응답 대기시간을 확인하세요.</div>` : "";
  const note = (!isAzure && r.note) ? `<div class="muted" style="margin-top:6px;font-size:12px">참고: ${esc(r.note)}</div>` : "";
  box.innerHTML = `<div class="card" style="background:#fffdf5">${badge}${bars}${chips}${rec}${fb}${fbWarn}${note}
    <div class="row" style="margin-top:8px"><button class="ghost" id="enAgainRec">🎙 다시 녹음</button></div></div>`;
  const ar = $("#enAgainRec");
  if (ar) ar.onclick = () => {
    ENBLOB = null;
    const sb = $("#enRecSend"); if (sb) sb.disabled = true;
    const stBox = $("#enRecState");
    if (stBox) { stBox.textContent = "다시 녹음할 준비 — 🎙 녹음 시작을 누르세요."; stBox.style.color = ""; }
    const b1 = $("#enRecStart"); if (b1) b1.disabled = false;
  };
}

// 이력 상세(📊) — Azure 결과 JSON(detail 컬럼) 유무 + 패널 렌더(paBars/paWordChips 공용)
function hasDet(a) {
  const d = a.detail || {};
  return (d.words || []).length > 0 || Object.values(d.scores || {}).some((v) => v != null);
}
function detPanel(a) {
  const d = a.detail || {};
  const dims = Object.values(d.scores || {}).some((v) => v != null);
  return `<div data-detbox="${a.id}" class="att-det" style="display:none;padding:6px 10px;background:#fbf7ee;border-radius:8px">
    ${a.reference_text ? `<div class="muted" style="font-size:12px">🎯 기준 문장: ${esc(a.reference_text)}</div>` : ""}
    ${dims ? paBars(d.scores || {}) : ""}
    ${paWordChips(d.words || [])}
    ${(d.bad_words || []).length ? `<div class="muted" style="font-size:12px;margin-top:2px">연습 단어: ${esc(d.bad_words.join(", "))}</div>` : ""}
    ${a.source !== "azure" && (d.pa_reason || d.stt_error) ? `<div class="muted" style="font-size:12px;margin-top:2px">참고: ${esc(d.pa_reason || d.stt_error)}</div>` : ""}
    ${d.feedback_source === "template" ? `<div class="muted" style="font-size:12px;margin-top:2px;color:var(--warn)">⚠ 템플릿 피드백 (AI 생성 실패)</div>` : ""}
  </div>`;
}

async function loadHistory(p) {
  const box = $("#enHistory");
  if (!box) return;
  let rows = [];
  try { rows = (await api(`/english/attempts?page_id=${p.id}&limit=10`)).attempts || []; }
  catch (e) { box.innerHTML = ""; return; }
  if (!rows.length) { box.innerHTML = ""; return; }
  box.innerHTML = `<div class="card"><h3>📜 지난 시도 (${rows.length})</h3>` +
    rows.map((a) => `<div style="padding:4px 0;--fb-fs:${_cfg.en_fb_font_size || 18}px">
      <div class="row att-row">
        <span class="muted att-date">${esc((a.created_at || "").slice(5, 16).replace("T", " "))}</span>
        <span class="tag" style="font-size:12px">${a.mode === "picture" ? "🖼" : "📖"} ${a.source === "azure" ? "Azure" : "참조"}</span>
        <b class="att-score">${a.score != null ? a.score + "점" : "-"}</b>
        <span class="muted att-text" title="${esc(a.recognized_text || "")}">${esc(a.recognized_text || "(인식 없음)")}</span>
        ${a.has_audio ? `<button class="ghost" data-play="${a.id}" title="재생">▶</button><button class="ghost" data-stop title="정지">■</button>` : ""}
        ${hasDet(a) ? `<button class="ghost" data-det="${a.id}" title="Azure 상세 결과(차원 점수·단어별)">📊</button>` : ""}
        <button class="ghost" data-del="${a.id}" title="삭제">✕</button>
      </div>
      ${a.correction ? `<div data-fb class="att-fb" title="클릭하면 전체 보기/접기" style="font-size:${_cfg.en_fb_font_size || 18}px;line-height:${lhOf(_cfg.en_fb_line_height)}">💬 ${esc(a.correction)}</div>` : ""}
      ${hasDet(a) ? detPanel(a) : ""}
    </div>`).join("") + `</div>`;
  box.querySelectorAll("[data-play]").forEach((b) => b.onclick = () => playAttempt(b.dataset.play));
  box.querySelectorAll("[data-stop]").forEach((b) => b.onclick = () => stopAudio());
  box.querySelectorAll("[data-del]").forEach((b) => b.onclick = async () => {
    if (!confirm("이 시도 이력을 삭제할까요? (녹음 파일도 함께 삭제돼요)")) return;
    try { await api(`/english/attempts/${b.dataset.del}`, { method: "DELETE" }); loadHistory(p); }
    catch (e) { alert("삭제 실패: " + (e.message || e)); }
  });
  // 피드백 행 — 2줄 클램프(줄바꿈 발생, 카드 가로 신장 방지) — 클릭하면 전체 보기 / 다시 클릭하면 접기
  box.querySelectorAll("[data-fb]").forEach((el) => el.onclick = () => {
    const exp = el.dataset.exp === "1";
    el.dataset.exp = exp ? "" : "1";
    el.style.display = exp ? "-webkit-box" : "block";
    el.style.webkitLineClamp = exp ? "2" : "none";
  });
  // 📊 상세 패널 토글(4차원 막대·단어 칩·기준 문장) — data-det/data-detbox(다른 컨트롤과 속성 분리)
  box.querySelectorAll("[data-det]").forEach((b) => b.onclick = () => {
    const p = box.querySelector(`[data-detbox="${b.dataset.det}"]`);
    if (p) p.style.display = p.style.display === "none" ? "block" : "none";
  });
}

function playAttempt(id) {
  try { if (_attemptAudio) { _attemptAudio.pause(); _attemptAudio = null; } } catch (e) {}
  _attemptAudio = new Audio(`${API}/english/attempts/${id}/audio`);
  _attemptAudio.play().catch(() => {});
}
function stopAudio() {
  try { if (_attemptAudio) { _attemptAudio.pause(); _attemptAudio = null; } } catch (e) {}
}

// 그림 보고 말하기: 단계별 AI 설명(서버 캐시 우선)
async function getPictureDesc(pageId, level) {
  try { return await api(`/english/describe?page_id=${pageId}&level=${level}`); } catch (e) { return null; }
}
async function loadPictureDesc(p, stage) {
  const box = stage.querySelector("#enPicText");
  if (!box) return;
  let d = null;
  try { d = await api(`/english/describe?page_id=${p.id}&level=${ENLEVEL}`); } catch (e) {}
  if (d && d.text_en) {
    box.innerHTML = `<div class="kid-cover" style="font-size:20px;line-height:${lhOf(_cfg.en_line_height)}">${nl2br(d.text_en)}</div>` +
      (d.text_ko ? `<div class="muted" style="margin-top:4px;font-size:${koFs()}px;line-height:${lhOf(_cfg.en_ko_line_height)}">${nl2br(d.text_ko)}</div>` : "") +
      `<div class="muted" style="margin-top:4px">${d.cached ? "저장된 설명(캐시)" : "AI가 생성해 저장함"}</div>`;
  } else {
    box.innerHTML = `<div class="muted" style="margin-top:6px">사진을 보고 영어로 말해 보세요. "🔊 AI가 읽어주기"를 누르면 ${ENLEVEL}단계 설명을 만들어 저장합니다.</div>`;
  }
  applyPicMask();
}
// 그림 모드: 영어·한글 글자 모자이크 가리기 토글(ENPICMASK — 체크박스 "글자 가리기")
function applyPicMask() {
  const box = document.querySelector("#enPicText");
  if (box) box.classList.toggle("en-pic-mask", ENPICMASK);
}
// 따라읽기 모드: 번역(한글) 모자이크 가리기 토글(ENREADMASK — 체크박스 "번역 가리기")
function applyReadMask() {
  const box = document.querySelector("#enReadKo");
  if (box) box.classList.toggle("en-pic-mask", ENREADMASK);
}
// ── 모드 C: 단어장 — 검색·저장·A/B/C 트리·단어 학습 ──
async function enVocab(st) {
  const vocab = await api("/english/vocabulary");
  const body = $("#enModeBody");
  if (!body) return;   // await 중 화면 이탈 — DOM이 사라짐 (null 오류 방지)
  const words = vocab.vocabulary || [];
  const groups = {};
  for (const w of words) {
    const ch = ((w.word || "?").trim().charAt(0) || "?").toUpperCase();
    (groups[ch] = groups[ch] || []).push(w);
  }
  const keys = Object.keys(groups).sort();
  const tree = keys.map((k) => {
    const open = ENVOPEN[k] === true;   // 기본 접힘
    return `<div style="margin-top:4px"><button class="ghost" data-vgrp="${k}" style="padding:2px 4px;text-align:left;overflow-wrap:anywhere">${open ? "▾" : "▸"} ${esc(k)} <span class="muted">(${groups[k].length})</span></button>` +
      (open ? groups[k].slice().sort((a, b) => (a.word || "").localeCompare(b.word || "")).map((w) => `<div style="margin-left:12px"><button class="ghost" data-vocab="${w.id}" style="padding:1px 4px;text-align:left;overflow-wrap:anywhere;${ENVSEL === w.id ? "color:var(--accent)" : ""}">${esc(w.word)}</button></div>`).join("") : "") + `</div>`;
  }).join("") || "<div class='muted'>저장한 단어가 없습니다.</div>";
  body.innerHTML = `
    <div class="en-study2">
      <div>
        <div class="card"><h3>📖 단어 사전</h3>
          <div class="row"><input class="grow" id="enDictQ" placeholder="한글 또는 영어 (예: 요구하다 / require)"><button class="primary" id="enDictGo">검색</button></div>
          <div id="enDictRes" style="margin-top:8px"></div>
        </div>
        <div class="card" style="margin-top:12px" id="enStudy"></div>
      </div>
      <div class="card"><h3>📓 단어장</h3>${tree}</div>
    </div>`;
  body.querySelectorAll("[data-vgrp]").forEach((b) => b.onclick = () => { const k = b.dataset.vgrp; ENVOPEN[k] = ENVOPEN[k] !== true; enLearn(); });
  body.querySelectorAll("[data-vocab]").forEach((b) => b.onclick = () => { ENVSEL = parseInt(b.dataset.vocab, 10); enLearn(); });
  $("#enDictQ").onkeydown = (ev) => { if (ev.key === "Enter") dictSearch(); };
  $("#enDictGo").onclick = () => dictSearch();
  await renderStudy(words.find((w) => w.id === ENVSEL));

  async function dictSearch() {
    const q = $("#enDictQ").value.trim(); if (!q) return;
    $("#enDictRes").innerHTML = `<div class="muted">검색 중…</div>`;
    try {
      const d = await api(`/english/dict?q=${encodeURIComponent(q)}`);
      if (!d.entries.length && !d.en_defs.length) {
        $("#enDictRes").innerHTML = `<div class="muted">결과 없음${d.llm_reason === "no_llm" ? " — 설정→영어에서 LLM 키를 넣으세요" : ""}</div>`;
        return;
      }
      const fromKorean = !!(d.entries[0] && d.entries[0].term_en);
      const rows = d.entries.map((en) => {
        const w = en.term_en || q;
        return `<div class="card" style="margin:6px 0">
          <div class="row"><b>${esc(w)}</b> <span class="tag">${esc(en.pos || "")}</span>
            <button class="ghost" data-savew="${esc(w)}" style="margin-left:auto">＋ 저장</button></div>
          <div>${esc(en.meaning_ko || "")}</div>
          ${en.example_en ? `<div class="muted" style="margin-top:2px">e.g. ${esc(en.example_en)}${en.example_ko ? " — " + esc(en.example_ko) : ""}</div>` : ""}</div>`;
      }).join("");
      const edef = d.en_defs.length ? `<div class="card" style="margin:6px 0"><div class="muted">영영 (dictionaryapi.dev)</div>${d.en_defs.map((x) => `<div><span class="tag">${esc(x.pos)}</span> ${esc(x.definition)}</div>`).join("")}</div>` : "";
      $("#enDictRes").innerHTML = rows + edef;
      $("#enDictRes").querySelectorAll("[data-savew]").forEach((b) => b.onclick = async () => {
        const w = b.dataset.savew;
        let meanings, endefs;
        if (fromKorean) {
          const e = d.entries.find((x) => (x.term_en || "") === w) || d.entries[0];
          meanings = [{ meaning: e.meaning_ko || "", example_en: e.example_en || "", example_ko: e.example_ko || "", pos: e.pos || "" }];
          endefs = [];   // 영영은 저장 후 detail 로 채움(dictionaryapi)
        } else {
          meanings = d.entries.map((e) => ({ meaning: e.meaning_ko || "", example_en: e.example_en || "", example_ko: e.example_ko || "", pos: e.pos || "" }));
          endefs = d.en_defs || [];
        }
        const r = await post("/english/vocabulary", { word: w, meaning: (meanings[0] || {}).meaning || "", meanings, en_defs: endefs });
        try { await api(`/english/vocabulary/${r.id}/detail`); } catch (e) {}
        ENVSEL = r.id;
        enLearn();
      });
    } catch (e) { $("#enDictRes").innerHTML = `<div class="muted">검색 실패</div>`; }
  }

  async function renderStudy(w) {
    const box = $("#enStudy");
    if (!w) { box.innerHTML = `<div class="muted">단어장에서 단어를 선택하세요.</div>`; return; }
    let det;
    try { det = await api(`/english/vocabulary/${w.id}/detail`); } catch (e) { det = { word: w.word, meanings: [], en_defs: [] }; }
    box.innerHTML = `<div class="row" style="justify-content:space-between">
        <h3 style="margin:0">📝 단어 학습</h3>
        <button class="ghost" id="enVPlay">🔊 재생</button></div>
      <div style="font-size:24px;margin:8px 0">${esc(det.word)}</div>
      <label class="tag"><input type="checkbox" id="enVBlind" style="width:auto" ${ENVBLIND ? "checked" : ""}> 뜻 가리기</label>
      <div id="enVBody" class="${ENVBLIND ? "blind" : ""}" style="margin-top:8px">
        <div class="muted">영영</div>
        <ol>${(det.en_defs || []).map((x) => `<li>${x.pos ? `<span class="tag">${esc(x.pos)}</span> ` : ""}${esc(x.definition || "")}${x.example ? `<div class="muted">${esc(x.example)}</div>` : ""}</li>`).join("") || "<li class='muted'>없음</li>"}</ol>
        <div class="muted">영한</div>
        <ol>${(det.meanings || []).map((x) => `<li>${esc(x.meaning || "")}${x.example_en ? `<div class="muted">${esc(x.example_en)}${x.example_ko ? " — " + esc(x.example_ko) : ""}</div>` : ""}</li>`).join("") || "<li class='muted'>없음</li>"}</ol>
      </div>`;
    $("#enVPlay").onclick = () => { try { const u = new SpeechSynthesisUtterance(det.word); u.lang = "en-US"; speechSynthesis.speak(u); } catch (e) {} };
    $("#enVBlind").onchange = (ev) => { ENVBLIND = ev.target.checked; $("#enVBody").classList.toggle("blind", ENVBLIND); };
  }
}

// 브라우저 TTS 폴백 — 서버 TTS 음성이 없을 때도 읽어준다(AI가 읽어주기).
function speakText(text, rate, voice) {
  try {
    const s = (text || "").replace(/\s+/g, " ").trim();
    if (!s || !window.speechSynthesis) return;
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(s);
    u.lang = "en-US"; u.rate = Math.max(0.1, rate || 1);
    try {
      const want = voice === "male" ? /male|guy|david|mark|george|fred|daniel|james/i : /female|zira|samantha|victoria|susan|aria|jenny|heami|sunhi/i;
      const vs = speechSynthesis.getVoices().filter((v) => /^en/i.test(v.lang));
      const pick = vs.find((v) => want.test(v.name));
      if (pick) u.voice = pick;
    } catch (e) {}
    speechSynthesis.speak(u);
  } catch (e) {}
}
