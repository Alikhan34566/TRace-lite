/** Панель 1: плитки, порог, список счетов. */
import { $, el } from "./dom.js";
import { levelAt, number, reasonParts, shortReason, tileCounts } from "./format.js";
import { t } from "./i18n.js";

let rows = [], cursor = -1;

export function drawList({ accounts, summary, filter, opened }) {
  const { threshold } = summary, counts = tileCounts(summary), list = $("list");
  for (const tile of $("tiles").children) {
    tile.setAttribute("aria-pressed", tile.dataset.filter === filter);
    tile.querySelector("b").textContent = number(counts[tile.dataset.filter]);
  }
  const was = rows[cursor]?.dataset.account ?? opened, scroll = list.scrollTop;
  rows = accounts.filter((card) => filter === "all" || levelAt(card, threshold) === filter).map((card, n) => {
    const row = el("li", levelAt(card, threshold));
    row.id = `row-${n}`;
    row.role = "option";
    row.dataset.account = card.account;
    row.setAttribute("aria-selected", card.account === opened);
    // Уровень передан цветом, поэтому словами и целиком он есть в подсказке и для программ чтения с экрана
    row.title = `${card.account}, ${card.score}, ${t(`levels/${row.className}`)}. ${reasonParts(card.main_reason)?.text ?? t("ui/no_reason")}`;
    row.setAttribute("aria-label", row.title);
    row.append(el("span", "name", card.account), el("span", "why", shortReason(card.main_reason)), el("span", "score", card.score));
    return row;
  });
  list.replaceChildren(...rows);
  list.scrollTop = scroll;
  cursor = -1;
  moveCursor(rows.findIndex((row) => row.dataset.account === was), false);

  const notes = [];
  if (!counts.red && filter !== "yellow") notes.push(t("ui/no_reds", { threshold, best: accounts[0]?.score ?? 0 }));
  if (filter === "yellow" && !counts.yellow) notes.push(t("ui/no_yellows", { threshold }));
  if (summary.unchecked) notes.push(t("rule_warnings/unchecked", summary));
  $("list-note").textContent = notes.join(" ");
  $("list-more").textContent = rows.length < counts[filter] ? t("ui/shown_part", { shown: rows.length, total: counts[filter] }) : "";
}

export function moveCursor(to, scroll = true) {
  rows[cursor]?.classList.remove("cursor");
  cursor = Math.min(Math.max(to, -1), rows.length - 1);
  rows[cursor]?.classList.add("cursor");
  if (cursor < 0) $("list").removeAttribute("aria-activedescendant");
  else $("list").setAttribute("aria-activedescendant", rows[cursor].id);
  if (scroll) rows[cursor]?.scrollIntoView({ block: "nearest" });
}
export const stepCursor = (by) => moveCursor(cursor < 0 ? 0 : Math.max(0, cursor + by));
export const cursorAccount = () => rows[cursor]?.dataset.account;

/** Отмечает открытый счёт, список не перестраивает. */
export function markOpened(account) {
  for (const row of rows) row.setAttribute("aria-selected", row.dataset.account === account);
  const at = rows.findIndex((row) => row.dataset.account === account);
  if (at >= 0) moveCursor(at);
}
