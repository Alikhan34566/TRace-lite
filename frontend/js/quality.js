/** Экран «Качество»: precision и recall по разметке, лишние тревоги и пропуски. */
import { ApiError, getMetrics, sendFile } from "./api.js";
import { $, el } from "./dom.js";
import { number, percent } from "./format.js";
import { t } from "./i18n.js";
import { errorText } from "./upload.js";

let shown = { labelled: false, found: null, report: null, error: null }; // нужно, чтобы перерисовать при смене языка

/** Схему в чужой разметке могут назвать как угодно: незнакомую показываем как есть. */
function schemeName(scheme) {
  const key = `schemes/${scheme}`, name = t(key);
  return name === key ? scheme || "—" : name;
}

function drawTable(id, accounts, total) {
  $(id).replaceChildren(...accounts.map(({ account, score, rules, scheme }) => {
    const row = el("tr"), name = el("td"), open = el("button", "link", account);
    open.type = "button";
    open.dataset.account = account;
    name.append(open);
    row.append(name, el("td", "num", score), el("td", "", rules.map((rule) => t(`rule_names/${rule}`)).join(", ") || "—"));
    if (scheme !== undefined) row.append(el("td", "", schemeName(scheme)));
    return row;
  }));
  $(`${id}-box`).hidden = !total;
  $(`${id}-note`).textContent = !total ? t("quality/none") : accounts.length < total ? t("ui/first_rows", { shown: accounts.length, total }) : "";
}

export function drawQuality(next = {}) {
  shown = { ...shown, ...next };
  const { found, report, error } = shown;
  $("quality-empty").hidden = Boolean(found);
  $("quality-result").hidden = !found;
  $("labels-error").hidden = !error;
  if (error) [$("labels-error-title").textContent, $("labels-error-text").textContent] = errorText(error);
  $("labels-skipped").textContent = report?.skipped ? t("quality/skipped", { ...report,
    reasons: Object.entries(report.reasons).map(([why, count]) => `${t(`skip_reasons/${why}`)}: ${number(count)}`) }) : "";
  if (!found) return;
  const { tp, fp, fn, not_in_data: missing } = found;
  $("precision").textContent = percent(found.precision);
  $("recall").textContent = percent(found.recall);
  $("quality-count").textContent = t("quality/count", { flagged: tp + fp, tp, suspicious: tp + fn });
  $("not-in-data").textContent = missing ? t("quality/not_in_data", { count: missing }) : "";
  drawTable("false-alarms", found.false_alarms, fp);
  drawTable("missed", found.missed, fn);
}

export async function loadQuality() {
  if (!shown.labelled) return;
  const asked = $("threshold").value, found = await getMetrics(asked);
  if (asked === $("threshold").value) drawQuality({ found }); // иначе ползунок уже уехал дальше
}

/** Файл не подошёл: причину пишем здесь же, прошлая разметка остаётся. Пропал основной файл: решает main.js. */
export async function takeLabels(getFile) {
  try {
    drawQuality({ report: await sendFile(await getFile(), "api/labels"), error: null, labelled: true });
  } catch (error) {
    if (!(error instanceof ApiError) || ["no_file", "session_expired", "server_restarted"].includes(error.code)) throw error;
    drawQuality({ error, report: null });
    return;
  }
  await loadQuality();
}
