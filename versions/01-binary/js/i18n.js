/** Тексты интерфейса: лежат в i18n/ru.json и kz.json, здесь только подстановка. */
import { number } from "./format.js";

let texts = {};
export let lang = "ru";

export const useTexts = (loaded) => { texts = loaded; };

/** Язык с прошлого раза. Хранилище бывает закрыто настройками браузера, тогда просто русский. */
export function savedLang() {
  try { return localStorage.getItem("lang") === "kz" ? "kz" : "ru"; } catch { return "ru"; }
}

export async function setLang(next) {
  const response = await fetch(`static/i18n/${next}.json`);
  if (!response.ok) throw new Error(`i18n ${response.status}`);
  useTexts(await response.json());
  lang = next;
  document.documentElement.lang = next === "kz" ? "kk" : "ru";
  try { localStorage.setItem("lang", next); } catch { /* выбор не запомнится, но язык сменится */ }
  for (const node of document.querySelectorAll("[data-i18n]")) node.textContent = t(node.dataset.i18n);
  for (const node of document.querySelectorAll("[data-i18n-label]")) {
    node.setAttribute("aria-label", t(node.dataset.i18nLabel));
    if (node.matches("button")) node.title = t(node.dataset.i18nLabel);
  }
  for (const node of document.querySelectorAll("[data-i18n-placeholder]")) node.placeholder = t(node.dataset.i18nPlaceholder);
}

/** Части ключа разделяет «/», потому что в самих ключах есть точки: «rule.ring.reason». */
const find = (key) => key.split("/").reduce((node, part) => node?.[part], texts);

export function t(key, values = {}) {
  const text = find(key);
  if (typeof text !== "string") return key;
  return text.replace(/\{(\w+)\}/g, (_, name) => {
    const value = values[name];
    return typeof value === "number" ? number(value) : Array.isArray(value) ? value.join(", ") : value ?? "?";
  });
}

/** «счёт|счета|счетов»: форма зависит от числа. В казахском форма одна. */
export function plural(key, count) {
  const forms = t(key).split("|"), rule = new Intl.PluralRules("ru").select(count);
  return `${number(count)} ${forms[{ one: 0, few: 1 }[rule] ?? 2] ?? forms[0]}`;
}
