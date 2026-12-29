// 음성 녹음(MediaRecorder) 공용 대화상자 — 모듈 3(아이 일기)·4(부모 일기)에서 공용.
import { api, el, esc } from "./core.js";

export function recordDialog() {
  return new Promise((resolve) => {
    const dlg = el(`<dialog><div class="body">
      <h3>🎙 음성 녹음</h3>
      <div class="muted" id="recState">대기 중</div>
      <div class="row" style="margin-top:10px">
        <button class="primary" id="recStart">● 녹음 시작</button>
        <button class="ghost" id="recStop" disabled>■ 정지</button>
      </div>
      <div class="row" style="margin-top:10px;justify-content:flex-end">
        <button class="ghost" id="recCancel">취소</button>
        <button class="primary" id="recUse" disabled>이 음성 사용</button>
      </div></div></dialog>`);
    document.body.appendChild(dlg); dlg.showModal();
    let rec = null, chunks = [], blob = null, mime = "", silTimer = null, actx = null;
    dlg.querySelector("#recStart").onclick = async () => {
      const st2 = dlg.querySelector("#recState");
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        st2.innerHTML = "⚠️ 이 브라우저에서는 마이크 기능을 쓸 수 없습니다.<br>" + micHint();
        st2.style.color = "var(--warn)";
        return;
      }
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        mime = MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "";
        rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
        chunks = [];
        rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
        rec.onstop = () => {
          if (silTimer) { clearInterval(silTimer); silTimer = null; }
          if (actx) { try { actx.close(); } catch (e) {} actx = null; }
          blob = new Blob(chunks, { type: mime || "audio/webm" });
          st2.textContent = "녹음 완료 (" + Math.round(blob.size / 1024) + "KB)";
          st2.style.color = "var(--ok)";
          dlg.querySelector("#recUse").disabled = false;
          stream.getTracks().forEach((t) => t.stop());
        };
        rec.start();
        st2.textContent = "● 녹음 중… (■ 정지 버튼, 또는 무음 3초 지속 시 자동 정지)";
        st2.style.color = "var(--warn)";
        // 무음 자동 정지: Web Audio RMS — 임계치 미만 소리가 3초 연속이면 정지(정지를 깜빡 잊어도 안전)
        try {
          actx = new (window.AudioContext || window.webkitAudioContext)();
          const asrc = actx.createMediaStreamSource(stream);
          const an = actx.createAnalyser();
          an.fftSize = 1024;
          asrc.connect(an);
          const buf = new Float32Array(an.fftSize);
          let silentMs = 0;
          silTimer = setInterval(() => {
            if (!rec || rec.state === "inactive") { if (silTimer) { clearInterval(silTimer); silTimer = null; } return; }
            an.getFloatTimeDomainData(buf);
            let sum = 0;
            for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
            if (Math.sqrt(sum / buf.length) < 0.012) {   // 무음 임계치 — 시끄러운 환경에서 잘 끊기면 이 값을 올림
              silentMs += 200;
              if (silentMs >= 3000) { st2.textContent = "🔇 무음이 감지되어 자동 정지합니다"; if (rec.state !== "inactive") rec.stop(); }
            } else silentMs = 0;
          }, 200);
        } catch (e) { /* Web Audio 미지원 브라우저면 수동 정지만 */ }
        dlg.querySelector("#recStart").disabled = true;
        dlg.querySelector("#recStop").disabled = false;
      } catch (e) {
        st2.innerHTML = micError(e);
        st2.style.color = "var(--warn)";
      }
    };
    dlg.querySelector("#recStop").onclick = () => { if (rec && rec.state !== "inactive") rec.stop(); dlg.querySelector("#recStop").disabled = true; };
    dlg.querySelector("#recCancel").onclick = () => { if (rec && rec.state !== "inactive") rec.stop(); dlg.remove(); resolve(null); };
    dlg.querySelector("#recUse").onclick = () => { dlg.remove(); resolve(blob); };
  });
}
// 마이크 오류 시 상황에 맞는 안내
function micHint() {
  if (!window.isSecureContext) {
    return "마이크는 <b>https</b> 또는 <b>127.0.0.1/localhost</b> 에서만 열립니다.<br>서버를 <b>python serve.py https</b> 로 실행하고 <b>https://<IP>:8788</b> 로 접속하세요.";
  }
  return "주소창의 자물쇠/사이트 설정에서 <b>마이크 허용</b>을 확인하세요.";
}
function micError(e) {
  const n = (e && e.name) || "";
  if (n === "NotAllowedError" || n === "SecurityError")
    return "⚠️ 마이크 권한이 거부되었습니다.<br>주소창의 자물쇠 아이콘 → <b>마이크 허용</b>으로 바꾼 뒤 다시 시도하세요.";
  if (n === "NotFoundError" || n === "DevicesNotFoundError")
    return "⚠️ 마이크 장치를 찾을 수 없습니다. 마이크 연결을 확인하세요.";
  if (!window.isSecureContext)
    return "⚠️ 마이크를 열 수 없습니다(안전하지 않은 연결).<br>" + micHint();
  return "⚠️ 마이크를 열 수 없습니다: " + esc(n || (e && e.message) || "알 수 없음");
}

export async function uploadVoice(url, blob, fname) {
  const fd = new FormData();
  fd.append("file", blob, fname || "voice.webm");
  return api(url, { method: "POST", body: fd });
}

// ── 제자리 녹음(WAV 캡처) — 모듈 6 발음 채점 전용 ─────────────────────
// recordDialog(MediaRecorder webm·일기용)와 다름: Azure 발음 평가(PA)는 16bit PCM WAV를 요구해서
// ScriptProcessor로 PCM을 직접 캡처 → 16kHz mono 16bit WAV로 조립해 반환(서버 변환 불필요).
// 무음 3초 자동 정지(RMS 0.012)는 일기 dialog와 동일 기준.
// opts: {onState("recording"), onError(html), onDone(blob, seconds, autoStopped)}
export function createMicRecorder(opts = {}) {
  let stream = null, actx = null, src = null, proc = null, sink = null;
  let chunks = [], silentMs = 0, t0 = 0, active = false;
  function cleanup() {
    active = false;
    try { if (proc) { proc.onaudioprocess = null; proc.disconnect(); } } catch (e) {}
    try { if (src) src.disconnect(); } catch (e) {}
    try { if (sink) sink.disconnect(); } catch (e) {}
    try { if (stream) stream.getTracks().forEach((t) => t.stop()); } catch (e) {}
    try { if (actx) actx.close(); } catch (e) {}
    proc = src = sink = stream = actx = null;
    chunks = [];
  }
  const api = {
    get active() { return active; },
    async start() {
      if (active) return true;
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        opts.onError && opts.onError(micHint());
        return false;
      }
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        actx = new (window.AudioContext || window.webkitAudioContext)();
        src = actx.createMediaStreamSource(stream);
        proc = actx.createScriptProcessor(4096, 1, 1);
        sink = actx.createGain();
        sink.gain.value = 0;                       // 스피커 출력 방지(먹먹음/하울링 방지)
        chunks = []; silentMs = 0; t0 = Date.now(); active = true;
        proc.onaudioprocess = (e) => {
          const d = e.inputBuffer.getChannelData(0);
          chunks.push(new Float32Array(d));
          let sum = 0;
          for (let i = 0; i < d.length; i++) sum += d[i] * d[i];
          if (Math.sqrt(sum / d.length) < 0.012) { // 무음 임계치 — 일기와 동일
            silentMs += (d.length / (actx ? actx.sampleRate : 16000)) * 1000;
            if (silentMs >= 3000) api.stop(true);  // 무음 3초 → 자동 정지
          } else silentMs = 0;
        };
        src.connect(proc); proc.connect(sink); sink.connect(actx.destination);
        opts.onState && opts.onState("recording");
        return true;
      } catch (e) {
        cleanup();
        opts.onError && opts.onError(micError(e));
        return false;
      }
    },
    stop(auto) {
      if (!active) return;
      const secs = (Date.now() - t0) / 1000;
      const rate = actx ? actx.sampleRate : 16000;
      const all = concatFloat32(chunks);
      cleanup();
      opts.onDone && opts.onDone(encodeWav(all, rate), secs, !!auto);
    },
  };
  return api;
}

function concatFloat32(list) {
  let n = 0;
  for (const c of list) n += c.length;
  const out = new Float32Array(n);
  let o = 0;
  for (const c of list) { out.set(c, o); o += c.length; }
  return out;
}

// 단순 선형 보간 리샘플(48k→16k 등) — ASR 용도로 충분
function resample(data, fromRate, toRate) {
  if (fromRate === toRate) return data;
  const ratio = fromRate / toRate;
  const outLen = Math.max(1, Math.floor(data.length / ratio));
  const out = new Float32Array(outLen);
  for (let i = 0; i < outLen; i++) {
    const pos = i * ratio;
    const i0 = Math.floor(pos);
    const frac = pos - i0;
    const a = data[i0] || 0;
    const b = data[i0 + 1] !== undefined ? data[i0 + 1] : a;
    out[i] = a * (1 - frac) + b * frac;
  }
  return out;
}

// Float32 PCM → 16kHz mono 16bit WAV Blob (RIFF header 포함)
function encodeWav(samples, srcRate) {
  const pcm = resample(samples, srcRate, 16000);
  const buf = new ArrayBuffer(44 + pcm.length * 2);
  const v = new DataView(buf);
  const ws = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  ws(0, "RIFF"); v.setUint32(4, 36 + pcm.length * 2, true); ws(8, "WAVE");
  ws(12, "fmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, 16000, true); v.setUint32(28, 32000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  ws(36, "data"); v.setUint32(40, pcm.length * 2, true);
  let o = 44;
  for (let i = 0; i < pcm.length; i++, o += 2) {
    const s = Math.max(-1, Math.min(1, pcm[i]));
    v.setInt16(o, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buf], { type: "audio/wav" });
}
