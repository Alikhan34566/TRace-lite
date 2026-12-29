/** Крипто-связи: загрузка, список счетов под общим списком и раздел в досье. */
import { ApiError, getCrypto, sendFile } from "./api.js";
import { $, el, pair } from "./dom.js";
import { dateText, money, number } from "./format.js";
import { t } from "./i18n.js";
import { errorText } from "./upload.js";

const EMPTY = { links: null, report: null, error: null, busy: false, card: null, own: null };
let shown = EMPTY; // нужно, чтобы перерисовать при смене языка
let asking = 0; // номер последней загрузки: ответ, который пришёл после нового файла, не показываем

export const hasCrypto = () => shown.links !== null;

function cell(...lines) {
  const node = el("td");
  node.append(...lines.map((line) => el("span", "", line)));
  return node;
}

function matchRow(match) {
  const row = el("tr"), percent = number(match.diff_percent);
  const last = cell(`${match.diff_percent > 0 ? "+" : ""}${percent}%`, t("crypto/after", { hours: match.delay_minutes / 60 }));
  last.className = "num";
  row.append(cell(match.bank_tx_id, dateText(match.bank_time), money(match.bank_kzt)),
    cell(match.crypto_tx_id, dateText(match.crypto_time), money(match.crypto_usdt, "USDT")), last);
  return row;
}

function linkBlock(link) {
  const facts = el("dl", "pairs"), table = el("table"), head = el("thead"), titles = el("tr"), body = el("tbody");
  facts.append(pair(t("crypto/wallet"), link.wallet), pair(t("crypto/matches"), number(link.match_count)), pair(t("ui/amount"), money(link.total_kzt)));
  titles.append(el("th", "", t("crypto/bank")), el("th", "", t("crypto/crypto")), el("th", "num", t("crypto/difference")));
  head.append(titles);
  body.append(...link.matches.map(matchRow));
  table.append(head, body);
  return [facts, table];
}

export function drawCrypto(next = {}) {
  shown = { ...shown, ...next };
  const { links, report, error, busy, card, own } = shown;
  $("crypto-status").textContent = busy ? t("ui/checking_file") : links ? t(links.length ? "crypto/found" : "crypto/none", { count: links.length }) : "";
  $("crypto-error").textContent = error ? errorText(error).join(". ") : "";
  $("crypto-skipped").textContent = report?.skipped ? t("crypto/skipped", { ...report,
    reasons: Object.entries(report.reasons).map(([why, count]) => `${t(`skip_reasons/${why}`)}: ${number(count)}`) }) : "";
  $("crypto-accounts").replaceChildren(...[...new Set(links?.map(({ account }) => account))].map((account) => {
    const row = el("li"), open = el("button", "link", account);
    open.type = "button";
    open.dataset.account = account;
    row.append(open);
    return row;
  }));
  $("crypto-block").hidden = !own;
  if (!own) return;
  $("crypto-note").textContent = t(own.length ? "crypto/note" : card.level === "green" ? "crypto/not_checked" : "crypto/account_none");
  $("crypto-links").replaceChildren(...own.flatMap(linkBlock));
}

/** Новый файл с переводами: прошлые связи к нему не относятся. */
export function resetCrypto(links) {
  asking += 1;
  drawCrypto({ ...EMPTY, links });
}

/** Файл не подошёл: причину пишем здесь же, прошлые связи остаются. Пропал основной файл: решает main.js. true: связи новые. */
export async function takeCrypto(getFile) {
  if (shown.busy) return false;
  const mine = ++asking;
  drawCrypto({ busy: true, error: null, report: null });
  try {
    const report = await sendFile(await getFile(), "api/crypto"), links = await getCrypto();
    if (mine !== asking) return false;
    drawCrypto({ report, links, busy: false });
    return true;
  } catch (error) {
    if (mine !== asking) return false;
    drawCrypto({ busy: false });
    if (!(error instanceof ApiError) || ["no_file", "session_expired", "server_restarted"].includes(error.code)) throw error;
    drawCrypto({ error, report: error.details }); // если битых строк слишком много, там их причины
    return false;
  }
}
