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
  for (const node of document.querySelectorAll("[data-i18n-label]")) node.setAttribute("aria-label", t(node.dataset.i18nLabel));
  for (const node of document.querySelectorAll("[data-i18n-placeholder]")) node.placeholder = t(node.dataset.i18nPlaceholder);
}

/** Части ключа разделяет «/», потому что в самих ключах есть точки: «rule.ring.reason». */
const find = (key) => key.split("/").reduce((node, part) => node?.[part], texts);

/** Время без дробей: 29.533 → «29 ч 32 мин», 6 → «6 ч». Меньше минуты пишем как минуту. То же делает duration в backend/explain.py. */
function duration(hours) {
  const all = Math.max(1, Math.round(hours * 60)), parts = [[Math.floor(all / 60), "units/hour"], [all % 60, "units/minute"]];
  return parts.filter(([count]) => count).map(([count, unit]) => `${count}\u00a0${t(unit)}`).join("\u00a0");
}

export function t(key, values = {}) {
  const text = find(key);
  if (typeof text !== "string") return key;
  return text.replace(/\{(\w+)\}/g, (_, name) => {
    const value = values[name];
    if (typeof value === "number") return name.endsWith("hours") ? duration(value) : number(value);
    return Array.isArray(value) ? value.join(", ") : value ?? "?";
  });
}

/** «счёт|счета|счетов»: форма зависит от числа. В казахском форма одна. */
export function plural(key, count) {
  const forms = t(key).split("|"), rule = new Intl.PluralRules("ru").select(count);
  return `${number(count)} ${forms[{ one: 0, few: 1 }[rule] ?? 2] ?? forms[0]}`;
}
