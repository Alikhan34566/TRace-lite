/** Блок «Объяснение» в досье. Грузится отдельно: оценка и граф его не ждут. */
import { ApiError, getExplanation } from "./api.js";
import { $, el } from "./dom.js";
import { splitSteps } from "./format.js";
import { lang, t } from "./i18n.js";
import { errorText } from "./upload.js";

const NAMES = { gemini: "Gemini", groq: "Groq" };
let account = null, asked = 0, playing = null, loading = null;
export let evidence = [];

/** Виден один вид блока: wait, text или error. */
function show(view) {
  $("explain-wait").hidden = view !== "wait";
  for (const id of ["explain-text", "explain-source", "explain-note"]) $(id).hidden = view !== "text";
  $("explain-error").hidden = view !== "error";
  $("evidence").hidden = view !== "text" || !evidence.length;
}

function stepMark(step) {
  const mark = el("button", "step-mark", step);
  mark.type = "button";
  mark.dataset.step = step;
  mark.setAttribute("aria-label", t("ui/step", { step }));
  return mark;
}

/** Плашки подряд и скобка или точка после них не разрываются переносом строки. */
function pieces(parts) {
  const nodes = [];
  let row = null;
  for (const { step, text = "" } of parts) {
    if (step) {
      if (!row) nodes.push(row = el("span", "step-row"));
      row.append(stepMark(step));
      continue;
    }
    const close = row ? text.match(/^[^\s\p{L}\d]*/u)[0] : "";
    row?.append(close);
    row = null;
    nodes.push(text.slice(close.length));
  }
  return nodes;
}

/** «① TX10234, TX10235 · ещё 3»: до двух номеров, остальные в таблице. */
function evidenceRow({ step, rule, tx_ids }, n) {
  const row = el("button", "evidence-row"), ids = tx_ids.slice(0, 2).join(", "), more = tx_ids.length - 2;
  row.type = "button";
  row.dataset.evidence = n;
  row.append(step ? el("b", "step-number", step) : el("b", "", t(`rule_names/${rule}`)), el("span", "ids", ids));
  if (more > 0) row.append(el("span", "", `· ${t("ui/more_accounts", { size: more })}`));
  if (step) row.setAttribute("aria-label", `${t("ui/step", { step })}: ${[...row.childNodes].slice(1).map((part) => part.textContent).join(" ")}`);
  return row;
}

function draw({ text, steps_used, source, evidence: found }) {
  evidence = found;
  $("evidence-rows").replaceChildren(...evidence.map(evidenceRow));
  $("explain-text").replaceChildren(...pieces(splitSteps(text, steps_used)));
  $("explain-source").textContent = t("ui/explain_source", { source: NAMES[source] ?? t("ui/explain_template") });
  show("text");
  markStep(playing); // текст пришёл посреди показа пути
}

/** lines: сколько будет строк в «Основании». Держим под них место, иначе «Причины» прыгнут, когда придёт текст. */
export function loadExplanation(next, lines) {
  return loading = load(next, lines);
}

async function load(next, lines) {
  account = next;
  if (lines !== undefined) $("explain-wait").style.setProperty("--lines", lines);
  const mine = ++asked;
  evidence = [];
  show("wait");
  let answer;
  try {
    answer = await getExplanation(account, lang);
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    if (mine !== asked) return;
    $("explain-error-text").textContent = errorText(error)[1];
    return show("error");
  }
  if (mine === asked) draw(answer); // пока ждали, могли открыть другой счёт или сменить язык
}

/** Ждёт объяснение, которое уже грузится, нового запроса не шлёт. Пока ждали, могли сменить язык: тогда ждём новое. */
export async function explained() {
  for (let seen; seen !== loading;) await (seen = loading);
}

export function clearExplanation() {
  account = null;
  asked += 1;
  evidence = [];
  $("explain-text").replaceChildren();
  $("evidence-rows").replaceChildren();
}

/** Стрелка под мышью: плашки её шага в тексте. Во время показа пути молчит: рамка там значит «идёт этот шаг». */
export function hintStep(step) {
  if (playing) step = null;
  for (const mark of $("explain-text").querySelectorAll("button")) mark.classList.toggle("hinted", Number(mark.dataset.step) === step);
}

/** «Показать путь»: плашки идущего шага. Класс свой, чтобы мышь его не сбрасывала. */
export function markStep(step) {
  playing = step;
  if (step) hintStep(null);
  for (const mark of $("explain-text").querySelectorAll("button")) mark.classList.toggle("playing", Number(mark.dataset.step) === step);
}

/** onStep(номер или null): мышь или фокус на плашке. onEvidence(запись): открыть её переводы. */
export function setUpExplanation(onStep, onEvidence) {
  const point = ({ target }) => { const step = Number(target.dataset.step) || null; hintStep(step); onStep(step); };
  const leave = () => { hintStep(null); onStep(null); };
  for (const name of ["mouseover", "focusin"]) $("explain-text").addEventListener(name, point);
  for (const name of ["mouseleave", "focusout"]) $("explain-text").addEventListener(name, leave);
  $("explain-text").addEventListener("click", ({ target }) => {
    const found = evidence.find(({ step }) => step === Number(target.dataset.step));
    if (found) onEvidence(found);
  });
  $("evidence-rows").addEventListener("click", ({ target }) => {
    const row = target.closest("button");
    if (row) onEvidence(evidence[row.dataset.evidence]);
  });
  $("explain-retry").addEventListener("click", () => loadExplanation(account));
}
