import { state, escapeHtml, api, on } from "./ui.js";
export function phoneForm(register) {
  return `<div class="tabs"><button id="login-tab" class="${!register ? "active" : ""}" type="button">Вход</button><button id="register-tab" class="${register ? "active" : ""}" type="button">Регистрация</button></div>
    <form id="phone-form"><label>Номер телефона<input id="phone" type="tel" placeholder="+7 999 123-45-67" autocomplete="tel" required value="${escapeHtml(state.phone || "")}"></label><button class="submit">Получить SMS-код</button></form>`;
}
export function bindPhone(refresh) {
  on("#login-tab", "click", () => {
    state.mode = "login";
    refresh();
  });
  on("#register-tab", "click", () => {
    state.mode = "register";
    refresh();
  });
  on("#phone-form", "submit", async () => {
    state.phone = document.querySelector("#phone").value;
    const result = await api("/sms-challenges", {
      phone: state.phone,
      mode: state.mode,
    });
    state.challenge = result.challengeId;
    refresh();
    document.querySelector("#code").focus();
  });
}
