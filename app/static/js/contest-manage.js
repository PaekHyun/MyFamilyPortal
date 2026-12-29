// ── 모듈 6 확장: 말하기 대회 — 자료관리(주제·참여자별 대본·인쇄) ──
import { API, $, api, esc, patch, post } from "./core.js";

export const CT_PARTS = [["dad", "👨 아빠"], ["mom", "👩 엄마"], ["siyeon", "🧒 시연"]];
let CT_TOPIC = null;      // 선택한 주제 id
let CT_EDIT = null;       // 수정 중인 대본 id

const _levels = () => ["초급 1", "초급 2", "초급 3", "중급 1", "중급 2", "중급 3", "고급 1", "고급 2", "고급 3"];

export async function enContestManage() {
  const body = $("#enBody");
  if (!body) return;
  const topics = (await api("/contest/topics")).topics || [];
  if (!CT_TOPIC || !topics.some((t) => t.id === CT_TOPIC)) CT_TOPIC = topics[0]?.id || null;
  const scripts = CT_TOPIC ? ((await api(`/contest/scripts?topic_id=${CT_TOPIC}`)).scripts || []) : [];

  body.innerHTML = `
    <div class="card"><h3>🏆 말하기 대회 · 주제</h3>
      <div class="row"><input class="grow" id="ctTopic" placeholder="주제 이름 (예: 자기소개, 내 가족, 꿈 이야기)"><button class="primary" id="ctTopicAdd">주제 추가</button></div>
      <div style="margin-top:8px;display:flex;flex-wrap:wrap;gap:6px">
        ${topics.map((t) => `<span class="tag" style="${t.id === CT_TOPIC ? "background:var(--accent-soft);outline:2px solid var(--accent)" : ""}">${esc(t.title)}${t.note ? ` <span class="muted">(${esc(t.note)})</span>` : ""}
          <button class="ghost" data-ctsel="${t.id}" style="padding:0 5px">보기</button>
          <button class="ghost" data-ctdel="${t.id}" style="padding:0 5px;color:var(--warn)">✕</button></span>`).join("") || '<span class="muted">주제가 없습니다 — 먼저 주제를 추가하세요.</span>'}
      </div></div>
    ${CT_TOPIC ? `<div class="card" style="margin-top:12px"><h3>대본 — ${esc(topics.find((t) => t.id === CT_TOPIC)?.title || "")}</h3>
      <div class="muted">참여자별로 대본을 여러 개 만들 수 있어요. <b>수준</b>은 제안 목록에서 고르거나 자유롭게 입력하세요(예: 초급 1, 중급 2, 3학년 수준). 인쇄하면 외우기용으로 그대로 쓸 수 있습니다.</div>
      <datalist id="ctLevels">${_levels().map((l) => `<option value="${l}">`).join("")}</datalist>
      ${CT_PARTS.map(([k, label]) => {
        const mine = scripts.filter((s) => s.participant === k);
        return `<div style="margin-top:14px">
          <h4 style="margin:0 0 6px">${label} <span class="muted">(${mine.length}개)</span></h4>
          ${mine.map((s) => `<div style="border:1px solid var(--line);border-radius:8px;padding:8px;margin-bottom:6px">
            <div class="row"><span class="tag">${esc(s.level || "수준 없음")}</span>
              <button class="ghost" data-cttr="${s.id}" style="padding:1px 6px" title="한국어 번역 생성">🌐 번역</button>
              <button class="ghost" data-ctprint="${s.id}" style="padding:1px 6px">🖨 인쇄</button>
              <button class="ghost" data-cted="${s.id}" style="padding:1px 6px">✏ 수정</button>
              <button class="ghost" data-ctdels="${s.id}" style="padding:1px 6px;color:var(--warn)">✕ 삭제</button></div>
            <div style="margin-top:6px;font-size:16px;line-height:1.6">${esc(s.script_en)}</div>
            ${s.script_ko ? `<div class="muted" style="margin-top:4px;line-height:1.6">${esc(s.script_ko)}</div>` : '<div class="muted" style="margin-top:4px">(한국어 번역 없음)</div>'}
          </div>`).join("") || '<div class="muted">대본이 없습니다.</div>'}
          <div style="border:1px dashed var(--line);border-radius:8px;padding:8px">
            <div class="row"><select id="ctLvl_${k}" style="width:130px">
                ${_levels().map((l) => `<option value="${l}">${l}</option>`).join("")}<option value="custom">✏ 직접 입력</option></select>
              <input id="ctLvlCustom_${k}" style="width:130px;display:none" placeholder="수준 입력 (예: 3학년 수준)">
              <button class="ghost" data-ctgen="${k}" style="padding:2px 8px">✨ 대본 제작</button>
              <span class="muted" id="ctMsg_${k}"></span></div>
            <div class="muted" style="font-size:12px;margin-top:4px">수준을 고르고 <b>✨ 대본 제작</b>을 누르면 LLM이 매번 새 대본을 만들어 영어 칸에 넣어 줍니다. 마음에 들면 <b>${CT_EDIT ? "저장" : "대본 추가"}</b>를 눌러 저장하세요.</div>
            <textarea id="ctEn_${k}" rows="3" style="width:100%;margin-top:6px" placeholder="영어 대본"></textarea>
            <textarea id="ctKo_${k}" rows="2" style="width:100%;margin-top:6px" placeholder="한국어 번역(선택 — 🌐 번역 버튼으로 만들 수 있습니다)"></textarea>
            <button class="primary" data-ctadd="${k}" style="margin-top:6px">${CT_EDIT ? "저장" : "➕ 대본 추가"}</button>
          </div>
        </div>`;
      }).join("")}
    </div>` : ""}`;

  $("#ctTopicAdd").onclick = async () => {
    const v = $("#ctTopic").value.trim();
    if (!v) return alert("주제 이름을 입력하세요");
    try { const r = await post("/contest/topics", { title: v }); CT_TOPIC = r.id; } catch (e) { return alert(e.message || "주제 추가 실패"); }
    enContestManage();
  };
  body.querySelectorAll("[data-ctsel]").forEach((x) => x.onclick = () => { CT_TOPIC = parseInt(x.dataset.ctsel, 10); CT_EDIT = null; enContestManage(); });
  body.querySelectorAll("[data-ctdel]").forEach((x) => x.onclick = async () => {
    if (!confirm("이 주제와 그 안의 대본·촬영 기록을 모두 삭제할까요?")) return;
    await api(`/contest/topics/${x.dataset.ctdel}`, { method: "DELETE" }).catch(() => {});
    CT_TOPIC = null; enContestManage();
  });
  const levelOf = (k) => {
    const sel = $("#ctLvl_" + k);
    return sel && sel.value === "custom" ? ($("#ctLvlCustom_" + k).value.trim() || "") : (sel?.value || "");
  };
  body.querySelectorAll("[data-ctadd]").forEach((x) => x.onclick = async () => {
    const k = x.dataset.ctadd;
    const payload = { participant: k, level: levelOf(k),
                      script_en: $("#ctEn_" + k).value.trim(), script_ko: $("#ctKo_" + k).value.trim() };
    if (!payload.script_en) return alert("영어 대본을 입력하세요");
    try {
      if (CT_EDIT) await patch(`/contest/scripts/${CT_EDIT}`, payload);
      else await post("/contest/scripts", { topic_id: CT_TOPIC, ...payload });
    } catch (e) { return alert(e.message || "대본 저장 실패"); }
    CT_EDIT = null; enContestManage();
  });
  // 수준 콤보: '직접 입력' 선택 시 텍스트 입력 표시
  CT_PARTS.forEach(([k]) => {
    const sel = $("#ctLvl_" + k); if (!sel) return;
    sel.onchange = () => { $("#ctLvlCustom_" + k).style.display = sel.value === "custom" ? "" : "none"; };
  });
  // 대본 제작: LLM이 매번 새로 만들어 영어 칸에 채운다(저장은 사용자가)
  body.querySelectorAll("[data-ctgen]").forEach((x) => x.onclick = async () => {
    const k = x.dataset.ctgen;
    const lvl = levelOf(k);
    if (!lvl) return alert("수준을 입력하세요");
    x.disabled = true; x.textContent = "제작 중…";
    try {
      const r = await post("/contest/scripts/generate", { topic_id: CT_TOPIC, participant: k, level: lvl });
      $("#ctEn_" + k).value = r.script_en || "";
      $("#ctMsg_" + k).textContent = "새 대본이 채워졌어요 — 마음에 안 들면 다시 제작하세요.";
    } catch (e) { $("#ctMsg_" + k).textContent = "제작 실패: " + (e.message || e); }
    x.disabled = false; x.textContent = "✨ 대본 제작";
  });
  body.querySelectorAll("[data-cttr]").forEach((x) => x.onclick = async () => {
    x.disabled = true; x.textContent = "번역 중…";
    try { await post(`/contest/scripts/${x.dataset.cttr}/translate`, {}); }
    catch (e) { alert("번역 실패: " + (e.message || e)); }
    enContestManage();
  });
  body.querySelectorAll("[data-cted]").forEach((x) => x.onclick = async () => {
    const s = scripts.find((s2) => s2.id === parseInt(x.dataset.cted, 10));
    if (!s) return;
    CT_EDIT = s.id;
    const lvl = $("#ctLvl_" + s.participant), en = $("#ctEn_" + s.participant), ko = $("#ctKo_" + s.participant);
    if (lvl) {
      if (_levels().includes(s.level)) { lvl.value = s.level; $("#ctLvlCustom_" + s.participant).style.display = "none"; }
      else { lvl.value = "custom"; $("#ctLvlCustom_" + s.participant).style.display = ""; $("#ctLvlCustom_" + s.participant).value = s.level || ""; }
      en.value = s.script_en || ""; ko.value = s.script_ko || ""; }
    window.scrollTo(0, document.body.scrollHeight);
  });
  body.querySelectorAll("[data-ctdels]").forEach((x) => x.onclick = async () => {
    if (!confirm("이 대본과 촬영 기록을 모두 삭제할까요?")) return;
    await api(`/contest/scripts/${x.dataset.ctdels}`, { method: "DELETE" }).catch(() => {});
    enContestManage();
  });
  body.querySelectorAll("[data-ctprint]").forEach((x) => x.onclick = () => {
    const s = scripts.find((s2) => s2.id === parseInt(x.dataset.ctprint, 10));
    if (!s) return;
    const topic = topics.find((t) => t.id === s.topic_id);
    const w = window.open("", "_blank");
    w.document.write(`<!doctype html><html><head><meta charset="utf-8"><title>말하기 대회 대본</title>
      <style>body{font-family:'Paperlogy',sans-serif;padding:36px;color:#333}
      h1{font-size:28px;margin:0 0 4px}h2{font-size:20px;color:#888;margin:0 0 20px}
      .en{font-size:24px;line-height:1.9;white-space:pre-wrap}.ko{margin-top:28px;font-size:18px;line-height:1.8;color:#666;white-space:pre-wrap}
      .badge{display:inline-block;border:1px solid #ccc;border-radius:8px;padding:2px 10px;margin-bottom:16px}</style></head>
      <body><div class="badge">${esc(s.level || "수준 없음")}</div><h1>${esc(topic?.title || "")}</h1>
      <h2>${esc((CT_PARTS.find((p) => p[0] === s.participant) || [])[1] || s.participant)}</h2>
      <div class="en">${esc(s.script_en)}</div>
      ${s.script_ko ? `<div class="ko">${esc(s.script_ko)}</div>` : ""}</body></html>`);
    w.document.close(); w.focus(); w.print();
  });
}
