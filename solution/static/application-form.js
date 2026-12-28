import {
  state,
  titles,
  api,
  on,
  escapeHtml,
  notify,
  assessmentLabel,
  checklistHtml,
} from "./ui.js";

function feedback(application, code) {
  if (!application) return "";
  const finding = application.review.findings.find((f) => f.code === code);
  if (!finding) return "";
  return `<p class="preserve"><strong>Специалист · ${assessmentLabel(finding.assessment)}</strong><br>${escapeHtml(finding.comment || "Без комментария")}</p>`;
}

function questionnaire(q, application) {
  return `<fieldset><legend>Анкета заявителя</legend><label>Гражданство<select id="citizenship" required><option value="">Выберите гражданство</option>${[...state.countries, "Другое"].map((c) => `<option ${q.citizenship === c ? "selected" : ""}>${escapeHtml(c)}</option>`).join("")}</select></label>
    <label class="check"><input id="isHighlyQualified" type="checkbox" ${q.isHighlyQualified ? "checked" : ""}>Я высококвалифицированный специалист</label>
    <label class="check"><input id="isResettlementParticipant" type="checkbox" ${q.isResettlementParticipant ? "checked" : ""}>Я участник программы переселения</label>
    ${feedback(application, "5.1")}
    <label class="check"><input id="hasLanguageDocument" type="checkbox" ${q.hasLanguageDocument ? "checked" : ""}>Есть документ, подтверждающий знание языка, истории и законодательства</label>
    ${feedback(application, "5.3")}
    <label class="check"><input id="hasInn" type="checkbox" ${q.hasInn ? "checked" : ""}>У меня уже есть ИНН</label>
    <label id="inn-label" ${q.hasInn ? "" : "hidden"}>Номер ИНН<input id="inn" inputmode="numeric" maxlength="12" pattern="[0-9]{12}" value="${escapeHtml(q.inn || "")}" ${q.hasInn ? "required" : ""}><small>12 цифр. Отдельный файл ИНН не обязателен.</small></label></fieldset>`;
}

function readQuestionnaire() {
  const q = {
    citizenship: document.querySelector("#citizenship").value,
    inn: "",
  };
  for (const key of [
    "isHighlyQualified",
    "isResettlementParticipant",
    "hasLanguageDocument",
    "hasInn",
  ])
    q[key] = document.querySelector("#" + key).checked;
  if (q.hasInn) q.inn = document.querySelector("#inn").value.trim();
  return q;
}

function uploads(application) {
  const version = application?.latest;
  return `<fieldset><legend>Документы</legend><p class="muted">PDF, PNG или JPEG. До 5 МБ на файл, до 12 файлов и 15 МБ на версию. Недостающие документы можно предоставить после запроса специалиста.</p>
  ${version && version.documents.length ? `<h3>Сохранить файлы предыдущей версии</h3>${version.documents.map((d) => `<label class="check"><input type="checkbox" name="keep" value="${d.id}" checked>${escapeHtml(d.code)} · ${escapeHtml(d.fileName)}</label>`).join("")}<hr>` : ""}
  ${version ? `<h2>Перечень версии ${version.number} и замечания специалиста</h2>` : ""}
  ${Object.keys(titles)
    .map(
      (c) =>
        `<div class="finding">
        ${version ? checklistHtml(version.checklist.filter((item) => item.code === c)) : ""}
        ${feedback(application, c)}
        <label>${c} · ${titles[c]}<input id="file-${c.replace(".", "")}" type="file" multiple accept=".pdf,.png,.jpg,.jpeg"><small>${c === "5.1" ? "Сертификат или имеющийся документ о знаниях." : c === "5.2" ? "Цветные фотографии формата 3 × 4 см." : "Необязательное вложение."}</small></label></div>`,
    )
    .join("")}</fieldset>`;
}

function readFileContent(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",")[1]);
    reader.onerror = () => reject(new Error("Не удалось прочитать файл."));
    reader.readAsDataURL(file);
  });
}

class SupplementForm {
  constructor(application, renderApplication) {
    this.renderApplication = renderApplication;
    this.application = application;
  }

  async submit() {
    const questionnaire = readQuestionnaire();
    const newDocuments = [];
    for (const code of Object.keys(titles)) {
      const files = [
        ...document.querySelector("#file-" + code.replace(".", "")).files,
      ];
      for (const file of files) {
        if (!file.size || file.size > 5 * 1024 * 1024)
          throw new Error("Файл пуст или больше 5 МБ: " + file.name);
        const content = await readFileContent(file);
        newDocuments.push({
          code,
          fileName: file.name,
          mediaType: file.type,
          content,
        });
      }
    }
    this.command = {
      questionnaire,
      newDocuments,
      selectedDocumentIds: [
        ...document.querySelectorAll("[name=keep]:checked"),
      ].map((e) => e.value),
    };
    let path = "/applications";
    if (this.application) {
      this.command.sourceVersionId = this.application.latest.id;
      this.command.requestId = this.application.request.id;
      path += `/${this.application.id}/versions`;
    }
    try {
      const result = await api(path, this.command);
      this.showResult(result);
    } catch (error) {
      if (error instanceof TypeError || error instanceof SyntaxError)
        throw new Error(
          "Нет подтверждения приёма. Перед повторной отправкой откройте список заявок и проверьте версию и историю.",
        );
      throw error;
    } finally {
      this.command = null;
    }
  }

  showResult(result) {
    if (this.application) {
      history.pushState(null, "", "#application/" + result.id);
      this.renderApplication(result);
      notify("Дополнение принято. Версия " + result.latest.number + ".", true);
    } else {
      notify("Заявка принята и доступна специалисту.", true);
      location.hash = "application/" + result.id;
    }
  }
}

export function applicationForm(shell, renderApplication, a = null) {
  const form = new SupplementForm(a, renderApplication);
  const q = a ? a.latest.questionnaire : {};
  shell(
    `<div class="page-head"><div><div class="eyebrow">${a ? "Ответ специалисту" : "Новая услуга"}</div><h1>${a ? "Дополнить заявку" : "Подготовка комплекта"}</h1><p class="muted">${a ? "Новая версия сохранится вместе с предыдущими." : "Заполните анкету и приложите доступные документы."}</p></div><a href="${a ? "#application/" + a.id : "#"}">← Назад</a></div>
    ${a ? `<div class="callout"><strong>Запрос специалиста</strong><br>${escapeHtml(a.request.instructions)}</div>` : ""}
    <div class="grid"><form id="application-form"><section class="panel">${questionnaire(q, a)}<div class="actions"><button id="calculate" class="secondary" type="button">Показать индивидуальный перечень</button></div><div id="calculated" aria-live="polite"></div></section><section class="panel">${uploads(a)}<div class="actions"><button id="submit-application">${a ? "Отправить дополнение" : "Подать заявку"}</button><a href="${a ? "#application/" + a.id : "#"}">Отмена</a></div></section></form>
    <aside><section class="panel aside-note"><div class="eyebrow">Как это работает</div><h3>Срок исполнения</h3><p>Учебный срок в календарных днях с подачи — ${state.processingDays}, включая время дополнения. Дополнение не переносит срок. Конкретная дата появится после подачи.</p><h3>Проверяем комплектность</h3><p>Специалист сопоставит сведения и файлы с вашим перечнем. При недостатках вы получите запрос дополнения.</p><h3>Результат услуги</h3><p>Заключение о комплектности документов. Выдача патента в услугу не входит.</p><h3>Учебные условия</h3><p>Раздел 5 для граждан стран из перечня без статуса ВКС и участника программы переселения.</p></section></aside></div>`,
    "new",
  );
  on("#hasInn", "change", () => {
    const enabled = document.querySelector("#hasInn").checked;
    document.querySelector("#inn-label").hidden = !enabled;
    document.querySelector("#inn").required = enabled;
    if (!enabled) document.querySelector("#inn").value = "";
  });
  document.querySelector("#application-form").addEventListener("change", () => {
    document.querySelector("#calculated").innerHTML = "";
  });
  on("#calculate", "click", async () => {
    const result = await api("/checklist", {
      questionnaire: readQuestionnaire(),
    });
    document.querySelector("#calculated").innerHTML =
      (a ? "<hr><h2>Перечень по изменённой анкете</h2>" : "<hr>") +
      checklistHtml(result.checklist);
  });
  on("#application-form", "submit", () => form.submit());
}
