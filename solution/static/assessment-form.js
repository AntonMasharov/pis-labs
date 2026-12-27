import { titles, escapeHtml, api, on, notify } from "./ui.js";
export function assessmentForm(r) {
  return `<section class="panel"><h2>Оценка комплектности</h2><p class="muted">Можно сохранить частичную оценку. Перед решением оцените все три пункта.</p><form id="assessment-form">
    ${Object.keys(titles)
      .map((code) => {
        const f = r.findings.find((f) => f.code === code) || {};
        return `<div class="finding"><h3>${code} · ${titles[code]}</h3><div class="columns"><label>Оценка<select name="assessment-${code}"><option value="">Не оценено</option><option value="CONFORMS" ${f.assessment === "CONFORMS" ? "selected" : ""}>Соответствует</option><option value="NEEDS_CORRECTION" ${f.assessment === "NEEDS_CORRECTION" ? "selected" : ""}>Требует исправления</option></select></label><label>Комментарий<textarea name="comment-${code}" maxlength="2000" placeholder="Опишите недостаток или подтвердите соответствие">${escapeHtml(f.comment || "")}</textarea></label></div></div>`;
      })
      .join("")}
    <div class="actions"><button>Сохранить оценки</button><small>Статус останется «На проверке»</small></div></form></section>`;
}
export function bindAssessment(id, command, applicationDetail) {
  on("#assessment-form", "submit", async () => {
    const form = document.querySelector("#assessment-form");
    const findings = Object.keys(titles)
      .filter((c) => form.elements["assessment-" + c].value)
      .map((code) => ({
        code,
        assessment: form.elements["assessment-" + code].value,
        comment: form.elements["comment-" + code].value,
      }));
    await api(
      "/applications/" + id + "/reviews/current",
      { ...command(), findings },
      "PATCH",
    );
    await applicationDetail(id);
    notify("Оценки сохранены. Решение ещё не принято.", true);
  });
}
