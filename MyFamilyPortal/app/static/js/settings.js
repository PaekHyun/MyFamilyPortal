// ── 설정 ─────────────────────────────────────
import { $, api, post, del, el, esc, lhOf, today, view } from "./core.js";

let _setTab = "general";
const SET_MODULES = [
  ["general", "일반"], ["calendar", "캘린더"], ["kid", "아이 일기"], ["parents", "부모 일기"],
["board", "게시판"], ["notes", "노트"], ["trips", "여행"], ["storage", "저장소"],
];
// 이모지 모음 — 클릭하면 아래 입력창에 넣어요(입력창에서는 복사·붙여넣기도 가능)
const EMOJI_PALETTE = ("👨 👩 🧑 👶 👦 👧 🧒 👪 🤱 👴 👵 🦸 🧚 🎀 🐶 🐱 🐰 🦊 🐻 🐼 🐨 🦁 🐷 🐮 🐸 🐵 " +
  "🦋 🐝 🐢 🦄 🐳 🐬 🐥 🦉 🌸 🌻 🌷 🌹 🍀 🌈 ⭐ 🌟 ☀️ 🌙 ❄️ 🍎 🍓 🍉 🍰 🍪 🎈 🎁 🧸 ⚽ 🚗 ✈️ 🚀 🏠 " +
  "🎨 ✏️ 📝 📚 🎵 ❤️ 🧡 💛 💙 💜 🖍 📔 📖").split(" ");
const emojiPickerHtml = (inputId) =>
  `<div style="display:flex;flex-wrap:wrap;gap:2px;margin-top:6px">` +
  EMOJI_PALETTE.map((e) => `<button class="ghost" data-emo="${e}" data-emo-target="${inputId}" title="클릭하면 입력창에 넣어요" style="padding:1px 5px;font-size:15px">${e}</button>`).join("") + `</div>`;
const bindEmojiPickers = () => {
  document.querySelectorAll("[data-emo]").forEach((b) => {
    b.onclick = () => { const t = document.getElementById(b.dataset.emoTarget); if (t) { t.value = b.dataset.emo; t.focus(); } };
  });
};
async function _putSettings(obj) {
  return api("/settings", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(obj) });
}
export async function viewSettings() {
  if (window._nasPoll) { clearInterval(window._nasPoll); window._nasPoll = null; }
  const v = view();
  const st = await api("/settings");
  v.innerHTML = `
    <div class="card" style="margin-bottom:12px"><h3 style="margin:0">⚙️ 설정</h3></div>
    <div class="row" style="margin-bottom:12px" id="setTabs"></div>
    <div id="setBody"></div>`;
  const tabs = $("#setTabs");
  const body = $("#setBody");
  if (!tabs || !body) return;   // await 중 다른 화면으로 들어가면 DOM이 사라짐 — null 오류 방지
  for (const [k, label] of SET_MODULES) {
    const b = el(`<button class="${k === _setTab ? "active" : ""}">${label}</button>`);
    b.onclick = () => { _setTab = k; viewSettings(); };
    tabs.appendChild(b);
  }
  if (_setTab === "general") {
    body.innerHTML = `<div class="card"><h3>💾 설정 파일 (JSON) — 다른 PC에서 똑같이 사용</h3>
      <div class="muted">설정은 서버 데이터베이스의 <b>settings 테이블(data/portal.db)</b>에 저장됩니다. 비밀값(API 키)은 <b>data/secrets/_cred_key.json</b> 파일에 따로 저장되며(git 제외) 내보내기에 <b>포함되지 않습니다</b>. 내보내기 파일은 <b>브라우저 다운로드 폴더</b>(기록: Ctrl+J)에 저장됩니다.</div>
      <div class="row" style="margin-top:10px">
        <button class="primary" id="setExport">💾 JSON으로 내보내기</button>
        <button class="ghost" id="setImportBtn">📥 JSON 불러오기</button>
        <input type="file" id="setImportFile" accept=".json,application/json" style="display:none" /></div>
      <div id="setFileMsg" class="muted" style="margin-top:8px"></div>
      <hr style="border:0;border-top:1px dashed var(--line);margin:14px 0">
      <div class="muted"><b>다른 PC 사용법:</b> ① 여기서 JSON 내보내기 → 파일 복사 ② 다른 PC에서 설정 → 일반 → JSON 불러오기 ③ API 키는 <code>data/secrets/_cred_key.json</code> 파일도 함께 복사(또는 설정 화면에서 재입력) ④ 서버 재시작.</div></div>`;
    $("#setExport").onclick = async () => {
      try {
        const d = await api("/settings/export");
        const fname = `myfamilyportal-settings-${today()}.json`;
        const blob = new Blob([JSON.stringify(d, null, 2)], { type: "application/json" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = fname;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 5000);
        $("#setFileMsg").textContent = `⬇ ${fname} — 브라우저 다운로드 폴더에 저장됩니다(다운로드 기록: Ctrl+J). 설정 ${Object.keys(d.settings || {}).length}개 포함, API 키는 제외.`;
      } catch (e) { $("#setFileMsg").textContent = "내보내기 실패: " + (e.message || e); }
    };
    $("#setImportBtn").onclick = () => $("#setImportFile").click();
    $("#setImportFile").onchange = async (ev) => {
      const f = ev.target.files && ev.target.files[0];
      if (!f) return;
      try {
        const d = JSON.parse(await f.text());
        const r = await api("/settings/import", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(d) });
        let m = `불러오기 완료: 설정 ${r.applied}개 적용됨.`;
        if (r.failed && r.failed.length) m += ` — 실패 ${r.failed.length}개: ` + r.failed.map((x) => `${x.key} (${x.error})`).join(", ");
        $("#setFileMsg").textContent = m;
      } catch (e) { $("#setFileMsg").textContent = "불러오기 실패: " + (e.message || e); }
      ev.target.value = "";
    };
  } else if (_setTab === "calendar") {
    const cur = st.sync_minutes || 10;
    let opts = "";
    for (let m = 5; m <= 120; m += 5) opts += `<option value="${m}" ${m === cur ? "selected" : ""}>${m}분</option>`;
    body.innerHTML = `<div class="card"><h3>캘린더 · 구글 동기화</h3>
      <div class="row"><span class="muted">구글 → 포털 동기화 주기</span>
        <select id="setSync" style="width:120px">${opts}</select></div>
      <div class="muted" style="margin-top:8px">5~120분, 5분 단위 (기본 10분). 다음 동기화 주기부터 적용됩니다.</div>
      <div id="setMsg" class="muted" style="margin-top:8px"></div>
      <div class="row" style="margin-top:10px"><button class="primary" id="setSave">💾 설정 저장</button></div></div>`;
    $("#setSave").onclick = async () => {
      await _putSettings({ sync_minutes: parseInt($("#setSync").value, 10) });
      $("#setMsg").textContent = "저장했습니다.";
    };
  } else if (_setTab === "kid") {
    body.innerHTML = `<div class="card"><h3>아이 일기장 · 옵션</h3>
      <label class="tag" style="display:flex;align-items:center;gap:6px"><input type="checkbox" id="setKidCrop" style="width:auto" ${st.kid_crop_default ? "checked" : ""}> 원근 보정 기본 켜짐</label>
      <div class="muted">일기 수정 창의 "원근 보정" 체크박스 기본 상태입니다. 켜면 사진 업로드 때 자동으로 원근 보정 크롭을 시도합니다.</div>
      <div class="row" style="margin-top:14px"><span class="muted" style="width:130px">아이 이름</span>
        <input id="setKidName" class="grow" placeholder="예: 시연" value="${esc(st.kid_name || "")}" maxlength="30" /></div>
      <div class="muted">저장해 두면 향후 기능(AI 대화 가이드 등)에 사용합니다.</div>
      <div class="row" style="margin-top:14px"><span class="muted" style="width:130px">구글 캘린더 이모지</span>
        <input id="setKidEmoji" style="width:90px" value="${esc(st.kid_calendar_emoji || "🖍")}" maxlength="8" /></div>
      ${emojiPickerHtml("setKidEmoji")}
      <div class="muted">아이 일기가 구글 캘린더 종일 일정으로 등록될 때 제목 앞에 붙는 이모지입니다(기본 🖍). 아래 이모지를 클릭하면 입력창에 넣어요.</div>
      <div class="row" style="margin-top:12px"><button class="primary" id="setSave">💾 설정 저장</button></div>
      <div id="setMsg" class="muted" style="margin-top:8px"></div></div>`;
    bindEmojiPickers();
    $("#setSave").onclick = async () => {
      await _putSettings({ kid_crop_default: $("#setKidCrop").checked,
        kid_name: $("#setKidName").value.trim(),
        kid_calendar_emoji: $("#setKidEmoji").value.trim() || "🖍" });
      $("#setMsg").textContent = "저장했습니다.";
    };
  } else if (_setTab === "board") {
    const authors = (st.board_authors && st.board_authors.length) ? st.board_authors : ["엄마", "아빠", "시연"];
    body.innerHTML = `<div class="card"><h3>게시판 · 글쓴이 이름</h3>
      <div class="muted">게시판에서 글쓴이를 고를 수 있는 이름 목록입니다.</div>
      <div id="setAuthors" style="margin-top:8px"></div>
      <div class="row" style="margin-top:8px"><button class="ghost" id="setAddAuthor">+ 이름 추가</button></div>
      <hr style="border:0;border-top:1px dashed var(--line);margin:14px 0">
      <h3>게시판 · 본문 줄간격</h3>
      <div class="row"><input type="number" id="setBdLh" min="1" max="3" step="0.1" style="width:90px" value="${lhOf(st.bd_line_height)}" /><span class="muted">(1.0~3.0, 기본 1.6)</span></div>
      <div id="setMsg" class="muted" style="margin-top:8px"></div>
      <div class="row" style="margin-top:10px"><button class="primary" id="setSave">💾 설정 저장</button></div></div>`;
    const box = $("#setAuthors");
    const addRow = (val = "") => {
      const r = el(`<div class="row" style="margin-top:6px"><input class="grow" value="${esc(val)}" placeholder="이름" /><button class="ghost" data-rm>✕</button></div>`);
      r.querySelector("[data-rm]").onclick = () => r.remove();
      box.appendChild(r);
    };
    authors.forEach((a) => addRow(a));
    $("#setAddAuthor").onclick = () => addRow("");
    $("#setSave").onclick = async () => {
      const list = [...box.querySelectorAll("input")].map((i) => i.value.trim()).filter(Boolean);
      await _putSettings({ board_authors: list, bd_line_height: parseFloat($("#setBdLh").value) });
      $("#setMsg").textContent = "저장했습니다.";
    };
  } else if (_setTab === "parents") {
    body.innerHTML = `<div class="card"><h3>부모 일기 · 옵션</h3>
      <div class="row" style="margin-top:8px"><span class="muted" style="width:130px">본문 줄간격</span>
        <input type="number" id="setPaLh" min="1" max="3" step="0.1" style="width:90px" value="${lhOf(st.pa_line_height)}" /><span class="muted">(1.0~3.0, 기본 1.6)</span></div>
      <div class="row" style="margin-top:14px"><span class="muted" style="width:130px">엄마 구글 이모지</span>
        <input id="setPaEmojiMom" style="width:90px" value="${esc(st.parent_emoji_mom || "👩")}" maxlength="8" /></div>
      ${emojiPickerHtml("setPaEmojiMom")}
      <div class="row" style="margin-top:10px"><span class="muted" style="width:130px">아빠 구글 이모지</span>
        <input id="setPaEmojiDad" style="width:90px" value="${esc(st.parent_emoji_dad || "👨")}" maxlength="8" /></div>
      ${emojiPickerHtml("setPaEmojiDad")}
      <div class="row" style="margin-top:12px"><span class="muted" style="width:130px">엄마 캘린더 색</span>
        <input type="color" id="setPaColorMom" style="width:64px;height:34px;padding:2px" value="${esc(st.parent_color_mom || "#e88f6a")}" /></div>
      <div class="row" style="margin-top:8px"><span class="muted" style="width:130px">아빠 캘린더 색</span>
        <input type="color" id="setPaColorDad" style="width:64px;height:34px;padding:2px" value="${esc(st.parent_color_dad || "#7aa8e8")}" /></div>
      <div class="muted" style="margin-top:6px">부모 일기 달력에서 작성자(엄마·아빠)별로 일기를 구분하는 색입니다 — 모바일·PC 모두 적용돼요.</div>
      <div class="muted" style="margin-top:8px">부모 일기가 구글 캘린더 종일 일정으로 등록될 때 제목 앞에 붙는 이모지입니다 — 엄마 작성 일기는 엄마 이모지, 아빠 작성 일기는 아빠 이모지(그 외 작성자 📔). 아래 이모지를 클릭하면 입력창에 넣어요.</div>
      <div class="row" style="margin-top:12px"><button class="primary" id="setSave">💾 설정 저장</button></div>
      <div id="setMsg" class="muted" style="margin-top:8px"></div></div>`;
    bindEmojiPickers();
    $("#setSave").onclick = async () => {
      await _putSettings({ pa_line_height: parseFloat($("#setPaLh").value),
        parent_emoji_mom: $("#setPaEmojiMom").value.trim() || "👩",
        parent_emoji_dad: $("#setPaEmojiDad").value.trim() || "👨",
        parent_color_mom: $("#setPaColorMom").value,
        parent_color_dad: $("#setPaColorDad").value });
      $("#setMsg").textContent = "저장했습니다.";
    };
  } else if (_setTab === "english") {
    // 발음평가(Azure Speech Pronunciation) 설정 + 말하기 평가 on/off
    const eng = st.english_pron_engine || "none";
    const avail = !!st.speaking_available;              // 키 설정됨?
    body.innerHTML = `<div class="card"><h3>영어 · 발음평가(말하기 채점)</h3>
      <div class="row"><span class="muted">발음평가 엔진</span>
        <select id="setPronEng" style="width:220px">
          <option value="none" ${eng === "none" ? "selected" : ""}>없음 (STT 보조 점수)</option>
          <option value="azure" ${eng === "azure" ? "selected" : ""}>Azure Speech Pronunciation (월 5시간 무료)</option>
        </select></div>
      <div class="row" style="margin-top:8px"><input id="setAzRegion" class="grow" placeholder="Azure 리전 (예: koreacentral)" value="${esc(st.azure_speech_region || "")}" />
        <input id="setAzKey" type="password" class="grow" placeholder="${st.azure_key_set ? "키 설정됨 (변경 시에만 입력)" : "Azure Speech 키"}" />
        <button class="ghost" id="setAzTest" style="white-space:nowrap" title="입력한 리전·키로 연결을 테스트합니다(TTS 합성 1회 — 저장하지 않음)">🧪 키 테스트</button></div>
      <div class="row" style="margin-top:4px"><span class="muted" id="setAzTestRes" style="font-size:12px;word-break:break-all"></span></div>
      <hr style="border:0;border-top:1px dashed var(--line);margin:14px 0">
      <div class="muted"><b>🏆 말하기 대회 전용 Azure</b> — 비우면 위 전역 Azure 설정으로 폴백합니다. 대회 STT(Whisper)는 아래 <b>🏆 말하기 대회</b> LLM 탭의 Groq 설정을 씁니다.</div>
      <div class="row" style="margin-top:6px"><input id="setCtAzRegion" class="grow" placeholder="대회 Azure 리전 (예: koreacentral)" value="${esc(st.contest_azure_region || "")}" />
        <input id="setCtAzKey" type="password" class="grow" placeholder="${st.contest_azure_key_set ? "대회 키 설정됨 (변경 시에만 입력)" : "대회 Azure Speech 키(선택)"}" /></div>
      <div class="muted" style="margin-top:8px">키는 서버 설정(settings)에 저장됩니다(git 제외). Azure 무료(F0) 월 5시간.</div>
      <div class="muted" style="margin-top:4px">또는 파일로 관리: <b>data/secrets/_cred_key.json</b> — 예: <code>docs/_cred_key.example.json</code> 복사 후 <code>azure_speech.key</code>/<code>region</code>, <code>llm.api_key</code> 입력(화면 입력이 우선).</div>
      <hr style="border:0;border-top:1px dashed var(--line);margin:14px 0">
      <label class="tag" style="opacity:${avail ? "1" : ".5"}">
        <input type="checkbox" id="setSpeak" style="width:auto" ${st.speaking_enabled ? "checked" : ""} ${avail ? "" : "disabled"}> 말하기 평가 사용</label>
      <div class="muted" style="margin-top:6px">${avail ? "키가 설정되어 말하기 평가를 켤 수 있습니다." : "발음 API 키가 설정되지 않아 말하기 평가를 켤 수 없습니다(체크박스 비활성)."}</div>
      <hr style="border:0;border-top:1px dashed var(--line);margin:14px 0">
      <hr style="border:0;border-top:1px dashed var(--line);margin:14px 0">
      <h3>영어 · LLM (사전·번역·OCR 번역·그림설명)</h3>
      <div class="row" style="margin-top:8px"><span class="muted">영어 본문 줄간격</span>
        <input id="setEnLh" type="number" step="0.1" min="1.0" max="3.0" value="${st.en_line_height || 1.8}" style="width:90px" />
      </div>
      <div class="row" style="margin-top:6px"><span class="muted">한글 본문 줄간격</span>
        <input id="setEnKoLh" type="number" step="0.1" min="1.0" max="3.0" value="${st.en_ko_line_height || 1.8}" style="width:90px" /></div>
      <div class="muted" style="margin-top:8px">영어 따라 읽기의 <b>영어</b>·<b>번역(한글)</b> 본문 줄간격(1.0~3.0). 기본 1.8.</div>
      <div class="row" style="margin-top:6px"><span class="muted">한국어 글자 크기(px)</span>
        <input id="setEnKoFs" type="number" step="1" min="14" max="40" value="${st.en_ko_font_size || 22}" style="width:90px" /></div>
      <div class="muted" style="margin-top:4px">따라 읽기·그림 보고 말하기의 <b>번역(한글)</b> 글자 크기(14~40px). 기본 22.</div>
      <div class="row" style="margin-top:6px"><span class="muted">녹음 피드백 글자 크기(px)</span>
        <input id="setEnFbFs" type="number" step="1" min="14" max="40" value="${st.en_fb_font_size || 18}" style="width:90px" />
        <span class="muted">줄간격</span>
        <input id="setEnFbLh" type="number" step="0.1" min="1.0" max="3.0" value="${st.en_fb_line_height || 1.8}" style="width:90px" /></div>
      <div class="muted" style="margin-top:4px">녹음 채점 <b>결과 피드백</b>(결과 카드 🤖 피드백·이력 💬 피드백)의 글자 크기(14~40px, 기본 18)와 줄간격(1.0~3.0, 기본 1.8).</div>
      <div class="row" style="margin-top:10px"><span class="muted">AI 응답 대기시간(초)</span>
        <input id="setLlmToText" type="number" min="10" max="600" step="10" value="${st.llm_timeout_text || 60}" style="width:80px" />
        <span class="muted">텍스트(번역·평가·피드백)</span>
        <input id="setLlmToVision" type="number" min="10" max="600" step="10" value="${st.llm_timeout_vision || 60}" style="width:80px" />
        <span class="muted">비전(그림 설명)</span></div>
      <div class="muted" style="margin-top:4px">자료관리 등록(번역·그림 설명)·평가·피드백 등 AI 응답을 기다리는 시간(10~600초, 기본 60). 로컬 AI가 느리면 올리세요 — 이 시간을 넘기면 실패로 처리되고 다음 순위/템플릿으로 넘어갑니다.</div>
      <div class="row" style="margin-top:10px"><span class="muted">이미지 다운스케일(최대 변)</span>
        <input id="setImgDownscale" type="number" min="0" max="4096" step="64" value="${st.llm_image_downscale ?? 1280}" style="width:90px" />
        <span class="muted">px (0=원본)</span>
        <span class="muted">JPEG 품질</span>
        <input id="setImgQuality" type="number" min="50" max="95" step="5" value="${st.llm_image_quality ?? 85}" style="width:80px" /></div>
      <div class="row" style="margin-top:6px"><span class="muted">최대 토큰 — 텍스트</span>
        <input id="setLlmMaxText" type="number" min="128" max="8192" step="128" value="${st.llm_max_text_tokens ?? 1024}" style="width:90px" />
        <span class="muted">비전</span>
        <input id="setLlmMaxVision" type="number" min="64" max="8192" step="64" value="${st.llm_max_vision_tokens ?? 512}" style="width:90px" /></div>
      <div class="muted" style="margin-top:4px">그림 설명 등 <b>비전 호출</b>에 보내는 이미지를 최대 변 기준으로 줄여 AI 서버(llama.cpp)의 메모리·페이로드를 가볍게 합니다(기본 1280px, 0=원본 전송). <b>최대 토큰</b>은 AI가 생성(출력)할 토큰 상한 — 문장이 끝내지 않고 길게 뽑는 것을 막아 서버 메모리가 계속 늘어나는 것을 완화합니다. 그림 설명은 한 문장이라 비전 512면 충분합니다.</div>
      <div class="muted" style="margin-top:2px">💡 다운스케일 해상도별 비전 최대 토큰 권장(컨텍스트 4096 기준·모델별 근사치): 768→512 · 1024→512 · 1280→512(기본) · 1536→384~512 · 2048→256~384. 해상도가 크면 이미지 토큰이 늘어나 생성에 쓸 자리가 줄므로 비전 토큰을 낮추거나 다운스케일을 낮추세요. 컨텍스트를 키우는 것은 KV 메모리 증가로 비추천 — 다운스케일이 메모리 친화적인 방법입니다.</div>
      <div class="row" style="margin-top:10px"><span class="muted" style="width:170px">AI 출력 언어 규칙(한자 방지)</span>
        <button class="ghost" id="setLangGuardReset">🔄 기본값</button></div>
      <div class="row" style="margin-top:4px"><textarea id="setLangGuard" class="grow" rows="3" placeholder="${esc(st.lang_guard_default || "")}">${esc(st.llm_lang_guard || "")}</textarea></div>
      <div class="muted" style="margin-top:4px"><b>모든 AI 호출</b>(번역·성장 평가·말하기 피드백·그림 설명·사전)의 시스템 프롬프트 끝에 붙습니다 — 한국어 출력에 <b>한자(중국어 문자)가 섞이는 것 방지</b> 규칙. 비우면 기본 규칙이 적용됩니다.</div>
      <hr style="border:0;border-top:1px dashed var(--line);margin:14px 0">
      <h3>영어 · 읽어주기(TTS)</h3>
      <div class="row"><span class="muted">목소리</span>
        <select id="setVoice" style="width:160px">
          <option value="female" ${st.en_tts_voice !== "male" ? "selected" : ""}>여자 목소리 (기본)</option>
          <option value="male" ${st.en_tts_voice === "male" ? "selected" : ""}>남자 목소리</option>
        </select></div>
      <div class="muted" style="margin-top:8px">학습 화면의 4가지 속도(<b>0.5 / 0.8 / 1.0 / 1.25×</b>)는 각각 <b>mp3 4종으로 네이티브 합성</b>되어 1.0× 속도로 재생됩니다 — 늘림 아티팩트(테이프를 당기듯 늘어짐) 없음(2026-12-22). <b>1.0× = TTS 자연속도보다 25% 느린 속도</b>(TTS 기본이 빨라서), 0.5× = 자연속도의 절반. 목소리 변경·새 페이지 추가 후엔 자료관리의 <b>🔊 TTS 재처리</b>(전체 일괄: <code>python -m app.tts_regen</code>)로 재생성할 수 있습니다.</div>
      <div class="row" style="margin-top:8px"><label class="tag"><input type="checkbox" id="setWrap" style="width:auto" ${Number(st.en_wrap_pages) === 1 ? "checked" : ""}> 권 끝에서 넘기기(마지막→처음 / 처음→마지막)</label></div>
      <div class="muted" style="margin-top:4px">끄면 권의 첫/끝 페이지에서 ◀▶가 비활성(기본)입니다.</div>
      <div class="muted" style="margin-top:4px">서버 TTS(edge-tts)·브라우저 TTS 모두 같은 속도 기준이 적용됩니다.</div>
      <hr style="border:0;border-top:1px dashed var(--line);margin:14px 0">
      <h3>영어 · 그림 보고 말하기 — 단계 프롬프트</h3>
      <div class="muted">그림을 보고 단계별 영어 문장을 만들 때 AI에 보내는 프롬프트입니다. <b>사용 단계 수</b>만큼 생성·저장되고 학습 화면 단계 옵션에도 표시됩니다. 6~10단계는 기본 미사용 — 프롬프트를 채우고 단계 수를 올리면 사용할 수 있습니다.</div>
      <div class="row" style="margin-top:8px"><span class="muted">사용 단계 수</span>
        <input id="setPicCount" type="number" min="1" max="20" value="${st.pic_level_count || 5}" style="width:90px" />
        <button class="ghost" id="setPicAdd">➕ 단계 추가</button>
        <button class="ghost" id="setPicReset">🔄 기본값</button></div>
      <div class="row" style="margin-top:6px"><span class="muted" style="width:110px">역할/지시</span>
        <textarea id="setPicRole" class="grow" rows="3">${esc(st.pic_role || "")}</textarea></div>
      <div id="setPicLevels"></div>
      <div class="row" style="margin-top:6px"><span class="muted" style="width:110px">공통 규칙</span>
        <textarea id="setPicRules" class="grow" rows="8">${esc(st.pic_rules || "")}</textarea></div>
      <hr style="border:0;border-top:1px dashed var(--line);margin:14px 0">
      <h3>영어 · 번역 프롬프트 (영→한)</h3>
      <div class="muted">번역에 AI에 보내는 시스템 프롬프트입니다. <b>📖 따라 읽기</b>(업로드 OCR 후 번역 · 번역 재처리)와 <b>🖼 그림 보고 말하기</b>(자료관리 🈳 번역 버튼)가 <b>각각 따로</b> 적용됩니다. 그림 생성(통합 · 글자로 읽어주기)의 번역은 위 <b>단계 프롬프트</b>의 text_ko 지시를 씁니다. 비우면 기본값(영어 동화 문장을 자연스러운 한국어로, 번역문만 출력).</div>
      <div class="row" style="margin-top:8px"><span class="muted" style="width:130px">📖 따라 읽기</span>
        <button class="ghost" id="setReadTransReset">🔄 기본값</button></div>
      <div class="row" style="margin-top:4px"><textarea id="setReadTransPrompt" class="grow" rows="3" placeholder="${esc(st.trans_prompt_default || "")}">${esc(st.read_trans_prompt || "")}</textarea></div>
      <div class="row" style="margin-top:8px"><span class="muted" style="width:130px">🖼 그림 보고 말하기</span>
        <button class="ghost" id="setPicTransReset">🔄 기본값</button></div>
      <div class="row" style="margin-top:4px"><textarea id="setPicTransPrompt" class="grow" rows="3" placeholder="${esc(st.trans_prompt_default || "")}">${esc(st.pic_trans_prompt || "")}</textarea></div>
      <hr style="border:0;border-top:1px dashed var(--line);margin:14px 0">
      <h3>영어 · 말하기 피드백 프롬프트 (녹음 채점)</h3>
      <div class="muted">녹음 채점 결과로 <b>🤖 피드백</b>을 만드는 시스템 프롬프트입니다. 모드별로 다릅니다 — <b>따라읽기</b>는 발음만, <b>그림 보고 말하기</b>는 발음 + 문법·표현 평가. 비우면 해당 모드 기본값이 적용됩니다.</div>
      <div class="row" style="margin-top:8px"><span class="muted" style="width:130px">🎙 따라읽기(발음만)</span>
        <button class="ghost" id="setSpeakFbReadReset">🔄 기본값</button></div>
      <div class="row" style="margin-top:4px"><textarea id="setSpeakFbRead" class="grow" rows="6" placeholder="${esc(st.speak_fb_prompt_read_default || "")}">${esc(st.speak_fb_prompt_read || "")}</textarea></div>
      <div class="row" style="margin-top:8px"><span class="muted" style="width:130px">🖼 그림 보고 말하기(발음+문법)</span>
        <button class="ghost" id="setSpeakFbPictureReset">🔄 기본값</button></div>
      <div class="row" style="margin-top:4px"><textarea id="setSpeakFbPicture" class="grow" rows="6" placeholder="${esc(st.speak_fb_prompt_picture_default || "")}">${esc(st.speak_fb_prompt_picture || "")}</textarea></div>
      <div class="row" style="margin-top:8px"><span class="muted" style="width:130px">🏆 말하기 대회(발음+대본 완성도+문법)</span>
        <button class="ghost" id="setSpeakFbContestReset">🔄 기본값</button></div>
      <div class="row" style="margin-top:4px"><textarea id="setSpeakFbContest" class="grow" rows="6" placeholder="${esc(st.speak_fb_prompt_contest_default || "")}">${esc(st.speak_fb_prompt_contest || "")}</textarea></div>
      <hr style="border:0;border-top:1px dashed var(--line);margin:14px 0">
      <div class="muted">단어 사전(한↔영), 자료관리 OCR 후 <b>영→한 번역</b>, 그림 보고 말하기 <b>단계별 설명</b>에 사용합니다.</div>
      <div class="muted" style="margin-top:8px">용도를 골라 순위(1·2·3)별 LLM을 지정합니다. 1순위 실패 시 2→3순위로 자동 시도합니다. 용도별 엔진이 "없음"이면 아래 <b>공통</b>을 씁니다.<br><b>그림보고 말하기</b>는 그림을 직접 보내므로 <b>비전 모델</b>을 지정하세요(예: Groq <code>meta-llama/llama-4-maverick-17b-128e-instruct</code> / <code>…-scout-17b-16e-instruct</code>, Gemini, 자체 서버 VL). 비전 미지원이면 OCR 텍스트로 자동 폴백합니다.</div>
      <div class="row" style="margin-top:8px" id="llmScopeTabs"></div>
      <div id="llmScopeBody"></div>
      <div class="row" style="margin-top:8px"><span class="muted">${st.llm_available ? "✅ LLM 사용 가능" : "LLM 키/엔진 미설정"}</span></div>
      <div id="setMsg" class="muted" style="margin-top:8px"></div>
      <div class="row" style="margin-top:10px"><button class="primary" id="setSave">💾 설정 저장</button></div></div>`;
    // ── LLM 용도별 탭(공통/따라읽기/그림보고말하기) × 3순위 ──
    let llmScope = window._llmScope || "common";
    const _engSel = (idv, eng) => `<select id="${idv}" style="width:210px">${[["none", "없음"], ["groq", "Groq (무료)"], ["gemini", "Google Gemini"], ["openai", "OpenAI 호환(자체 서버)"], ["ollama", "Ollama(로컬/원격)"]].map(([v, l]) => `<option value="${v}" ${eng === v ? "selected" : ""}>${l}</option>`).join("")}</select>`;
    async function renderLlmScope() {
      const tabs = $("#llmScopeTabs");
      tabs.innerHTML = "";
      for (const [k, label] of [["common", "공통"], ["read", "📖 따라읽기(번역)"], ["picture", "🖼 그림보고 말하기"], ["contest", "🏆 말하기 대회"]]) {
        const b = el(`<button class="${k === llmScope ? "active" : ""}">${label}</button>`);
        b.onclick = () => { llmScope = k; window._llmScope = k; renderLlmScope(); };
        tabs.appendChild(b);
      }
      const pre = llmScope === "common" ? "" : "llm_" + llmScope + "_";
      // GET /settings 키명과 일치시켜야 셀렉트가 저장된 엔진을 표시한다(공통 1순위=english_llm_engine, 2·3=llm_engine2/3).
      // (과거 버그: common 1순위를 'llm_engine'으로 읽어 항상 '없음' 표시 → 저장 시 엔진 소실 위험)
      const engKey = (s) => llmScope === "common" ? (s === "" ? "english_llm_engine" : "llm_engine" + s) : (pre + "engine" + s);
      const keyKey = (s) => llmScope === "common" ? ("llm_key_set" + s) : (pre + "key_set" + s);
      const mdlKey = (s) => llmScope === "common" ? ("llm_model" + s) : (pre + "model" + s);
      const basKey = (s) => llmScope === "common" ? ("llm_base_url" + s) : (pre + "base_url" + s);
      const post = llmScope === "common" ? "" : "_" + llmScope;
      const rows = [1, 2, 3].map((n) => {
        const s = n === 1 ? "" : String(n);
        return `<div class="row" style="margin-top:8px"><span class="muted" style="width:56px">${n}순위</span>
          ${_engSel("setLlmEng" + post + s, st[engKey(s)] || "none")}
          <input id="setLlmKey${post}${s}" type="password" style="width:140px" placeholder="${st[keyKey(s)] ? "키 설정됨" : "API 키"}" />
          <input id="setLlmModel${post}${s}" style="width:120px" placeholder="모델(선택)" value="${esc(st[mdlKey(s)] || "")}" /></div>
          <div class="row" style="margin-top:4px"><span style="width:56px"></span><input id="setLlmBase${post}${s}" class="grow" placeholder="base_url(선택) 예: http://<server-ip>:8000/v1" value="${esc(st[basKey(s)] || "")}" />
          <button class="ghost" id="setLlmTest${post}${s}" style="margin-left:6px;white-space:nowrap" title="현재 입력값 기준으로 이 순위의 연결을 테스트합니다">🧪 테스트</button></div>
          <div class="row" style="margin-top:2px"><span style="width:56px"></span><span class="muted" id="setLlmTestRes${post}${s}" style="font-size:12px;word-break:break-all"></span></div>`;
      }).join("");
      let note = llmScope === "common" ? "이 설정은 모든 용도의 기본입니다."
        : ("이 용도만 다른 LLM을 쓰려면 엔진을 고르세요. <b>없음</b>이면 공통을 사용합니다.");
      // DB 저장값이 none/빈값 → secrets 파일 엔진이 사용됨을 설명("강제로 groq"로 보이는 함정)
      if (llmScope === "common" && (st[engKey("")] || "none") !== "none" && st.english_llm_engine_src !== "db") {
        note += `<br><span style="color:var(--warn)">⚠ DB에 저장된 값이 없음(없음) — 현재 <b>시크릿 파일</b>(data/secrets/_cred_key.json)의 <b>${esc(st[engKey("")] || "none")}</b> 엔진을 사용합니다. 다른 엔진을 골라 💾 저장하면 DB 값이 우선합니다.</span>`;
      }
      $("#llmScopeBody").innerHTML = `<div class="muted" style="margin-top:4px">${note}</div>` + rows +
        `<div class="muted" style="margin-top:6px">예시 · 자체 서버(OpenAI 호환): base_url <code>http://&lt;server-ip&gt;:8000/v1</code>, 키 불필요 · Groq/Gemini: 키만 · Ollama(네이티브): base_url <code>http://&lt;host&gt;:11434</code></div>`;
      // ── 🧪 슬롯 연결 테스트 — 현재 폼 입력값 기준(키 빈칸 = 저장된 키 사용) ──
      [1, 2, 3].forEach((n) => {
        const s = n === 1 ? "" : String(n);
        const b = $(`#setLlmTest${post}${s}`);
        if (!b) return;
        b.onclick = async () => {
          const res = $(`#setLlmTestRes${post}${s}`);
          b.disabled = true;
          if (res) res.textContent = "⏳ AI 응답 기다리는 중…(설정 대기시간만큼)";
          try {
            const r = await api("/settings/test-llm", {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                scope: llmScope, rank: n,
                overrides: {
                  engine: ($(`#setLlmEng${post}${s}`) || {}).value || "none",
                  api_key: ($(`#setLlmKey${post}${s}`) || {}).value || "",
                  model: ($(`#setLlmModel${post}${s}`) || {}).value || "",
                  base_url: ($(`#setLlmBase${post}${s}`) || {}).value || "",
                },
              }),
            });
            if (res) res.textContent = r.ok
              ? `✅ ${r.engine}${r.model ? " · " + r.model : ""} 연결 성공 — ${r.ms}ms${r.vision ? " · 비전(이미지) 테스트" : ""} · 응답: ${String(r.reply || "").slice(0, 40)}${r.note ? " — " + r.note : ""}`
              : `❌ ${r.reason === "not_configured" ? "엔진 미선택" : r.reason === "no_credentials" ? "API 키 없음" : "호출 실패"}${r.ms ? " — " + r.ms + "ms" : ""} — ${r.detail || ""}${r.note ? " — " + r.note : ""}`;
          } catch (e) {
            if (res) res.textContent = "❌ 테스트 요청 실패: " + (e.message || e);
          } finally { b.disabled = false; }
        };
      });
    }
    renderLlmScope();
    // ── 🧪 Azure Speech 키·리전 테스트 — 현재 폼 입력값 기준(저장 안 함, 키 빈칸 = 저장된 키 사용) ──
    $("#setAzTest").onclick = async () => {
      const b = $("#setAzTest"); const res = $("#setAzTestRes");
      b.disabled = true;
      if (res) { res.textContent = "⏳ 테스트 중…(최대 15초)"; res.style.color = ""; }
      try {
        const r = await api("/settings/test-azure", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ region: $("#setAzRegion").value.trim(), key: $("#setAzKey").value.trim() }),
        });
        if (res) {
          res.textContent = (r.ok ? "✅ " : "❌ ") + (r.detail || r.reason || "") + (r.ms ? ` — ${r.ms}ms` : "");
          res.style.color = r.ok ? "var(--ok)" : "var(--warn)";
        }
      } catch (e) {
        if (res) { res.textContent = "❌ 테스트 요청 실패: " + (e.message || e); res.style.color = "var(--warn)"; }
      } finally { b.disabled = false; }
    };
    // ── 그림 보고 말하기 단계 프롬프트(역할·단계별·규칙) ──
    const picDefs = st.pic_defaults || { role: "", rules: "", levels: {} };
    const renderPicLevels = () => {
      const count = Math.max(1, Math.min(20, parseInt($("#setPicCount").value, 10) || 5));
      const prompts = st.pic_level_prompts || {};
      $("#setPicLevels").innerHTML = Array.from({ length: Math.max(10, count) }, (_, i) => i + 1).map((l) => {
        const used = l <= count;
        const val = prompts[l] !== undefined ? prompts[l] : (prompts[String(l)] || "");
        return `<div class="row" style="margin-top:6px;${used ? "" : "opacity:.55"}"><span class="muted" style="width:110px">${l}단계${used ? "" : " (미사용)"}</span>
          <textarea data-piclv="${l}" class="grow" rows="3" placeholder="${l}단계 프롬프트 — 비어 있으면 기본 설명 사용">${esc(val)}</textarea></div>`;
      }).join("");
    };
    renderPicLevels();
    $("#setPicCount").onchange = renderPicLevels;
    $("#setPicAdd").onclick = () => {
      const i = $("#setPicCount");
      i.value = Math.min(20, (parseInt(i.value, 10) || 5) + 1);
      renderPicLevels();
    };
    $("#setPicReset").onclick = () => {
      $("#setPicRole").value = picDefs.role || "";
      $("#setPicRules").value = picDefs.rules || "";
      $("#setPicCount").value = 5;
      renderPicLevels();
      const defs = picDefs.levels || {};
      document.querySelectorAll("#setPicLevels textarea").forEach((t) => {
        const k = t.dataset.piclv;
        t.value = defs[k] !== undefined ? defs[k] : (defs[String(k)] || "");
      });
    };
    // 번역 프롬프트 기본값 복원(빈값 = 기본 동작 — 저장 시 기본 문구가 DB에 들어감)
    const trDef = st.trans_prompt_default || "";
    $("#setReadTransReset").onclick = () => { $("#setReadTransPrompt").value = trDef; };
    $("#setPicTransReset").onclick = () => { $("#setPicTransPrompt").value = trDef; };
    // 한자 방지 규칙·말하기 피드백 프롬프트 기본값 복원
    $("#setLangGuardReset").onclick = () => { $("#setLangGuard").value = st.lang_guard_default || ""; };
    $("#setSpeakFbReadReset").onclick = () => { $("#setSpeakFbRead").value = st.speak_fb_prompt_read_default || ""; };
    $("#setSpeakFbPictureReset").onclick = () => { $("#setSpeakFbPicture").value = st.speak_fb_prompt_picture_default || ""; };
    $("#setSpeakFbContestReset").onclick = () => { $("#setSpeakFbContest").value = st.speak_fb_prompt_contest_default || ""; };
    // ── 공통 [설정 저장] — 영어 탭의 모든 입력을 한 번에 저장 ──
    $("#setSave").onclick = async () => {
      const pl = {};
      // 발음평가 + 키 (변경 시에만)
      pl.english_pron_engine = $("#setPronEng").value;
      pl.azure_speech_region = $("#setAzRegion").value.trim();
      const azk = $("#setAzKey").value.trim(); if (azk) pl.azure_speech_key = azk;
      const spk = $("#setSpeak"); if (spk && !spk.disabled) pl.english_speaking_enabled = spk.checked;
      // 줄간격
      pl.en_line_height = parseFloat($("#setEnLh").value);
      pl.en_ko_line_height = parseFloat($("#setEnKoLh").value);
      pl.en_ko_font_size = parseInt($("#setEnKoFs").value, 10) || 22;
      pl.en_fb_font_size = parseInt($("#setEnFbFs").value, 10) || 18;
      pl.en_fb_line_height = parseFloat($("#setEnFbLh").value) || 1.8;
      // TTS + 권 끝 넘기기
      pl.en_tts_voice = $("#setVoice").value;
      pl.en_wrap_pages = $("#setWrap").checked ? 1 : 0;
      // 그림 보고 말하기 단계 프롬프트(사용 단계 수·역할·단계별·규칙)
      pl.pic_level_count = parseInt($("#setPicCount").value, 10) || 5;
      pl.pic_role = $("#setPicRole").value;
      pl.pic_rules = $("#setPicRules").value;
      const pprompts = {};
      document.querySelectorAll("#setPicLevels textarea").forEach((t) => { pprompts[t.dataset.piclv] = t.value; });
      pl.pic_level_prompts = pprompts;
      // 번역 프롬프트(따라읽기/그림 별도)
      pl.read_trans_prompt = $("#setReadTransPrompt").value;
      pl.pic_trans_prompt = $("#setPicTransPrompt").value;
      // AI 응답 대기시간·출력 언어 규칙(한자 방지)·말하기 피드백 프롬프트
      pl.llm_timeout_text = parseInt($("#setLlmToText").value, 10) || 60;
      pl.llm_timeout_vision = parseInt($("#setLlmToVision").value, 10) || 60;
      // 생성 토큰 상한 + 비전 이미지 다운스케일(로컬 AI 서버 메모리 완화)
      pl.llm_image_downscale = parseInt($("#setImgDownscale").value, 10) || 0;
      pl.llm_image_quality = parseInt($("#setImgQuality").value, 10) || 85;
      pl.llm_max_text_tokens = parseInt($("#setLlmMaxText").value, 10) || 1024;
      pl.llm_max_vision_tokens = parseInt($("#setLlmMaxVision").value, 10) || 512;
      pl.llm_lang_guard = $("#setLangGuard").value;
      pl.speak_fb_prompt_read = $("#setSpeakFbRead").value;
      pl.speak_fb_prompt_picture = $("#setSpeakFbPicture").value;
      pl.speak_fb_prompt_contest = $("#setSpeakFbContest").value;
      pl.contest_azure_speech_region = $("#setCtAzRegion").value.trim();
      const ctazk = $("#setCtAzKey").value.trim(); if (ctazk) pl.contest_azure_speech_key = ctazk;
      // LLM(현재 용도 탭의 1·2·3순위)
      const post = llmScope === "common" ? "" : "_" + llmScope;
      for (const n of [1, 2, 3]) {
        const s = n === 1 ? "" : String(n);
        const ek = llmScope === "common" ? ("english_llm_engine" + s) : ("llm" + post + "_engine" + s);
        pl[ek] = $("#setLlmEng" + post + s).value;
        const k = $("#setLlmKey" + post + s).value.trim(); if (k) pl["llm" + post + "_api_key" + s] = k;
        pl["llm" + post + "_model" + s] = $("#setLlmModel" + post + s).value.trim();
        pl["llm" + post + "_base_url" + s] = $("#setLlmBase" + post + s).value.trim();
      }
      try {
        await _putSettings(pl);
        $("#setMsg").textContent = "저장했습니다.";
        viewSettings();
      } catch (e) { $("#setMsg").textContent = "저장 실패: " + (e.message || e); }
    };
    const sp = $("#setSpeak");
    if (sp && !sp.disabled) sp.onchange = async () => {
      try { await _putSettings({ english_speaking_enabled: sp.checked }); $("#setMsg").textContent = "저장했습니다."; }
      catch (e) { $("#setMsg").textContent = "발음 API 키를 먼저 설정하세요."; }
    };
  } else if (_setTab === "progress") {
    // 성장 탭 — 과목 관리: 추가·수정·기준값. 자동 과목(포털 녹음)은 이름·종류·삭제 고정, 기준값만 조정.
    const subs = await api("/progress/subjects");
    const KINDS = [["minutes", "분"], ["books", "권"], ["count", "개"]];
    // 성장 평가 LLM 카드 행 — 1·2·3순위 순차 폴백 (llm_eval_* 키, 영어 학습 LLM 용도와 동일 체계)
    const _engSelP = (idv, eng) => `<select id="${idv}" style="width:210px">${[["none", "없음"], ["groq", "Groq (무료)"], ["gemini", "Google Gemini"], ["openai", "OpenAI 호환(자체 서버)"], ["ollama", "Ollama(로컬/원격)"]].map(([v, l]) => `<option value="${v}" ${eng === v ? "selected" : ""}>${l}</option>`).join("")}</select>`;
    const evalRows = [1, 2, 3].map((n) => {
      const s = n === 1 ? "" : String(n);
      return `<div class="row" style="margin-top:8px"><span class="muted" style="width:56px">${n}순위</span>
        ${_engSelP("setLlmEng_eval" + s, st["llm_eval_engine" + s] || "none")}
        <input id="setLlmKey_eval${s}" type="password" style="width:140px" placeholder="${st["llm_eval_key_set" + s] ? "키 설정됨" : "API 키"}" />
        <input id="setLlmModel_eval${s}" style="width:120px" placeholder="모델(선택)" value="${esc(st["llm_eval_model" + s] || "")}" /></div>
        <div class="row" style="margin-top:4px"><span style="width:56px"></span><input id="setLlmBase_eval${s}" class="grow" placeholder="base_url(선택) 예: http://<server-ip>:8000/v1" value="${esc(st["llm_eval_base_url" + s] || "")}" />
        <button class="ghost" id="setLlmTest_eval${s}" style="margin-left:6px;white-space:nowrap" title="현재 입력값 기준으로 이 순위의 연결을 테스트합니다">🧪 테스트</button></div>
        <div class="row" style="margin-top:2px"><span style="width:56px"></span><span class="muted" id="setLlmTestRes_eval${s}" style="font-size:12px;word-break:break-all"></span></div>`;
    }).join("");
    body.innerHTML = `<div class="card"><h3>성장 · 과목 관리</h3>
      <div class="muted" style="margin-top:4px">기준값 = 과목별 하루 표준. <b>모든 과목이 기준을 채우면 1.0(만근)</b> — 과목 수로 나눠서 그려져요. 예: 독서(기준 5권) +1권 = 독서 막대의 1/5 추가.</div>
      <div id="pgSubjList" style="margin-top:10px"></div>
      <hr style="border:0;border-top:1px dashed var(--line);margin:14px 0">
      <h3 style="font-size:15px;margin:0">➕ 과목 추가</h3>
      <div class="row" style="margin-top:6px">
        <input id="pgNewName" style="width:140px" placeholder="과목 이름 (예: 과학)" />
        <select id="pgNewKind" style="width:80px">${KINDS.map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select>
        <input id="pgNewBase" type="number" min="0.1" step="any" style="width:90px" placeholder="기준값" title="하루 표준 (예: 30)" />
        <button class="primary" id="pgNewAdd">추가</button>
      </div>
      <div class="muted" style="margin-top:4px;font-size:12px">🎙 자동 과목(영어 말하기)은 포털 녹음 시간이 매일 합산돼요 — 이름·종류·삭제는 고정, 기준값만 조정.</div>
      <div id="pgMsg" class="muted" style="margin-top:8px"></div></div>
    <div class="card" style="margin-top:12px"><h3>🤖 성장 평가 LLM <span class="muted" style="font-size:12px;font-weight:400">— 3단계 순차 폴백</span></h3>
      <div class="muted" style="margin-top:4px">성장 평가(잘한 과목·부족한 과목·내일 제안을 코치 말투로 분석)는 <b>1순위 → 2순위 → 3순위 → 공통 LLM</b> 순서로 시도해요. 순위별 엔진이 <b>없음</b>이면 그 순위는 <b>공통 LLM</b>(영어 학습)을 사용합니다.</div>
      ${evalRows}
      <div class="row" style="margin-top:10px"><button class="primary" id="pgLlmSave">💾 저장</button><span class="muted" id="pgLlmMsg" style="margin-left:8px"></span></div>
      <div class="muted" style="margin-top:6px">예시 · 자체 서버(OpenAI 호환): base_url <code>http://&lt;server-ip&gt;:8000/v1</code>, 키 불필요 · Groq/Gemini: 키만 · Ollama(네이티브): base_url <code>http://&lt;host&gt;:11434</code></div></div>`;
    const reload = async () => { const r = await api("/progress/subjects"); subs.subjects = r.subjects; renderList(); };
    const renderList = () => {
      $("#pgSubjList").innerHTML = (subs.subjects || []).map((s) => `
        <div class="row" style="margin-top:6px;align-items:center">
          <input data-f="name" data-sid="${s.id}" value="${esc(s.name)}" style="width:130px" ${s.auto ? "disabled" : ""} />
          <select data-f="kind" data-sid="${s.id}" style="width:70px" ${s.auto ? "disabled" : ""}>
            ${KINDS.map(([v, l]) => `<option value="${v}" ${s.kind === v ? "selected" : ""}>${l}</option>`).join("")}
          </select>
          <span class="muted" style="white-space:nowrap">기준</span>
          <input data-f="baseline" data-sid="${s.id}" type="number" min="0.1" step="any" value="${s.baseline}" style="width:80px" />
          ${s.auto ? `<span class="tag" style="white-space:nowrap">🎙 자동</span>` : ""}
          <button class="ghost" data-act="save" data-sid="${s.id}">저장</button>
          ${s.auto ? "" : `<button class="ghost" data-act="del" data-sid="${s.id}" title="기록이 있으면 삭제할 수 없어요">🗑</button>`}
        </div>`).join("") || `<div class="muted">과목이 없어요 — 아래에서 추가하세요.</div>`;
      document.querySelectorAll("#pgSubjList [data-act='save']").forEach((b) => {
        b.onclick = async () => {
          const sid = b.dataset.sid;
          const fld = (f) => document.querySelector(`#pgSubjList [data-f='${f}'][data-sid='${sid}']`);
          const sub = (subs.subjects || []).find((x) => String(x.id) === sid) || {};
          const payload = { baseline: fld("baseline").value };
          if (!sub.auto) { payload.name = fld("name").value; payload.kind = fld("kind").value; }
          try {
            await api("/progress/subjects/" + sid, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
            $("#pgMsg").textContent = "저장했어요 ✓";
            await reload();
          } catch (e) { $("#pgMsg").textContent = "저장 실패: " + (e.message || e); }
        };
      });
      document.querySelectorAll("#pgSubjList [data-act='del']").forEach((b) => {
        b.onclick = async () => {
          if (!confirm("이 과목을 삭제할까요? 기록이 있으면 삭제되지 않아요.")) return;
          try {
            await del("/progress/subjects/" + b.dataset.sid);
            $("#pgMsg").textContent = "삭제했어요 ✓";
            await reload();
          } catch (e) { $("#pgMsg").textContent = (e.message || e); }
        };
      });
    };
    renderList();
    $("#pgNewAdd").onclick = async () => {
      try {
        await post("/progress/subjects", { name: $("#pgNewName").value, kind: $("#pgNewKind").value, baseline: $("#pgNewBase").value });
        $("#pgNewName").value = ""; $("#pgNewBase").value = "";
        $("#pgMsg").textContent = "추가했어요 ✓";
        await reload();
      } catch (e) { $("#pgMsg").textContent = "추가 실패: " + (e.message || e); }
    };
    // ── 🧪 성장 평가 LLM 순위별 테스트 — 현재 폼 입력값 기준(키 빈칸 = 저장된 키 사용) ──
    [1, 2, 3].forEach((n) => {
      const s = n === 1 ? "" : String(n);
      const b = $(`#setLlmTest_eval${s}`);
      if (!b) return;
      b.onclick = async () => {
        const res = $(`#setLlmTestRes_eval${s}`);
        b.disabled = true;
        if (res) res.textContent = "⏳ 테스트 중…(최대 60초)";
        try {
          const r = await api("/settings/test-llm", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              scope: "eval", rank: n,
              overrides: {
                engine: ($(`#setLlmEng_eval${s}`) || {}).value || "none",
                api_key: ($(`#setLlmKey_eval${s}`) || {}).value || "",
                model: ($(`#setLlmModel_eval${s}`) || {}).value || "",
                base_url: ($(`#setLlmBase_eval${s}`) || {}).value || "",
              },
            }),
          });
          if (res) res.textContent = r.ok
            ? `✅ ${r.engine}${r.model ? " · " + r.model : ""} 연결 성공 — ${r.ms}ms${r.vision ? " · 비전(이미지) 테스트" : ""} · 응답: ${String(r.reply || "").slice(0, 40)}${r.note ? " — " + r.note : ""}`
            : `❌ ${r.reason === "not_configured" ? "엔진 미선택" : r.reason === "no_credentials" ? "API 키 없음" : "호출 실패"}${r.ms ? " — " + r.ms + "ms" : ""} — ${r.detail || ""}${r.note ? " — " + r.note : ""}`;
        } catch (e) {
          if (res) res.textContent = "❌ 테스트 요청 실패: " + (e.message || e);
        } finally { b.disabled = false; }
      };
    });
    // ── 💾 성장 평가 LLM 저장 — llm_eval_* 1·2·3순위 (키 빈칸 = 기존 키 유지) ──
    $("#pgLlmSave").onclick = async () => {
      const pl = {};
      for (const n of [1, 2, 3]) {
        const s = n === 1 ? "" : String(n);
        pl["llm_eval_engine" + s] = $(`#setLlmEng_eval${s}`).value;
        const k = $(`#setLlmKey_eval${s}`).value.trim(); if (k) pl["llm_eval_api_key" + s] = k;
        pl["llm_eval_model" + s] = $(`#setLlmModel_eval${s}`).value.trim();
        pl["llm_eval_base_url" + s] = $(`#setLlmBase_eval${s}`).value.trim();
      }
      try {
        await _putSettings(pl);
        $("#pgLlmMsg").textContent = "저장했습니다.";
        setTimeout(() => { const m = $("#pgLlmMsg"); if (m) m.textContent = ""; }, 2500);
      } catch (e) { $("#pgLlmMsg").textContent = "저장 실패: " + (e.message || e); }
    };
  } else if (_setTab === "trips") {
    // 여행 PDF 간격·섹션 순서 — 예시 다이어그램 옆에 숫자(mm) 입력
    const gb = st.trip_pdf_date_gap_before ?? 10, ga = st.trip_pdf_date_gap_after ?? 5;
    const order = st.trip_pdf_section_order || ["schedule", "food", "stay", "checklist"];
    const LABELS = { schedule: "📅 일정", food: "🍽 맛집", stay: "🏨 숙소", checklist: "🎒 준비물 체크리스트" };
    body.innerHTML = `<div class="card"><h3>📄 PDF 날짜 헤더 간격 (mm)</h3>
      <div class="muted">PDF에서 날짜 헤더 위(전날 마지막 일정 → 날짜)와 아래(날짜 → 첫 일정) 여백입니다. 예시 옆 숫자를 바꾸면 미리보기 간격이 바로 바뀝니다.</div>
      <div style="display:flex;gap:24px;align-items:flex-start;flex-wrap:wrap;margin-top:14px">
        <div style="min-width:300px;flex:1">
          <div style="background:var(--card2,#fff8f0);border-radius:6px;padding:6px 10px">12:00 · 흑돼지집 <span class="muted">(전날 마지막 일정)</span></div>
          <div id="tpPrevGapBefore" style="height:${gb * 3}px;position:relative"><span style="position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);color:var(--accent);font-weight:700;font-size:13px;background:var(--card,#fff);padding:1px 6px;border-radius:8px" id="tpPrevGapBeforeLbl">${gb}mm</span></div>
          <div style="color:var(--accent-dark,#c96f8a);font-weight:700">2099-03-02 <span class="muted" style="font-weight:400;color:var(--sub)">(날짜 헤더)</span></div>
          <div id="tpPrevGapAfter" style="height:${ga * 3}px;position:relative"><span style="position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);color:var(--accent);font-weight:700;font-size:13px;background:var(--card,#fff);padding:1px 6px;border-radius:8px" id="tpPrevGapAfterLbl">${ga}mm</span></div>
          <div style="background:var(--card2,#fff8f0);border-radius:6px;padding:6px 10px">09:00 · 카페 <span class="muted">(그날 첫 일정)</span></div>
        </div>
        <div style="display:flex;flex-direction:column;gap:12px;min-width:220px">
          <label class="row" style="gap:8px;justify-content:space-between"><span>날짜 <b>위</b> 간격</span><span><input type="number" id="tpGapBefore" min="0" max="40" value="${gb}" style="width:80px" /> mm</span></label>
          <label class="row" style="gap:8px;justify-content:space-between"><span>날짜 <b>아래</b> 간격</span><span><input type="number" id="tpGapAfter" min="0" max="40" value="${ga}" style="width:80px" /> mm</span></label>
          <button class="primary" id="tpGapSave">간격 저장</button>
          <div id="tpGapMsg" class="muted"></div>
        </div>
      </div>
      <hr style="border:0;border-top:1px dashed var(--line);margin:18px 0" />
      <h3>🏷 섹션 제목 헤더 간격 (PDF 전용, mm)</h3>
      <div class="muted">각 섹션 제목(밴드) 위쪽(이전 내용 → 밴드)과 아래쪽(밴드 → 첫 내용) 여백입니다. 날짜 헤더 간격과 별개입니다.</div>
      <div id="tpHdrGapRows" style="margin-top:10px"></div>
      <button class="primary" id="tpHdrGapSave" style="margin-top:10px">헤더 간격 저장</button>
      <div id="tpHdrGapMsg" class="muted" style="margin-top:6px"></div>
      <hr style="border:0;border-top:1px dashed var(--line);margin:18px 0" />
      <h3>📑 PDF · 인쇄 섹션 순서</h3>
      <div class="muted">PDF와 인쇄(여행 상세) 화면의 섹션 순서를 바꿉니다. ↑ ↓ 버튼으로 순서를 정하고 저장하세요.</div>
      <div id="tpOrderList" style="margin-top:10px"></div>
      <button class="primary" id="tpOrderSave" style="margin-top:10px">순서 저장</button>
      <div id="tpOrderMsg" class="muted" style="margin-top:6px"></div>
    </div>`;
    const syncPreview = (which) => {
      const inp = $(which === "before" ? "#tpGapBefore" : "#tpGapAfter");
      const bar = $(which === "before" ? "#tpPrevGapBefore" : "#tpPrevGapAfter");
      const lbl = $(which === "before" ? "#tpPrevGapBeforeLbl" : "#tpPrevGapAfterLbl");
      const v = Math.max(0, Math.min(40, Number(inp.value) || 0));
      if (bar) bar.style.height = (v * 3) + "px";
      if (lbl) lbl.textContent = v + "mm";
    };
    $("#tpGapBefore").oninput = () => syncPreview("before");
    $("#tpGapAfter").oninput = () => syncPreview("after");
    $("#tpGapSave").onclick = async () => {
      try {
        await _putSettings({ trip_pdf_date_gap_before: Number($("#tpGapBefore").value), trip_pdf_date_gap_after: Number($("#tpGapAfter").value) });
        $("#tpGapMsg").innerHTML = `<span style="color:var(--ok)">✅ 저장됨 — 다음 PDF부터 적용됩니다.</span>`;
      } catch (e) { $("#tpGapMsg").innerHTML = `<span style="color:var(--warn)">저장 실패: ${esc(e.message || String(e))}</span>`; }
    };
    const hdrGaps = JSON.parse(JSON.stringify(st.trip_pdf_header_gaps || {}));
    $("#tpHdrGapRows").innerHTML = Object.keys(LABELS).map((k) => `
      <div class="row" style="gap:10px;padding:6px 0;border-bottom:1px solid var(--line)">
        <span style="flex:1;min-width:140px">${LABELS[k]}</span>
        <label style="font-size:13px">위 <input type="number" data-hdr-before="${k}" min="0" max="40" value="${hdrGaps[k]?.before ?? 12}" style="width:64px" /> mm</label>
        <label style="font-size:13px">아래 <input type="number" data-hdr-after="${k}" min="0" max="40" value="${hdrGaps[k]?.after ?? 8}" style="width:64px" /> mm</label>
      </div>`).join("");
    $("#tpHdrGapSave").onclick = async () => {
      try {
        const gaps = {};
        for (const k of Object.keys(LABELS)) {
          gaps[k] = { before: Number(document.querySelector(`[data-hdr-before="${k}"]`).value),
                      after: Number(document.querySelector(`[data-hdr-after="${k}"]`).value) };
        }
        await _putSettings({ trip_pdf_header_gaps: gaps });
        $("#tpHdrGapMsg").innerHTML = `<span style="color:var(--ok)">✅ 저장됨 — 다음 PDF부터 적용됩니다.</span>`;
      } catch (e) { $("#tpHdrGapMsg").innerHTML = `<span style="color:var(--warn)">저장 실패: ${esc(e.message || String(e))}</span>`; }
    };
    let curOrder = [...order];
    const renderOrder = () => {
      $("#tpOrderList").innerHTML = curOrder.map((k, i) => `<div class="row" style="gap:8px;padding:6px 0;border-bottom:1px solid var(--line)">
        <span style="width:20px;font-weight:700;color:var(--sub)">${i + 1}.</span><span style="flex:1">${LABELS[k]}</span>
        <button class="ghost" data-ord-up="${i}" ${i === 0 ? "disabled" : ""} style="padding:2px 9px">↑</button>
        <button class="ghost" data-ord-down="${i}" ${i === curOrder.length - 1 ? "disabled" : ""} style="padding:2px 9px">↓</button></div>`).join("");
      $("#tpOrderList").querySelectorAll("[data-ord-up]").forEach((b) => b.onclick = () => {
        const i = Number(b.dataset.ordUp); [curOrder[i - 1], curOrder[i]] = [curOrder[i], curOrder[i - 1]]; renderOrder(); });
      $("#tpOrderList").querySelectorAll("[data-ord-down]").forEach((b) => b.onclick = () => {
        const i = Number(b.dataset.ordDown); [curOrder[i + 1], curOrder[i]] = [curOrder[i], curOrder[i + 1]]; renderOrder(); });
    };
    renderOrder();
    $("#tpOrderSave").onclick = async () => {
      try {
        await _putSettings({ trip_pdf_section_order: curOrder });
        $("#tpOrderMsg").innerHTML = `<span style="color:var(--ok)">✅ 저장됨 — PDF와 인쇄 화면에 적용됩니다.</span>`;
      } catch (e) { $("#tpOrderMsg").innerHTML = `<span style="color:var(--warn)">저장 실패: ${esc(e.message || String(e))}</span>`; }
    };
  } else if (_setTab === "artworks") {
    body.innerHTML = `<div class="card"><h3>🎨 작품 게시판</h3>
      <div class="muted">보기 형식과 페이지당 개수의 기본값입니다. 작품 화면 상단 버튼으로도 즉시 바꿀 수 있어요(모바일에서는 1열 미리보기·제목 나열형만 표시됩니다).</div>
      <div class="row" style="margin-top:12px"><span style="width:120px">보기 형식</span>
        <select id="awView">
          <option value="grid1">1열 미리보기</option>
          <option value="grid2">2열 미리보기</option>
          <option value="grid4">4열 미리보기</option>
          <option value="list">제목 나열형</option>
        </select>
        <span style="width:120px">페이지당 개수</span>
        <select id="awSize">
          <option value="6">6개</option><option value="12">12개</option>
          <option value="24">24개</option><option value="48">48개</option>
        </select></div>
      <div class="row" style="margin-top:12px"><button class="primary" id="setSave">💾 설정 저장</button></div></div>`;
    $("#awView").value = st.artworks_view_mode || "grid2";
    $("#awSize").value = String(st.artworks_page_size || 12);
    $("#setSave").onclick = async () => {
      try {
        await _putSettings({ artworks_view_mode: $("#awView").value, artworks_page_size: parseInt($("#awSize").value, 10) });
        alert("저장됐어요 ✓");
      } catch (e) { alert("저장 실패: " + (e.message || e)); }
    };
  } else if (_setTab === "storage") {
    // NAS 저장소(첨부 파일만) — DB·시크릿은 로컬. 기존 파일 이전은 백그라운드 복사 + 진행률 폴링.
    const nas = st.nas || {};
    const renderMig = (m) => {
      const box = document.getElementById("nasMigBox");
      if (!box) return;
      if (m && m.running) {
        box.innerHTML = `<div class="muted">기존 파일 이전 중… <b>${m.percent || 0}%</b> (${m.done || 0}/${m.total || 0} 파일) — ${esc(m.phase || "복사")}</div>
          <div style="background:var(--line);border-radius:6px;height:10px;margin-top:6px;overflow:hidden"><div style="background:var(--ok);height:10px;border-radius:6px;width:${m.percent || 0}%"></div></div>`;
      } else if (m && m.phase === "완료") {
        box.innerHTML = `<div class="muted" style="color:var(--ok)">✅ 이전 완료 — 복사 ${m.copied || 0}·스킵 ${m.skipped || 0} 파일. 새 파일부터 NAS에 저장됩니다.</div>`;
      } else if (m && (m.phase === "실패" || m.phase === "전환 실패")) {
        box.innerHTML = `<div class="muted" style="color:var(--warn)">❌ 이전 실패: ${esc(m.error || "")} — 앱은 로컬 저장을 계속합니다.</div>`;
      } else { box.innerHTML = ""; }
    };
    const pollNas = () => {
      if (window._nasPoll) clearInterval(window._nasPoll);
      window._nasPoll = setInterval(async () => {
        try {
          const s = await api("/settings/nas/status");
          renderMig(s.migration);
          if (s.migration && !s.migration.running) {
            clearInterval(window._nasPoll); window._nasPoll = null;
            const msg = document.getElementById("nasMsg");
            if (msg) msg.textContent = s.migration.phase === "완료"
              ? "NAS 저장소를 사용하게 했어요. 이제 새 파일이 NAS에 저장됩니다."
              : "이전 실패 — 주소·자격증명을 확인하세요.";
            setTimeout(() => viewSettings(), 900);
          }
        } catch (e) { if (window._nasPoll) { clearInterval(window._nasPoll); window._nasPoll = null; } }
      }, 1200);
    };
    body.innerHTML = `<div class="card"><h3>🗄️ 저장소 — 첨부 파일 저장 위치 (로컬 ↔ NAS)</h3>
      <div class="muted">사진·영상·음성 등 <b>첨부 파일</b>만 NAS에 저장해요. <b>데이터베이스(portal.db)·시크릿·인증서는 항상 로컬</b>(data/)에 둡니다 — DB를 공유 폴더에 올리면 동시 쓰기에서 손상될 수 있어서예요.</div>
      <div class="row" style="margin-top:10px"><span class="muted" style="width:120px">현재 저장 위치</span>
        <b>${nas.active ? "NAS — " + esc(nas.path || "") : "로컬 (data/files)"}</b></div>
      <div id="nasMigBox" style="margin-top:8px"></div>
      <hr style="border:0;border-top:1px dashed var(--line);margin:14px 0">
      <h3 style="font-size:15px;margin:0">NAS 연결</h3>
      <div class="row" style="margin-top:8px"><span class="muted" style="width:110px">NAS 주소</span>
        <input id="nasPath" class="grow" placeholder="NAS 공유 폴더 주소 또는 매핑 드라이브 경로" value="${esc(nas.path || "")}" /></div>
      <div class="row" style="margin-top:6px"><span class="muted" style="width:110px">사용자 이름</span>
        <input id="nasUser" class="grow" placeholder="NAS 로그인 사용자 (필요한 경우)" value="${esc(nas.user || "")}" autocomplete="off" /></div>
      <div class="row" style="margin-top:6px"><span class="muted" style="width:110px">비밀번호</span>
        <input id="nasPass" type="password" class="grow" placeholder="${nas.has_password ? "저장됨 — 변경할 때만 입력" : "NAS 로그인 비밀번호 (필요한 경우)"}" autocomplete="new-password" /></div>
      <div class="row" style="margin-top:12px">
        <button class="ghost" id="nasTest">🧪 연결 테스트</button>
        <button class="primary" id="nasEnable">💾 NAS에 저장 사용</button>
        ${nas.active ? `<button class="ghost" id="nasDisable">🔙 로컬로 돌아가기</button>` : ""}
      </div>
      <div id="nasMsg" class="muted" style="margin-top:8px"></div>
      <div class="muted" style="margin-top:10px">· 주소는 UNC 공유 폴더(서버 이름 + 공유 폴더)나 Windows에 매핑한 드라이브 문자 모두 사용할 수 있어요.<br>· 자격증명은 <b>data/secrets/nas.json</b>(비밀값, git 제외)에 저장되고 설정 JSON 내보내기에는 <b>포함되지 않아요</b>.<br>· [💾 NAS에 저장 사용]을 누르면 기존 파일을 NAS로 복사합니다(위 진행률 표시). 복사가 끝나면 <b>새 파일부터</b> NAS에 저장되고, 로컬 원본은 백업으로 그대로 남아요.<br>· 서버를 다시 켤 때 NAS에 접속 못 하면 자동으로 로컬 저장으로 폴백해요.</div></div>`;
    renderMig(nas.migration);
    if (nas.migration && nas.migration.running) pollNas();
    document.getElementById("nasTest").onclick = async () => {
      const msg = document.getElementById("nasMsg");
      msg.textContent = "⏳ 연결 테스트 중…(최대 20초)";
      try {
        const r = await api("/settings/nas/test", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ path: document.getElementById("nasPath").value.trim(),
            user: document.getElementById("nasUser").value.trim(),
            password: document.getElementById("nasPass").value }) });
        msg.textContent = (r.ok ? "✅ " : "❌ ") + (r.detail || "") + (r.ms ? " — " + r.ms + "ms" : "");
      } catch (e) { msg.textContent = "❌ 테스트 실패: " + (e.message || e); }
    };
    document.getElementById("nasEnable").onclick = async () => {
      const msg = document.getElementById("nasMsg");
      const path = document.getElementById("nasPath").value.trim();
      if (!path) { msg.textContent = "NAS 주소를 입력하세요."; return; }
      msg.textContent = "⏳ NAS 접속 확인 중…";
      try {
        const r = await api("/settings/nas/enable", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ path, user: document.getElementById("nasUser").value.trim(),
            password: document.getElementById("nasPass").value }) });
        msg.textContent = "✅ 접속 확인 — 기존 파일 이전을 시작했어요.";
        renderMig(r.status && r.status.migration);
        pollNas();
      } catch (e) { msg.textContent = "❌ " + (e.message || e); }
    };
    const dis = document.getElementById("nasDisable");
    if (dis) dis.onclick = async () => {
      if (!confirm("NAS 저장소를 끄고 로컬 저스로 돌아갈까요? NAS 사용 중 올라간 파일은 NAS에 남아 있어요.")) return;
      try {
        const r = await api("/settings/nas/disable", { method: "POST" });
        alert(r.note || "로컬 저장으로 전환했어요.");
        viewSettings();
      } catch (e) { const m = document.getElementById("nasMsg"); if (m) m.textContent = "❌ " + (e.message || e); }
    };
  } else {
    body.innerHTML = `<div class="card"><div class="muted">준비 중입니다. 추후 수정 예정.</div></div>`;
  }
}
