/** Состояние экрана, клавиши и связь панелей между собой. */
import { ApiError, getAccount, getAccountCrypto, getAccounts, getCrypto, getDemo, getSummary, getTrail } from "./api.js";
import { drawCrypto, hasCrypto, resetCrypto, takeCrypto } from "./crypto.js";
import { $ } from "./dom.js";
import { drawDossier } from "./dossier.js";
import { clearExplanation, hintStep, loadExplanation, setUpExplanation } from "./explain.js";
import { isExtra, reasonParts } from "./format.js";
import { closeRoles, closeTransfers, drawTrail, hintEdges, nextTransfers, openEvidence, redrawTrail, setUpGraph } from "./graph.js";
import { savedLang, setLang, t } from "./i18n.js";
import { cursorAccount, drawList, markOpened, stepCursor } from "./list.js";
import { remember, wasLoaded } from "./memory.js";
import { isPathOn, setSteps, stepPath, stopPath, togglePath } from "./path.js";
import { letters, revealDossier, rollTiles, unfold } from "./motion.js";
import { drawQuality, loadQuality, takeLabels } from "./quality.js";
import { printReport, saveCsv } from "./report.js";
import { drawUpload, errorText, setUpUpload } from "./upload.js";

const WAIT_MS = 250; // ползунок остановился
const state = { filter: "all", accounts: [], summary: null, startThreshold: null, card: null, trail: null };
let problem = null, again = null, opening = 0, moving = 0;
let lastOpen = null, lastLang = null, opens = 0; // что ещё в пути: этого ждёт отчёт

/** Файл ещё на сервере: с экрана загрузки можно вернуться к счетам. */
function allowBack(can) { $("back").hidden = !can; }

function show(view) {
  const was = document.body.dataset.view;
  document.body.dataset.view = view;
  for (const button of document.querySelectorAll("[data-mode]")) button.setAttribute("aria-pressed", button.dataset.mode === view);
  if (was === "upload" && view === "main") unfold(document.querySelectorAll(".panel"));
  if (was !== "upload" && view === "upload") letters($("upload-heading"));
}

function drawProblem() {
  $("notice").hidden = !problem;
  if (!problem) return;
  const [title, text] = errorText(problem);
  $("notice-title").textContent = $("problem-title").textContent = title;
  $("notice-text").textContent = $("problem-text").textContent = text;
}

/** Выполняет действие. Не вышло: показывает причину и запоминает, что повторить. */
async function attempt(action) {
  try {
    await action();
    problem = null;
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    if (["no_file", "session_expired", "server_restarted"].includes(error.code)) {
      problem = null;
      remember(false);
      state.summary = null; // файла на сервере нет: возвращаться некуда
      allowBack(false);
      drawUpload({ part: "start", error: error.code === "no_file" ? null : error });
      show("upload");
    } else {
      problem = error;
      syncCommand();
      again = action;
      if (!["main", "quality"].includes(document.body.dataset.view)) show("problem");
    }
  }
  drawProblem();
}

function commandError(text = "") {
  $("command-error").textContent = text;
  $("command-input").setAttribute("aria-invalid", Boolean(text));
}

/** В поле поиска тот счёт, который на экране: после клика по списку или обрыва там остался бы другой. */
function syncCommand() {
  if ($("command-input").value) $("command-input").value = state.card?.account ?? "";
}

/** Главная причина словами над графом: схему понятно и без чтения стрелок. */
function drawLead() {
  $("trail-lead").textContent = reasonParts(state.card?.reasons.find((reason) => !isExtra(reason)))?.text ?? "";
}

const listData = () => ({ ...state, opened: state.card?.account });

async function openMain() {
  const [summary, accounts, links] = await Promise.all([getSummary(), getAccounts(), getCrypto()]);
  opening += 1;
  Object.assign(state, { summary, accounts, startThreshold: summary.threshold, filter: "all", card: null });
  drawThreshold(summary.threshold);
  drawQuality({ labelled: summary.has_labels, found: null, report: null, error: null }); // разметка была к прошлому файлу
  resetCrypto(links);
  $("command-input").value = "";
  commandError();
  show("main");
  drawTrail(null);
  drawDossier(null);
  clearExplanation();
  drawList(listData());
  stepCursor(0);
  $("list").focus();
  if (accounts[0]?.main_reason) openAccount(accounts[0].account); // самый рискованный счёт виден сразу
}

function openAccount(account) {
  const mine = ++opening;
  opens += 1;
  return lastOpen = attempt(async () => {
    let card, trail, own;
    try {
      [card, trail, own] = await Promise.all([getAccount(account), getTrail(account), hasCrypto() ? getAccountCrypto(account) : null]);
    } catch (error) {
      if (mine !== opening) return;
      if (error.code !== "account_not_found") throw error;
      commandError(t("upload_errors/account_not_found", { account }));
      return;
    }
    if (mine !== opening) return; // пока ждали ответ, открыли другой счёт
    Object.assign(state, { card, trail });
    commandError();
    syncCommand();
    markOpened(card.account); // номер мог быть набран в другом регистре
    drawDossier(card, state.summary.threshold);
    drawCrypto({ card, own });
    revealDossier(card);
    drawLead();
    drawTrail(trail, card.reasons.length > 0, card.summary.counterparties);
    setSteps(trail.steps);
    loadExplanation(card.account, trail.steps.length || card.reasons.filter((reason) => reason.tx_ids.length).length); // не ждём: LLM отвечает секунды
    $("opened").textContent = `${card.account}, ${card.score}, ${$("card-level").textContent}`; // слышно в программе чтения с экрана
    if (document.activeElement === $("command-input")) $("list").focus(); // дальше снова работают стрелки
  }).finally(() => { opens -= 1; });
}

/** Ждёт счёт и язык, которые ещё в пути: отчёт нужен о том, что выбрали. false: новый счёт так и не открылся. */
async function ready() {
  const was = state.card, waiting = opens > 0;
  for (let account, language; account !== lastOpen || language !== lastLang;) {
    [account, language] = [lastOpen, lastLang];
    await account;
    await language;
  }
  return Boolean(state.card) && !(waiting && state.card === was);
}

function closeAccount() {
  opening += 1;
  state.card = null;
  syncCommand();
  markOpened(null);
  drawDossier(null);
  clearExplanation();
  drawTrail(null);
}

/** Крипто-файл загрузили при открытом счёте: его раздел в досье дорисовываем, остальное не трогаем. */
async function loadCrypto(getFile) {
  if (!(await takeCrypto(getFile))) return;
  await lastOpen; // этот счёт могли начать открывать ещё до связей
  const { card } = state;
  if (!card) return;
  const own = await getAccountCrypto(card.account);
  if (card === state.card) drawCrypto({ card, own });
}

/** Порог один на оба экрана. */
function drawThreshold(value) {
  for (const input of document.querySelectorAll(".threshold input")) input.value = value;
  for (const output of document.querySelectorAll(".threshold output")) output.textContent = value;
}

function setThreshold(value, wait = WAIT_MS) {
  drawThreshold(value);
  clearTimeout(moving);
  moving = setTimeout(() => attempt(async () => {
    const asked = Number(value), summary = await getSummary(asked);
    if (asked !== Number($("threshold").value)) return; // ползунок уже уехал дальше
    state.summary = summary;
    rollTiles(() => drawList(listData()));
    drawDossier(state.card, summary.threshold);
    if (document.body.dataset.view === "quality") await loadQuality();
  }), wait);
}

async function useLang(next) {
  try {
    await setLang(next);
  } catch {
    throw new ApiError("offline");
  }
  redraw();
}

async function start() {
  await useLang(savedLang());
  if (wasLoaded()) await openMain();
  else show("upload");
}

function redraw() {
  for (const button of document.querySelectorAll("[data-lang]")) button.setAttribute("aria-pressed", button.dataset.lang === savedLang());
  drawUpload();
  drawQuality();
  drawCrypto();
  drawProblem();
  commandError();
  if (!state.summary) return;
  drawList(listData());
  drawDossier(state.card, state.summary.threshold);
  drawLead();
  redrawTrail();
  if (state.card) loadExplanation(state.card.account);
}

async function openQuality() {
  stopPath();
  await loadQuality();
  show("quality");
}

function goBack() {
  show("main");
  $("list").focus();
}

function onKey(event) {
  if (event.key === "Escape" && document.body.dataset.view === "upload" && !$("back").hidden && !$("upload-start").hidden) return goBack();
  if (document.body.dataset.view !== "main" || event.ctrlKey || event.altKey || event.metaKey) return;
  const field = event.target.matches("input"), button = event.target.matches("button, a, summary");
  if (event.key === "Escape") {
    if (field) {
      event.target.blur();
      commandError();
      if (event.target.type === "range") stopPath(); // на ползунке порога ничего не печатают
    }
    else stopPath() || closeRoles() || closeTransfers() || closeAccount();
  } else if (field) {
    return;
  } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    stepCursor(event.key === "ArrowDown" ? 1 : -1);
  } else if (event.key === "Enter" && !button) {
    if (cursorAccount()) openAccount(cursorAccount());
  } else if (event.key === "/" || event.code === "Slash") { // в русской раскладке на этой клавише точка
    $("command-input").select();
  } else if (event.code === "KeyG") {
    if (state.card) $("graph").focus();
  } else if (event.code === "KeyP") {
    if (state.card && !event.repeat) togglePath();
  } else if (isPathOn() && event.code === "Space" && !button) {
    if (!event.repeat) togglePath();
  } else if (isPathOn() && (event.key === "ArrowLeft" || event.key === "ArrowRight")) {
    stepPath(event.key === "ArrowRight" ? 1 : -1);
  } else if (event.code === "KeyT") {
    if (state.card) nextTransfers();
  } else {
    return;
  }
  event.preventDefault();
}

setUpUpload(() => attempt(openMain));
setUpGraph(openAccount, hintStep, stopPath);
$("path").addEventListener("click", togglePath);
setUpExplanation(hintEdges, openEvidence);
addEventListener("keydown", onKey);
$("list").addEventListener("click", ({ target }) => {
  const row = target.closest("li");
  if (row) openAccount(row.dataset.account);
});
$("tiles").addEventListener("click", ({ target }) => {
  const tile = target.closest("button");
  if (!tile) return;
  state.filter = tile.dataset.filter;
  drawList(listData());
});
for (const input of document.querySelectorAll(".threshold input")) input.addEventListener("input", () => setThreshold(input.value));
document.querySelector("[data-mode=main]").addEventListener("click", goBack);
document.querySelector("[data-mode=quality]").addEventListener("click", () => attempt(openQuality));
$("choose-labels").addEventListener("click", () => $("labels-file").click());
$("demo-labels").addEventListener("click", () => attempt(() => takeLabels(() => getDemo("demo_labels.csv"))));
$("labels-file").addEventListener("change", ({ target }) => {
  const [file] = target.files;
  if (file) attempt(() => takeLabels(() => file));
  target.value = ""; // иначе тот же исправленный файл второй раз не выберется
});
$("choose-crypto").addEventListener("click", () => $("crypto-file").click());
$("demo-crypto").addEventListener("click", () => attempt(() => loadCrypto(() => getDemo("demo_crypto.csv"))));
$("crypto-file").addEventListener("change", ({ target }) => {
  const [file] = target.files;
  if (file) attempt(() => loadCrypto(() => file));
  target.value = ""; // иначе тот же исправленный файл второй раз не выберется
});
$("crypto-accounts").addEventListener("click", ({ target }) => {
  if (target.dataset.account) openAccount(target.dataset.account);
});
$("quality").addEventListener("click", ({ target }) => {
  const { account } = target.dataset;
  if (!account) return;
  goBack();
  openAccount(account);
});
$("reset").addEventListener("click", () => setThreshold(state.startThreshold, 0));
$("report-pdf").addEventListener("click", () => printReport(ready, () => state, () => {
  stopPath();
  drawDossier(state.card, state.summary.threshold); // цифры и строки могли ещё появляться
}));
$("report-csv").addEventListener("click", async () => {
  if (await ready()) attempt(() => saveCsv(state.card.account));
});
$("command-input").addEventListener("input", () => commandError());
$("command").addEventListener("submit", (event) => {
  event.preventDefault();
  const account = $("command-input").value.trim();
  if (account) openAccount(account);
});
$("new-file").addEventListener("click", () => { stopPath(); allowBack(true); drawUpload({ part: "start" }); show("upload"); });
$("back").addEventListener("click", goBack);
for (const button of document.querySelectorAll("[data-lang]")) button.addEventListener("click", () => { lastLang = attempt(() => useLang(button.dataset.lang)); });
for (const button of document.querySelectorAll(".retry")) button.addEventListener("click", () => attempt(again));

await attempt(start);
