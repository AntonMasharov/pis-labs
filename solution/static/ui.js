const root = document.querySelector("#root");
const notice = document.querySelector("#notice");
const titles = {
  5.1: "Подтверждение знаний",
  5.2: "Цветные фотографии",
  5.3: "ИНН",
};
const state = {
  user: null,
  csrf: "",
  mode: "login",
  challenge: null,
  phone: "",
};
let noticeTimer;
const escapeHtml = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const formatDate = (value) =>
  new Date(value).toLocaleString("ru-RU", {
    dateStyle: "short",
    timeStyle: "short",
    timeZone: "Asia/Yekaterinburg",
  });
const shortId = (value) => value.slice(0, 8).toUpperCase();
const badge = (status) =>
  `<span class="badge ${escapeHtml(status)}">${escapeHtml(state.statuses[status])}</span>`;
const brand =
  '<div class="brand"><span class="brand-icon">✓</span>Комплект</div>';

function deadlineHtml(application) {
  const { overdue } = application;
  const label = overdue ? "Срок истёк" : "Срок исполнения";
  return `<span class="${overdue ? "deadline-overdue" : ""}">${label}: до ${formatDate(application.dueAt)}</span>`;
}

function notify(message, success = false) {
  clearTimeout(noticeTimer);
  notice.textContent = message;
  notice.className = success ? "success" : "";
  notice.hidden = false;
  noticeTimer = setTimeout(
    () => {
      notice.hidden = true;
    },
    success ? 4500 : 10000,
  );
}

async function api(path, body, method = body === undefined ? "GET" : "POST") {
  const response = await fetch("/api" + path, {
    method,
    headers:
      method === "GET"
        ? {}
        : { "Content-Type": "application/json", "X-CSRF-Token": state.csrf },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401 && state.user) {
      state.user = null;
      window.dispatchEvent(new Event("session-expired"));
    }
    throw new Error(result.error || "Не удалось выполнить запрос.");
  }
  return result;
}

function on(selector, event, handler) {
  const element = document.querySelector(selector);
  if (element)
    element.addEventListener(event, async (e) => {
      if (event === "submit") e.preventDefault();
      const buttons = [...element.querySelectorAll("button")];
      if (element.matches("button")) buttons.push(element);
      const disabledStates = buttons.map((button) => button.disabled);
      buttons.forEach((button) => {
        button.disabled = true;
      });
      try {
        await handler(e);
      } catch (error) {
        notify(error.message);
      } finally {
        buttons.forEach((button, index) => {
          button.disabled = disabledStates[index];
        });
      }
    });
}

function assessmentLabel(assessment) {
  return assessment === "CONFORMS" ? "Соответствует" : "Требует исправления";
}

function checklistHtml(items) {
  return items
    .map(
      (i) =>
        `<div class="rule"><div class="rule-code">${escapeHtml(i.code)}</div><div><h3>${escapeHtml(i.requiredAction)}</h3><p>${escapeHtml(i.basis)}</p></div></div>`,
    )
    .join("");
}

export {
  root,
  titles,
  state,
  escapeHtml,
  formatDate,
  shortId,
  badge,
  brand,
  deadlineHtml,
  notify,
  api,
  on,
  assessmentLabel,
  checklistHtml,
};
