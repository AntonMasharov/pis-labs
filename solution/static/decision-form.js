import { api, on, notify } from "./ui.js";
export function decisionForm() {
  return `<section class="panel"><h2>Решение специалиста</h2><p class="muted">Решение использует последние сохранённые оценки. Сначала сохраните изменения выше.</p><form id="decision-form"><label>Инструкции или текст заключения<textarea id="decision-text" required maxlength="4000" placeholder="Укажите, что исправить, или сформулируйте заключение о комплектности"></textarea></label><div class="actions"><button name="decision" value="supplement-requests" class="danger">Запросить дополнение</button><button name="decision" value="conclusions">Выдать заключение</button></div></form></section>`;
}
export function bindDecision(id, command, applicationDetail) {
  on("#decision-form", "submit", async (e) => {
    const action = e.submitter.value;
    await api("/applications/" + id + "/" + action, {
      ...command(),
      text: document.querySelector("#decision-text").value,
    });
    await applicationDetail(id);
    notify(
      action === "supplement-requests"
        ? "Запрос направлен заявителю."
        : "Заключение выдано.",
      true,
    );
  });
}
