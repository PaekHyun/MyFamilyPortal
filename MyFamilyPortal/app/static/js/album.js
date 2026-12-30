// ── 모듈 10: 앨범 ───────────────────────────────
import { API, $, api, esc, post, view, today } from "./core.js";

export async function viewAlbum() {
  const d = await api("/album/exports");
  const v = view();
  // 성장 내보내기(modules='progress')는 이력 목록에서 '성장 · 월간/주간'으로 구분 표기
  const expTag = (x) => (x.modules === "trips" ? "여행" : "앨범");
  v.innerHTML = `
    <div class="card" style="margin-bottom:16px">
      <h3>연간 앨범 내보내기 (PDF)</h3>
      <div class="row">
        <input type="date" id="alFrom" /><input type="date" id="alTo" />
        <button class="primary" id="alGo">PDF 생성</button>
      </div>
      <div class="muted">아이 일기 · 부모 일기 · 가족 게시판을 지정 기간으로 묶어 PDF로 만듭니다.</div>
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
  v.querySelectorAll("[data-aldel]").forEach((b) => b.onclick = async () => {
    if (!confirm("이 내보내기 이력을 삭제할까요? PDF 파일도 함께 삭제돼요.")) return;
    await api(`/album/export/${b.dataset.aldel}`, { method: "DELETE" });
    viewAlbum();
  });
}
