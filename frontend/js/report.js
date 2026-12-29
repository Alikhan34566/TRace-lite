/** Отчёт по счёту: белый лист для печати в PDF и CSV с переводами. Лист собирается из того, что уже на экране. */
import { getReport } from "./api.js";
import { $, el } from "./dom.js";
import { evidence, explained } from "./explain.js";
import { stepCaption } from "./format.js";
import { asProof, isFiltered, picture, proofTitle, transferRows, transfersNote } from "./graph.js";
import { lang, t } from "./i18n.js";

let busy = false;

function copy(id) {
  const node = $(id).cloneNode(true);
  node.removeAttribute("id");
  return node;
}

function part(key, ...nodes) {
  const section = el("section");
  section.append(el("h2", "", t(key)), ...nodes);
  return section;
}

function explanation() {
  if (!$("explain-error").hidden) return [el("p", "", t("report/no_explanation", { why: $("explain-error-text").textContent }))];
  return [copy("explain-text"), copy("explain-source"), copy("explain-note")];
}

function proofTable(one) {
  const edge = asProof(one), table = el("table", "proof"), body = el("tbody");
  body.append(...transferRows(edge));
  table.append($("transfers").querySelector("thead").cloneNode(true), body);
  return [el("h3", "", proofTitle(edge)), table, el("p", "note", transfersNote(edge))];
}

/** Собирает лист и открывает окно печати. После печати или отмены лист исчезает. */
async function print({ card, trail }) {
  const image = el("img"), title = document.title, risk = el("p", "report-risk");
  image.src = picture();
  image.alt = t("report/graph");
  risk.append(el("strong", "", card.score), ` / 100 · ${$("card-level").textContent}`);
  $("report").replaceChildren(
    el("p", "report-mark", t("report/draft")), el("h1", "", t("report/title", { account: card.account })),
    el("p", "", t("report/date", { date: new Date().toLocaleString("ru", { dateStyle: "short", timeStyle: "short" }) })), risk,
    part("ui/reasons", copy("reasons"), ...($("extras-block").hidden ? [] : [copy("extras")]), copy("capped")),
    part("ui/summary", copy("flow"), copy("summary")),
    part("report/graph", image, copy("legend"), copy("trail-note"), ...(isFiltered() ? [el("p", "note", t("report/filtered"))] : [])),
    ...(trail.steps.length ? [part("report/steps", ...trail.steps.map((step) => el("p", "", stepCaption(step))))] : []),
    part("ui/explanation", ...explanation()),
    ...(evidence.length ? [part("report/transfers", ...evidence.flatMap(proofTable))] : []),
    ...($("explain-error").hidden ? [] : [part("report/transfers", el("p", "", t("report/no_transfers")))]), // приходят тем же ответом
    el("p", "report-mark", t("report/synthetic")),
  );
  await image.decode(); // иначе окно печати откроется раньше, чем появится картинка
  document.title = `trace_${card.account}`; // это имя браузер предложит для PDF
  document.body.classList.add("printing");
  addEventListener("afterprint", () => {
    document.title = title;
    document.body.classList.remove("printing");
    $("report").replaceChildren();
  }, { once: true });
  window.print();
}

/** ready() ждёт счёт и язык, которые ещё грузятся. now() отдаёт открытый счёт. prepare() готовит экран: останавливает анимации. */
export async function printReport(ready, now, prepare) {
  if (busy) return;
  busy = true;
  let status = "";
  try {
    $("report-status").textContent = t("report/preparing");
    if (!(await ready())) return;
    const { card } = now();
    await explained();
    if (!(await ready())) return;
    await explained(); // пока ждали, могли сменить язык
    if (now().card !== card) return; // или счёт
    prepare();
    await print(now());
  } catch (error) {
    status = t("report/failed");
    throw error; // подробности остаются в консоли
  } finally {
    $("report-status").textContent = status;
    busy = false;
  }
}

export async function saveCsv(account) {
  const { name, blob } = await getReport(account, lang), link = el("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  URL.revokeObjectURL(link.href);
}
