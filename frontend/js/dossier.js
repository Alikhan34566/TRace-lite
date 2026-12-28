/** Панель 3: оценка, причины, сводка. */
import { $, el, pair } from "./dom.js";
import { dateText, isExtra, levelAt, money, number, reasonParts, wholePoints } from "./format.js";
import { t } from "./i18n.js";

function reasonRow([reason, points]) {
  const row = el("li"), { name, fact } = reasonParts(reason);
  row.append(el("b", "", name), el("span", "points", `+${points}`), el("p", "", fact));
  return row;
}

export function drawDossier(card, threshold) {
  $("dossier-empty").hidden = Boolean(card);
  $("dossier").hidden = !card;
  if (!card) return;
  if ($("card-account").textContent !== card.account) $("dossier").scrollTop = 0; // новый счёт: оценка снова видна
  const level = levelAt(card, threshold), { summary } = card;
  const whole = wholePoints(card), sum = whole.reduce((all, points) => all + points, 0);
  const rows = card.reasons.map((reason, n) => [reason, whole[n]]);
  const own = rows.filter(([reason]) => !isExtra(reason)), extras = rows.filter(([reason]) => isExtra(reason));
  $("card-account").textContent = card.account;
  $("card-risk").className = `risk ${level}`;
  $("card-level").textContent = t(`levels/${level}`);
  $("card-score").textContent = card.score;
  $("reasons").replaceChildren(...(own.length ? own.map(reasonRow) : [el("li", "", t("ui/no_reason"))]));
  $("extras-block").hidden = !extras.length;
  $("capped").textContent = sum === card.score ? "" : t("ui/capped", { sum, score: card.score });
  $("extras").replaceChildren(...extras.map(reasonRow));
  $("flow").replaceChildren(pair(t("ui/in_kzt"), money(summary.in_kzt)), pair(t("ui/out_kzt"), money(summary.out_kzt)));
  $("summary").replaceChildren(...[
    ["counterparties", number(summary.counterparties)],
    ["tx_count", number(summary.tx_count)], ["first_seen", dateText(summary.first_seen)], ["last_seen", dateText(summary.last_seen)],
  ].map(([name, value]) => pair(t(`ui/${name}`), value)));
}
