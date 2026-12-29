/** Как показывать числа, даты, уровни и причины. */
import { plural, t } from "./i18n.js";

const SPACE = "\u00a0"; // неразрывный: сумма не переносится посередине

export function number(value) {
  const [whole, part] = String(Math.round(value * 100) / 100).split(".");
  return whole.replace(/\B(?=(\d{3})+$)/g, SPACE) + (part ? `,${part}` : "");
}

export const money = (value, currency = "₸") => number(value) + SPACE + currency;

/** «2026-11-01 08:04:07» → «01.11.2026 08:04». Ровно полночь значит, что времени в файле нет. */
export function dateText(value) {
  const [day, time] = value.split(" ");
  return day.split("-").reverse().join(".") + (time && time !== "00:00:00" ? ` ${time.slice(0, 5)}` : "");
}

export const shortName = (account) => account.length > 14 ? `${account.slice(0, 8)}…${account.slice(-4)}` : account;

/** Порог двигает только границу красного, граница жёлтого приходит с сервера в level. */
export function levelAt({ score, level }, threshold) {
  if (score >= threshold) return "red";
  return level === "green" ? "green" : "yellow";
}

export function tileCounts({ green, yellow, red, above }) {
  return { all: green + yellow + red, red: above, yellow: Math.max(0, yellow + red - above) };
}

/** Правила, которые добавляют баллы к найденным признакам, а сами признаком не являются. */
export const isExtra = ({ rule }) => ["bonus", "floor", "propagation"].includes(rule);

/** Причина словами. У признаков название стоит в самом тексте до двоеточия: «Кольцо: деньги прошли…». */
export function reasonParts(reason) {
  if (!reason) return null;
  const { rule, reason_key, facts } = reason;
  const text = t(reason_key, { ...facts, groups: facts.groups?.map((group) => t(`rule_groups/${group}`)) });
  if (isExtra(reason)) return { name: t(`rule_names/${rule}`), fact: text, text };
  const colon = text.indexOf(": "), fact = text.slice(colon + 2);
  return { name: text.slice(0, colon), fact: fact[0].toUpperCase() + fact.slice(1), text };
}

/**
 * Целые баллы, которые в сумме дают оценку. Каждую строку округляем вниз, а недостающие единицы
 * отдаём строкам с самой большой дробной частью: 25,5 станет 26, а 13,3 останется 13.
 */
export function wholePoints({ score, reasons }) {
  const total = Math.round(reasons.reduce((sum, { points }) => sum + points, 0) * 10) / 10;
  const target = Math.abs(total - score) < 1 ? score : Math.round(total); // оценку ограничил предел: не подгоняем
  const whole = reasons.map(({ points }) => Math.floor(points));
  const missing = target - whole.reduce((sum, value) => sum + value, 0);
  reasons.map(({ points }, n) => [points % 1, n]).sort((a, b) => b[0] - a[0]).slice(0, missing).forEach(([, n]) => { whole[n] += 1; });
  return whole;
}

/** Метка для узкой строки списка. Дробную часть отбрасываем: «29 ч», а меньше единицы пишем «<1». */
export function shortReason(reason) {
  if (!reason) return t("short/none");
  const facts = Object.entries(reason.facts).map(([name, value]) =>
    [name, typeof value !== "number" ? value : value > 0 && value < 1 ? "<1" : Math.trunc(value)]);
  return t(`short/${reason.reason_key}`, Object.fromEntries(facts));
}

/** Объяснение по кусочкам: обычный текст и номера шагов. Номер, которого нет в steps, остаётся текстом. */
export function splitSteps(text, steps) {
  const parts = [];
  for (const piece of text.replace(/(?<=\d) (?=\d{3}(?!\d)|₸)/g, SPACE).split(/([①-⑳])/)) {
    const step = /^[①-⑳]$/.test(piece) ? piece.charCodeAt(0) - 0x245f : 0;
    if (steps.includes(step)) parts.push({ step });
    else if (parts.at(-1)?.text) parts.at(-1).text += piece;
    else if (piece) parts.push({ text: piece });
  }
  return parts;
}

/** Меньше часа пишем в минутах, а меньше полминуты не пишем числом: «через 0 мин» ничего не говорит. */
function lasting(key, hours, values = {}) {
  if (hours >= 1) return t(key, { ...values, hours });
  const minutes = Math.round(hours * 60);
  return minutes ? t(`${key}_minutes`, { ...values, minutes }) : null;
}

/** Подпись шага под графом. Сторона, где счетов много, приходит числом: «25 отправителей». Часов нет, если в файле только даты. */
export function stepCaption({ step, from, to, senders, receivers, amount_kzt, hours }) {
  const side = (account, many, key) => (account ? shortName(account) : plural(key, many));
  const when = hours === undefined ? "" : lasting(receivers ? "path/usually_after" : "path/after", hours) ?? t("path/at_once");
  return [`${String.fromCharCode(0x245f + step)} ${side(from, senders, "path/senders")} → ${side(to, receivers, "path/receivers")}`, money(amount_kzt), when]
    .filter(Boolean).join(" · ");
}

export const loopCaption = ({ to, loop_hours: hours = 0 }) =>
  lasting("path/returned", hours, { account: shortName(to) }) ?? t("path/returned_no_time", { account: shortName(to) });
