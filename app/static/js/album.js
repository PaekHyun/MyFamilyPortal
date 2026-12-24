// ── 모듈 10: 앨범 ───────────────────────────────
import { API, $, api, esc, post, view, today } from "./core.js";

export async function viewAlbum() {
  const d = await api("/album/exports");
  const v = view();
  // 성장 내보내기(modules='progress')는 이력 목록에서 '성장 · 월간/주간'으로 구분 표기
  const expTag = (x) => {
    if (x.modules === "trips") return "여행";
    if (x.modules !== "progress") return "앨범";
    let m = "";
    try { m = JSON.parse(x.options_json || "{}").mode === "weekly" ? "주간" : "월간"; } catch (e) { /* 구 행 */ }
    return `성장 · ${m}`;
  };
  v.innerHTML = `
    <div class="card" style="margin-bottom:16px">
      <h3>연간 앨범 내보내기 (PDF)</h3>
      <div class="row">
        <input type="date" id="alFrom" /><input type="date" id="alTo" />
        <button class="primary" id="alGo">PDF 생성</button>
      </div>
      <div class="muted">아이 일기 · 부모 일기 · 가족 게시판을 지정 기간으로 묶어 PDF로 만듭니다.</div>
    </div>
    <div class="card" style="margin-bottom:16px">
      <h3>성장 내보내기 (PDF)</h3>
      <div class="row">
        <select id="pgExpMode"><option value="monthly">월간</option><option value="weekly">주간</option></select>
        <input type="date" id="pgExpFrom" /><input type="date" id="pgExpTo" />
        <button class="primary" id="pgExpGo">PDF 생성</button>
      </div>
      <div class="muted">성장 그래프와 매일의 LLM 평가를 기간별로 내보냅니다 — <b>월간</b>=달력월별 그래프, <b>주간</b>=월~일 주별 그래프. PDF는 표지(요약) 후 기간별로 [그래프 + 그 기간의 매일 평가]가 바로 이어지는 구성이에요. 이미 생성된 평가만 포함해요.</div>
    </div>
    <div class="card"><h3>내보내기 이력</h3><ul>${d.exports.map((x) => `<li>${esc(expTag(x))} ${esc(x.date_from)} ~ ${esc(x.date_to)} <span class="tag">${x.bytes || 0}bytes</span> <a href="${API}/album/export/${x.id}/download">다운로드</a> <button class="ghost" data-aldel="${x.id}" title="이력 삭제(PDF 파일도 함께 삭제)" style="color:var(--warn)">✕</button></li>`).join("") || "<li class='muted'>없음</li>"}</ul></div>`;
  $("#alGo").onclick = async (ev) => {
    const b = ev.currentTarget; b.disabled = true; const old = b.textContent; b.textContent = "PDF 생성 중…";
    try {
      await post("/album/export", { date_from: $("#alFrom").value || "1900-01-01", date_to: $("#alTo").value || "2999-12-31" });
      b.textContent = "생성 완료 ✓";
    } catch (e) { b.textContent = "실패"; alert("PDF 생성 실패: " + (e.message || e)); }
    setTimeout(() => { b.textContent = old; b.disabled = false; viewAlbum(); }, 1200);
  };
  // 성장 내보내기 — 기본 기간: 이번 달 1일 ~ 오늘
  const t0 = today();
  $("#pgExpFrom").value = t0.slice(0, 7) + "-01";
  $("#pgExpTo").value = t0;
  $("#pgExpGo").onclick = async (ev) => {
    const b = ev.currentTarget; b.disabled = true; const old = b.textContent; b.textContent = "PDF 생성 중…";
    try {
      const r = await post("/progress/export", { mode: $("#pgExpMode").value, date_from: $("#pgExpFrom").value, date_to: $("#pgExpTo").value });
      b.textContent = `생성 완료 ✓ (${Math.round((r.bytes || 0) / 1024)}KB)`;
    } catch (e) { b.textContent = "실패"; alert("성장 PDF 생성 실패: " + (e.message || e)); }
    setTimeout(() => { b.textContent = old; b.disabled = false; viewAlbum(); }, 1200);
  };
  v.querySelectorAll("[data-aldel]").forEach((b) => b.onclick = async () => {
    if (!confirm("이 내보내기 이력을 삭제할까요? PDF 파일도 함께 삭제돼요.")) return;
    await api(`/album/export/${b.dataset.aldel}`, { method: "DELETE" });
    viewAlbum();
  });
}
