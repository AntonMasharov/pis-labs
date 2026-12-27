import { state, root, brand, escapeHtml } from "./ui.js";
import { phoneForm, bindPhone } from "./phone-form.js";
import { codeForm, bindCode } from "./code-form.js";
export function showAuth(bootstrap) {
  const refresh = () => showAuth(bootstrap);
  const register = state.mode === "register";
  root.innerHTML = `<div class="auth-layout"><section class="auth-story">${brand}<div>
    <div class="eyebrow">Подготовка документов для патента</div>
    <h1>Каждый документ.<br>На своём месте.</h1>
    <p>Подготовьте комплект, отправьте его специалисту и получите заключение о комплектности.</p>
    <div class="steps"><div class="step"><b>01 / Анкета</b>Индивидуальный перечень</div><div class="step"><b>02 / Проверка</b>Помощь специалиста</div><div class="step"><b>03 / Результат</b>Заключение и история</div></div>
    </div><footer>Учебный сервис · ПИС · Раздел 5<br>Экзамен, получение ИНН и выдача патента выполняются вне сервиса.</footer></section>
    <section class="auth-card"><div><div class="eyebrow">Личный кабинет</div><h2>${state.challenge ? "Подтвердите телефон" : "Добро пожаловать"}</h2>
    <p class="muted">${state.challenge ? `Код для ${escapeHtml(state.phone)}` : "Войдите, чтобы продолжить подготовку комплекта."}</p>
    ${state.challenge ? codeForm(register) : phoneForm(register)}
    <div class="help">${register ? "Регистрация создаёт кабинет заявителя." : "Специалист входит по заранее созданному номеру."}<br>Условия сервиса соответствуют учебному заданию.</div></div></section></div>`;
  if (state.challenge) bindCode(refresh, bootstrap);
  else bindPhone(refresh);
}
