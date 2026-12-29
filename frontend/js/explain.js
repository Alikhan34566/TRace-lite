/** Блок «Объяснение» в досье. Грузится отдельно: оценка и граф его не ждут. */
import { ApiError, getExplanation } from "./api.js";
import { $, el } from "./dom.js";
import { splitSteps } from "./format.js";
import { lang, t } from "./i18n.js";
import { errorText } from "./upload.js";

const NAMES = { gemini: "Gemini", groq: "Groq" };
let account = null, asked = 0, playing = null;

/** Виден один вид блока: wait, text или error. */
function show(view) {
  $("explain-wait").hidden = view !== "wait";
  for (const id of ["explain-text", "explain-source", "explain-note"]) $(id).hidden = view !== "text";
  $("explain-error").hidden = view !== "error";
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

function draw({ text, steps_used, source }) {
  $("explain-text").replaceChildren(...pieces(splitSteps(text, steps_used)));
  $("explain-source").textContent = t("ui/explain_source", { source: NAMES[source] ?? t("ui/explain_template") });
  show("text");
  markStep(playing); // текст пришёл посреди показа пути
}

export async function loadExplanation(next) {
  account = next;
  const mine = ++asked;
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

export function clearExplanation() {
  account = null;
  asked += 1;
  $("explain-text").replaceChildren();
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

/** onStep(номер или null): мышь или фокус на плашке. */
export function setUpExplanation(onStep) {
  const point = ({ target }) => { const step = Number(target.dataset.step) || null; hintStep(step); onStep(step); };
  const leave = () => { hintStep(null); onStep(null); };
  for (const name of ["mouseover", "focusin"]) $("explain-text").addEventListener(name, point);
  for (const name of ["mouseleave", "focusout"]) $("explain-text").addEventListener(name, leave);
  $("explain-retry").addEventListener("click", () => loadExplanation(account));
}
