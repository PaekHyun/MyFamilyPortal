// MyFamilyPortal core — 공통 DOM/fetch 유틸과 설정 캐시.
// (구 app.js 분할 — 원본 백업: app.js.bak)
export const API = "/api/v1";
export const $ = (s, el = document) => el.querySelector(s);
export const el = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstChild; };
export const esc = (s) => (s ?? "").toString().replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
// 개행 보존(esc 후 줄바꿈만 <br> 로). 사용자 입력 표시용.
export const nl2br = (s) => esc(s).replace(/\r?\n/g, "<br>");
// 로컬 날짜(YYYY-MM-DD) — toISOString()은 UTC라 KST 새벽 0~9시에 '어제'가 보이는 버그가 있었다(2026-12-18 수정).
// 서버(utils.now_iso)는 머신 로컬 시각을 쓰므로 로컬 날짜와 일치해야 캘린더·일기의 '오늘'이 홈과 맞게 나온다.
export const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
export const pad2 = (n) => String(n).padStart(2, "0");
// ISO8601(2026-12-09T21:00:00+09:00)을 보기 좋게: '2026-12-09 21:00'
export const fmtWhen = (s) => {
  if (!s) return "";
  return String(s).replace("T", " ").slice(0, 16);
};
export async function api(path, opts) {
  const r = await fetch(API + path, opts);
  if (!r.ok) {
    // 에러 본문에서 detail 추출 (원문 JSON이 화면에 노출되지 않게)
    const t = await r.text();
    let msg = t.slice(0, 200);
    try { const j = JSON.parse(t); if (j && j.detail) msg = String(j.detail).slice(0, 200); } catch { /* 원문 유지 */ }
    throw new Error(msg);
  }
  return r.headers.get("content-type")?.includes("json") ? r.json() : r;
}
export async function post(path, body) {
  return api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
}
export async function patch(path, body) {
  return api(path, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
}
export async function del(path) {
  return api(path, { method: "DELETE" });
}
export async function upload(path, files, onProgress) {
  const fd = new FormData();
  for (const f of files) fd.append("files", f);
  if (!onProgress) return api(path, { method: "POST", body: fd });
  // 진행률 표시 업로드 — fetch에는 진행 이벤트가 없어 XHR 사용(다중 파일은 합산 진행률).
  // 에러 본문 detail 추출은 api()와 동일 규칙.
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", API + path);
    if (xhr.upload) {
      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable && ev.total > 0) onProgress(Math.min(99, Math.round((ev.loaded * 100) / ev.total)));
      };
    }
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        let j = {};
        try { j = JSON.parse(xhr.responseText); } catch { /* 본문 없으면 빈 객체 */ }
        resolve(j);
      } else {
        let msg = `HTTP ${xhr.status}`;
        try { const j = JSON.parse(xhr.responseText); if (j && j.detail) msg = String(j.detail).slice(0, 200); } catch { /* 원문 유지 */ }
        reject(new Error(msg));
      }
    };
    xhr.onerror = () => reject(new Error("네트워크 오류"));
    xhr.send(fd);
  });
}
export const view = () => $("#view");

// 설정값(줄간격 등) 전역 캐시 — ES 모듈에서는 import 바인딩을 재대입할 수 없으므로
// 객체를 제자리에서 Object.assign 으로 갱신한다(공유 참조라 모든 모듈에 즉시 반영됨).
export const _cfg = { pa_line_height: 1.6, bd_line_height: 1.6, en_line_height: 1.8, en_ko_line_height: 1.8, en_ko_font_size: 22, en_fb_font_size: 18, en_fb_line_height: 1.8, en_wrap_pages: 0, pic_level_count: 5 };
export async function loadCfg() { try { const s = await api("/settings"); Object.assign(_cfg, s); } catch (e) {} }
export const lhOf = (v) => (v || 1.6).toString().replace(/[^0-9.]/g, "") || "1.6";

// 사진 클릭 시 큰 화면(라이트박스). dialog 안에 넣어야 dialog 위에 보인다.
export function lightbox(src, parent) {
  const box = el(`<div class="lightbox"><img src="${src}" /></div>`);
  box.onclick = (ev) => { ev.stopPropagation(); box.remove(); };
  (parent || document.body).appendChild(box);
}
