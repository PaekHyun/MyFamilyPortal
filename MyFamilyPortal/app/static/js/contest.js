// ── 모듈 6 확장: 말하기 대회 — 학습(촬영 → 저장만 → 나중에 평가) ──
import { API, $, api, esc, del, post } from "./core.js";
import { CT_PARTS } from "./contest-manage.js";

let CTL_TOPIC = null, CTL_PART = "siyeon", CTL_SCRIPT = null, CTL_MASK = true;
let _rec = null;   // {stream, mediaRec, chunks, actx, proc, src, sink, audioChunks, t0}

// ── 16-bit PCM WAV 인코더(평가용) ──
function _encodeWav(chunks, rate) {
  const n = chunks.reduce((a, c) => a + c.length, 0);
  const buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
  const ws = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  ws(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); ws(8, "WAVE"); ws(12, "fmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true);
  v.setUint16(32, 2, true); v.setUint16(34, 16, true); ws(36, "data"); v.setUint32(40, n * 2, true);
  let o = 44;
  for (const c of chunks) for (const x of c) { v.setInt16(o, Math.max(-1, Math.min(1, x)) * 32767, true); o += 2; }
  return new Blob([buf], { type: "audio/wav" });
}

export async function enContest() {
  const body = $("#enModeBody");
  if (!body) return;
  const topics = (await api("/contest/topics")).topics || [];
  if (!CTL_TOPIC || !topics.some((t) => t.id === CTL_TOPIC)) CTL_TOPIC = topics[0]?.id || null;
  const scripts = CTL_TOPIC ? ((await api(`/contest/scripts?topic_id=${CTL_TOPIC}`)).scripts || []) : [];
  const mine = scripts.filter((s) => s.participant === CTL_PART);
  if (!CTL_SCRIPT || !mine.some((s) => s.id === CTL_SCRIPT)) CTL_SCRIPT = mine[0]?.id || null;
  const script = scripts.find((s) => s.id === CTL_SCRIPT) || null;
  const attempts = script ? ((await api(`/contest/attempts?script_id=${script.id}`)).attempts || []) : [];

  const scoreBadge = (a) => a.score == null ? "" :
    `<span class="tag" style="font-size:15px;background:${a.score >= 90 ? "#c8e6c9" : a.score >= 70 ? "#ffe0a3" : "#f4b8b0"}">${a.score >= 90 ? "🌟" : a.score >= 70 ? "👍" : "💪"} ${a.score}점</span>`;
  const statusBadge = (a) => a.status === "evaluated"
    ? '<span class="tag" style="background:#c8e6c9">✅ 평가 완료</span>'
    : a.status === "failed" ? '<span class="tag" style="background:#f4b8b0">❌ 평가 실패(재시도 가능)</span>'
    : '<span class="tag" style="background:#e3f2fd">⏳ 평가 대기</span>';

  body.innerHTML = `
    ${!topics.length ? '<div class="card"><h3>🏆 말하기 대회</h3><div class="muted">자료관리에서 주제와 대본을 먼저 만들어 주세요.</div></div>' : `
    <div class="card"><h3>🏆 말하기 대회</h3>
      <div class="row">
        <select id="ctlTopic">${topics.map((t) => `<option value="${t.id}" ${t.id === CTL_TOPIC ? "selected" : ""}>${esc(t.title)}</option>`).join("")}</select>
        <select id="ctlPart">${CT_PARTS.map(([k, l]) => `<option value="${k}" ${k === CTL_PART ? "selected" : ""}>${l}</option>`).join("")}</select>
        <select id="ctlScript" ${mine.length ? "" : "disabled"}>${mine.map((s) => `<option value="${s.id}" ${s.id === CTL_SCRIPT ? "selected" : ""}>${esc(s.level || "수준 없음")} · ${esc((s.script_en || "").slice(0, 30))}…</option>`).join("") || '<option value="">대본이 없어요</option>'}</select>
      </div>
      ${script ? `<div style="margin-top:12px">
        <div class="row" style="align-items:center;gap:6px"><button type="button" id="ctlMaskBtn" class="${CTL_MASK ? "active" : ""}" style="padding:2px 10px" aria-pressed="${CTL_MASK}"><span id="ctlMaskIco">${CTL_MASK ? "☑" : "☐"}</span> 대본 가리기(외운 상태로 연습)</button></div>
        <div id="ctlScriptText" style="margin-top:8px;font-size:20px;line-height:1.8;${CTL_MASK ? "filter:blur(7px);user-select:none" : ""}">${esc(script.script_en)}</div>
        ${script.script_ko ? `<div class="muted" style="margin-top:6px;line-height:1.7">${esc(script.script_ko)}</div>` : ""}
      </div>` : '<div class="muted" style="margin-top:10px">이 참여자의 대본이 없습니다 — 자료관리에서 만들어 주세요.</div>'}
      ${script ? `<hr style="border:0;border-top:1px dashed var(--line);margin:14px 0">
      <div class="row">
        <button class="primary" id="ctlRec" ${script ? "" : "disabled"}>🎥 촬영 시작</button>
        <span class="muted" id="ctlRecMsg">촬영하면 영상은 기록용으로, 음성은 평가용으로 저장돼요. 평가는 나중에 할 수 있습니다.</span>
      </div>
      <div id="ctlPreviewWrap" style="margin-top:8px"></div>` : ""}
    </div>
    ${script ? `<div class="card" style="margin-top:12px"><h3>촬영 기록 (${attempts.length})</h3>
      <div class="row" style="margin-bottom:8px"><button class="ghost" id="ctlEvalAll" ${attempts.some((a) => a.status !== "evaluated") ? "" : "disabled"}>🔍 평가 대기 중인 것 모두 평가</button>
      <span class="muted" id="ctlEvalMsg">평가에는 Azure + STT + LLM이 돌아서 시간이 걸릴 수 있어요.</span></div>
      ${attempts.map((a) => `<div style="border:1px solid var(--line);border-radius:8px;padding:8px;margin-bottom:8px">
        <div class="row"><span class="muted">${esc(a.created_at || "")}</span>${statusBadge(a)}${scoreBadge(a)}
          ${a.status !== "evaluated" ? `<button class="primary" data-cte="${a.id}" style="padding:1px 8px">🔍 평가하기</button>` : ""}
          <button class="ghost" data-ctdel="${a.id}" style="padding:1px 6px;color:var(--warn)">🗑 삭제</button></div>
        ${a.video_path ? `<video controls playsinline preload="metadata" style="width:100%;max-width:420px;border-radius:8px;margin-top:8px" src="${API}/contest/attempts/${a.id}/video"></video>` : ""}
        ${a.status === "evaluated" && a.feedback ? `<div style="margin-top:8px;line-height:1.7">${esc(a.feedback)}</div>` : ""}
        ${a.stt_text ? `<div class="muted" style="margin-top:4px">STT 인식: ${esc(a.stt_text)}</div>` : ""}
      </div>`).join("") || '<div class="muted">아직 촬영이 없습니다.</div>'}
    </div>` : ""}`}`;

  $("#ctlTopic").onchange = (e) => { CTL_TOPIC = parseInt(e.target.value, 10); CTL_SCRIPT = null; enContest(); };
  $("#ctlPart").onchange = (e) => { CTL_PART = e.target.value; CTL_SCRIPT = null; enContest(); };
  const scSel = $("#ctlScript"); if (scSel) scSel.onchange = (e) => { CTL_SCRIPT = parseInt(e.target.value, 10); enContest(); };
  const mk = $("#ctlMaskBtn");
  if (mk) mk.onclick = () => {
    // 버튼 토글(체크박스+라벨 조합의 이중 발동 방지) — 제자리에서만 가림
    CTL_MASK = !CTL_MASK;
    mk.classList.toggle("active", CTL_MASK);
    mk.setAttribute("aria-pressed", String(CTL_MASK));
    mk.firstChild.textContent = CTL_MASK ? "☑" : "☐";
    const d = $("#ctlScriptText");
    if (d) { d.style.filter = CTL_MASK ? "blur(7px)" : ""; d.style.userSelect = CTL_MASK ? "none" : ""; }
  };
  const recBtn = $("#ctlRec");
  if (recBtn) recBtn.onclick = () => { _rec ? _stopRec() : _startRec(); };
  const ea = $("#ctlEvalAll");
  if (ea) ea.onclick = async () => {
    const pend = attempts.filter((a) => a.status !== "evaluated");
    for (let i = 0; i < pend.length; i++) {
      $("#ctlEvalMsg").textContent = `평가 중… ${i + 1}/${pend.length} (LLM 생성 포함, 잠시 기다려 주세요)`;
      await post(`/contest/attempts/${pend[i].id}/evaluate`, {}).catch(() => {});
    }
    enContest();
  };
  body.querySelectorAll("[data-cte]").forEach((x) => x.onclick = async () => {
    x.disabled = true; x.textContent = "평가 중…";
    await post(`/contest/attempts/${x.dataset.cte}/evaluate`, {}).catch(() => {});
    enContest();
  });
  body.querySelectorAll("[data-ctdel]").forEach((x) => x.onclick = async () => {
    if (!confirm("이 촬영 기록(영상·음성)을 삭제할까요?")) return;
    await del(`/contest/attempts/${x.dataset.ctdel}`).catch(() => {});
    enContest();
  });
}

async function _startRec() {
  if (!navigator.mediaDevices?.getUserMedia) return alert("이 브라우저는 카메라/마이크를 지원하지 않습니다.");
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: true }); }
  catch (e) { return alert("카메라/마이크 권한이 필요합니다: " + (e.message || e)); }
  const wrap = $("#ctlPreviewWrap");
  wrap.innerHTML = `<div style="display:inline-block;border:2px solid var(--warn);border-radius:10px;padding:6px;background:#000">
      <div style="color:#fff;font-size:13px;margin-bottom:4px">🔴 촬영 중 <span id="ctlRecTime">0:00</span></div>
      <video id="ctlPrev" autoplay muted playsinline style="width:100%;max-width:400px;border-radius:8px;display:block"></video>
    </div>`;
  $("#ctlPrev").srcObject = stream;
  const mime = ["video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm", "video/mp4"].find((m) => MediaRecorder.isTypeSupported(m)) || "";
  const mr = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
  const chunks = [];
  mr.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
  mr.start();
  // 평가용 WAV: 같은 스트림의 오디오를 PCM으로 따로 캡처
  const actx = new (window.AudioContext || window.webkitAudioContext)();
  const src = actx.createMediaStreamSource(stream);
  const proc = actx.createScriptProcessor(4096, 1, 1);
  const sink = actx.createGain(); sink.gain.value = 0;
  const audioChunks = [];
  proc.onaudioprocess = (e) => audioChunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
  src.connect(proc); proc.connect(sink); sink.connect(actx.destination);
  _rec = { stream, mediaRec: mr, chunks, actx, proc, src, sink, audioChunks, t0: Date.now() };
  _rec.timer = setInterval(() => {
    const el2 = $("#ctlRecTime"); if (!el2) return clearInterval(_rec.timer);
    const s = Math.floor((Date.now() - _rec.t0) / 1000);
    el2.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  }, 500);
  $("#ctlRec").textContent = "⏹ 정지 · 저장";
  $("#ctlRecMsg").textContent = "촬영 중… 대본을 말하고 정지하면 저장됩니다.";
}

async function _stopRec() {
  const r = _rec; if (!r) return; _rec = null;
  clearInterval(r.timer);
  r.mediaRec.stop();
  const videoBlob = await new Promise((res) => { r.mediaRec.onstop = () => res(new Blob(r.chunks, { type: r.mediaRec.mimeType || "video/webm" })); });
  const wavBlob = _encodeWav(r.audioChunks, r.actx.sampleRate);
  try { r.proc.disconnect(); r.src.disconnect(); r.sink.disconnect(); } catch (e) {}
  try { await r.actx.close(); } catch (e) {}
  r.stream.getTracks().forEach((t) => t.stop());
  $("#ctlRec").textContent = "🎥 촬영 시작";
  $("#ctlRecMsg").textContent = "업로드 중… (영상은 기록용, 음성은 평가용)";
  const fd = new FormData();
  fd.append("script_id", String(CTL_SCRIPT));
  fd.append("participant", CTL_PART);
  fd.append("video", videoBlob, "contest.webm");
  fd.append("audio", wavBlob, "contest.wav");
  try {
    const resp = await fetch(`${API}/contest/attempts/upload`, { method: "POST", body: fd });
    if (!resp.ok) throw new Error((await resp.json().catch(() => ({}))).detail || resp.statusText);
    $("#ctlRecMsg").textContent = "✅ 저장됐어요 — 평가는 아래 기록에서 나중에 할 수 있습니다.";
  } catch (e) {
    $("#ctlRecMsg").textContent = "저장 실패: " + (e.message || e);
  }
  enContest();
}
