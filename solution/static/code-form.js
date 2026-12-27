import { state, api, on } from "./ui.js";
export function codeForm(register) {
  return `<div class="callout success">Учебный код: <strong>123456</strong><br><small>Действует 5 минут. SMS не отправляется.</small></div><form id="code-form"><label>Код из SMS<input id="code" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code" placeholder="6 цифр" required></label><button class="submit">${register ? "Зарегистрироваться" : "Войти"}</button></form><div class="actions"><button id="change-phone" class="link-button">Изменить телефон / запросить код заново</button></div>`;
}
export function bindCode(refresh, bootstrap) {
  on("#change-phone", "click", () => {
    state.challenge = null;
    refresh();
  });
  on("#code-form", "submit", async () => {
    await api("/sessions", {
      challengeId: state.challenge,
      code: document.querySelector("#code").value,
    });
    state.challenge = null;
    await bootstrap();
  });
}
