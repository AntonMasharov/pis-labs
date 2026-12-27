import {
  root,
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
  checklistHtml,
} from "./ui.js";
import { showAuth } from "./auth.js";
import { applicationForm } from "./application-form.js";
import { assessmentForm, bindAssessment } from "./assessment-form.js";
import { decisionForm, bindDecision } from "./decision-form.js";

function authScreen() {
  showAuth(bootstrap);
}
window.addEventListener("session-expired", authScreen);
function shell(content, active = "all") {
  const specialist = state.user.role === "SPECIALIST";
  root.innerHTML = `<div class="layout"><aside class="sidebar">${brand}<div class="eyebrow">${specialist ? "Рабочий кабинет" : "Личный кабинет"}</div>
    <nav><a href="#" class="${active === "all" ? "active" : ""}">${specialist ? "Очередь заявок" : "Мои заявки"}</a>${!specialist ? `<a href="#new" class="${active === "new" ? "active" : ""}">Подать заявку</a>` : ""}<a href="#completed" class="${active === "completed" ? "active" : ""}">Оказанные услуги</a></nav>
    <div class="side-foot">УЧЕБНЫЙ ПРОЕКТ<strong>Подготовка документов<br>для патента · Раздел 5</strong><br>Команда «ААА» · ПИС</div></aside>
    <main class="main"><header class="topbar"><span>Подготовка документов для патента</span><div class="user"><span class="avatar">${specialist ? "С" : "З"}</span><span>${escapeHtml(state.user.phone)}<br><small>${specialist ? "Специалист по проверке комплекта" : "Заявитель"}</small></span><button id="logout" class="secondary">Выйти</button></div></header><div class="content">${content}</div></main></div>`;
  on("#logout", "click", async () => {
    await api("/sessions/current", undefined, "DELETE");
    state.user = null;
    state.mode = "login";
    state.challenge = null;
    state.phone = "";
    location.hash = "";
    authScreen();
  });
}

async function dashboard(completed = false) {
  const specialist = state.user.role === "SPECIALIST";
  const { applications: shown, stats } = await api(
    completed ? "/applications/completed" : "/applications",
  );
  shell(
    `<div class="page-head"><div><div class="eyebrow">${specialist ? "Проверка комплектов" : "Ваши документы"}</div><h1>${completed ? "Оказанные услуги" : specialist ? "Очередь заявок" : "Мои заявки"}</h1><p class="muted">${completed ? "Завершённые обращения и выданные заключения." : specialist ? "Проверьте документы и помогите заявителю собрать полный комплект." : "Все обращения, документы и результаты — в одном кабинете."}</p></div><button id="refresh" class="secondary">Обновить</button></div>
    ${!specialist && !completed ? `<section class="panel hero"><div class="eyebrow">Одна услуга · Три пункта</div><h2>Подготовьте комплект для патента</h2><p>Сертификат о знаниях, цветные фотографии и ИНН. Заполните анкету — мы подскажем, что нужно именно вам.</p><a class="button" href="#new">Начать подготовку <span>→</span></a><div class="steps"><div class="step"><b>01 / Заполните анкету</b>Определим перечень</div><div class="step"><b>02 / Приложите документы</b>Специалист проверит комплект</div><div class="step"><b>03 / Получите заключение</b>Результат сохранится в кабинете</div></div></section>` : ""}
    <div class="stats"><div class="stat"><b>${stats.active}</b><span>В работе</span></div><div class="stat"><b>${stats.corrections}</b><span>Требуют дополнения</span></div><div class="stat"><b>${stats.completed}</b><span>Завершены</span></div></div>
    <section class="panel"><h2>${completed ? "Архив результатов" : specialist ? "Ожидают действий" : "Обращения"}</h2>${shown.length ? shown.map((a) => `<article class="list-item"><div><h3><a href="#application/${a.id}">Подготовка комплекта · № ${shortId(a.id)}</a></h3><div class="meta">Подана ${formatDate(a.submittedAt)}<br>${deadlineHtml(a)}${specialist ? " · " + escapeHtml(a.applicantPhone) : ""}</div></div><div class="right">${badge(a.status)}<a href="#application/${a.id}">Открыть →</a></div></article>`).join("") : `<div class="empty"><b>${completed ? "Завершённых услуг пока нет" : "Заявок пока нет"}</b><span class="muted">${specialist ? "Новые обращения появятся здесь после подачи." : completed ? "Выданное заключение появится здесь после проверки." : "Начните с анкеты: это займёт несколько минут."}</span></div>`}</section>`,
    completed ? "completed" : "all",
  );
  on("#refresh", "click", () => dashboard(completed));
}

function versionHtml(v) {
  const q = v.questionnaire;
  return `<dl class="facts"><div><dt>Гражданство</dt><dd>${escapeHtml(q.citizenship)}</dd></div><div><dt>ИНН</dt><dd>${q.hasInn ? escapeHtml(q.inn) : "Отсутствует"}</dd></div><div><dt>Документ о знаниях</dt><dd>${q.hasLanguageDocument ? "Есть" : "Нужно получить сертификат"}</dd></div><div><dt>Особые статусы</dt><dd>ВКС: ${q.isHighlyQualified ? "да" : "нет"} · Переселение: ${q.isResettlementParticipant ? "да" : "нет"}</dd></div></dl>
    ${checklistHtml(v.checklist)}<h3 class="actions">Приложенные документы</h3>${v.documents.length ? v.documents.map((d) => `<div class="file"><span class="rule-code">${escapeHtml(d.code)}</span><div><a href="/api/documents/${d.id}">${escapeHtml(d.fileName)}</a><br><small>${escapeHtml(d.kind)} · ${Math.ceil(d.size / 1024)} КБ</small></div></div>`).join("") : '<p class="muted">Файлы пока не приложены.</p>'}`;
}

function reviewHtml(a) {
  const r = a.review;
  if (a.status !== "UNDER_REVIEW" || r.specialistId !== state.user.id)
    return "";
  return assessmentForm(r) + decisionForm();
}
function archivedReviewHtml(review) {
  const findings = review.findings
    .map(
      (finding) => `<p class="preserve">
      <strong>${escapeHtml(finding.code)} · ${assessmentLabel(finding.assessment)}</strong><br>${escapeHtml(finding.comment)}</p>`,
    )
    .join("");
  const request = review.request
    ? `<div class="callout"><strong>Запрос дополнения</strong><br>${escapeHtml(review.request.instructions)}</div>`
    : "";
  return `<h3 class="actions">Проверка · ${escapeHtml(review.specialistPhone)}</h3>${findings}${request}`;
}

function previousVersionsHtml(versions) {
  if (versions.length < 2) return "";
  const items = versions
    .slice(0, -1)
    .reverse()
    .map(
      (version) => `
    <details>
      <summary>Версия ${version.number} · ${formatDate(version.submittedAt)}</summary><br>
      ${versionHtml(version)}
      ${version.reviews.map(archivedReviewHtml).join("")}
    </details>`,
    )
    .join("");
  return `<section class="panel"><h2>Предыдущие версии</h2>${items}</section>`;
}

function assessmentLabel(assessment) {
  return assessment === "CONFORMS" ? "Соответствует" : "Требует исправления";
}

async function applicationDetail(id) {
  renderApplication(await api("/applications/" + id));
}

function renderApplication(a) {
  const id = a.id;
  const specialist = state.user.role === "SPECIALIST";
  const assessments = a.latest.reviews.flatMap((r) => r.findings);
  shell(`<div class="page-head"><div><div class="eyebrow">Заявка № ${shortId(a.id)}</div><h1>Подготовка комплекта</h1><p class="muted">Подана ${formatDate(a.submittedAt)}<br>${deadlineHtml(a)}${specialist ? " · " + escapeHtml(a.applicantPhone) : ""}</p></div>${badge(a.status)}</div>
    ${a.status === "NEEDS_SUPPLEMENT" ? `<div class="callout"><strong>Требуется дополнение</strong><p>${escapeHtml(a.request.instructions)}</p>${!specialist ? `<a class="button" href="#supplement/${a.id}">Дополнить заявку →</a>` : ""}</div>` : ""}
    ${a.conclusion ? `<div class="callout success"><div class="eyebrow">Услуга завершена</div><h2>Заключение о комплектности</h2><p>${escapeHtml(a.conclusion.conclusionText)}</p><small>Выдано ${formatDate(a.conclusion.issuedAt)} · № ${shortId(a.conclusion.id)} · Версия ${a.latest.number}</small></div>` : ""}
    <p class="muted">Учебный срок в календарных днях с подачи заявки — ${state.processingDays}, включая время дополнения. Дополнение не переносит срок. Время — Екатеринбург (UTC+5).</p>
    <div class="grid"><div><section class="panel"><div class="version-head"><h2>Анкета и документы</h2><span class="badge">Версия ${a.latest.number}</span></div>${versionHtml(a.latest)}</section>
    ${specialist && a.status === "SUBMITTED" ? '<section class="panel"><h2>Начните проверку</h2><p class="muted">Заявка будет закреплена за вами до решения по этой версии.</p><button id="start-review">Начать проверку</button></section>' : ""}
    ${specialist ? reviewHtml(a) : ""}
    ${assessments.length ? `<section class="panel"><h2>Сохранённые оценки</h2>${assessments.map((f) => `<div class="finding"><strong>${escapeHtml(f.code)} · ${assessmentLabel(f.assessment)}</strong><p class="preserve muted">${escapeHtml(f.comment || "Без комментария")}</p></div>`).join("")}</section>` : ""}
    ${previousVersionsHtml(a.versions)}</div>
    <aside><section class="panel"><h2>История статусов</h2><ol class="timeline">${a.history.map((e) => `<li><b>${escapeHtml(state.statuses[e.newStatus])}</b><small>${formatDate(e.occurredAt)}<br>${e.actorRole === "SPECIALIST" ? "Специалист" : "Заявитель"} · ${escapeHtml(e.actorPhone)}</small><p>${escapeHtml(e.comment)}</p></li>`).join("")}</ol></section><button id="refresh-detail" class="secondary">Обновить заявку</button></aside></div>`);
  const command = () => ({
    sourceVersionId: a.latest.id,
    revision: a.review?.revision,
  });
  on("#refresh-detail", "click", () => applicationDetail(id));
  on("#start-review", "click", async () => {
    await api("/applications/" + id + "/reviews", command());
    await applicationDetail(id);
    notify("Проверка начата.", true);
  });
  bindAssessment(id, command, applicationDetail);
  bindDecision(id, command, applicationDetail);
}

async function route() {
  if (!state.user) return authScreen();
  const [page, id] = location.hash.slice(1).split("/");
  try {
    if (page === "application" && id) return await applicationDetail(id);
    if (page === "supplement" && id && state.user.role === "APPLICANT") {
      const a = await api("/applications/" + id + "/supplement-form");
      return applicationForm(shell, renderApplication, a);
    }
    if (page === "new" && state.user.role === "APPLICANT")
      return applicationForm(shell, renderApplication);
    await dashboard(page === "completed");
  } catch (error) {
    if (state.user)
      shell(
        '<section class="panel"><h1>Не удалось открыть страницу</h1><p>' +
          escapeHtml(error.message) +
          '</p><a href="#">К списку заявок →</a></section>',
      );
    notify(error.message);
  }
}

async function bootstrap() {
  try {
    const data = await api("/me");
    state.user = data.user;
    state.csrf = data.csrf;
    state.countries = data.countries;
    state.processingDays = data.processingDays;
    state.statuses = data.statuses;
    await route();
  } catch {
    state.user = null;
    authScreen();
  }
}
window.addEventListener("hashchange", route);
bootstrap();
