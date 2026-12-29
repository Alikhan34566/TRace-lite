/** «Показать путь»: связывает плеер шагов с графом, подписью, кнопкой и плашками в тексте. Точка и линия живут в SVG над графом. */
import { $ } from "./dom.js";
import { markStep } from "./explain.js";
import { loopCaption, stepCaption } from "./format.js";
import { closePath, openPath } from "./graph.js";
import { t } from "./i18n.js";
import { createPlayer, TIMES } from "./player.js";

const DOT = 5; // px: радиус точки на экране при любом масштабе
const lessMotion = matchMedia("(prefers-reduced-motion: reduce)");
const easeInOut = (x) => (x < 0.5 ? 4 * x ** 3 : 1 - (2 - 2 * x) ** 3 / 2), easeOut = (x) => 1 - (1 - x) ** 3;

let steps = [], player = null, graph = null, still = false, frame = 0, last = 0, shown = "";
let under = null, over = null, runners = [], rings = [];

function svg(tag, attributes = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  return node;
}

/** Линии лежат под графом, чтобы не закрывать номера шагов, а точки и обводки над ним. */
function addLayer(place) {
  const layer = svg("svg", { class: "path-layer", "aria-hidden": "true" }), group = svg("g");
  layer.append(group);
  $("graph")[place](layer);
  return group;
}

/** Граф сдвинули или приблизили мышью: слой едет вместе с ним. */
function follow() {
  const { x, y, zoom } = graph.viewport();
  for (const group of [under, over]) group.setAttribute("transform", `translate(${x} ${y}) scale(${zoom})`);
  for (const { dot } of runners) dot.setAttribute("r", DOT / zoom);
}

function drawRunners(lines) {
  const late = lines.length > 1 ? TIMES.spread : 0;
  runners = lines.map(({ d, to }, n) => {
    const line = svg("path", { class: "grown", d }), dot = svg("circle", { class: "dot", r: DOT / graph.viewport().zoom });
    under.append(svg("path", { class: "ahead", d }), line);
    over.append(dot);
    const length = line.getTotalLength();
    line.setAttribute("stroke-dasharray", `${length} ${length}`);
    return { line, dot, length, start: late * n / Math.max(1, lines.length - 1), lasts: TIMES.run - late };
  });
  rings = [...new Map(lines.map(({ to }) => [to.id, to])).values()].map(({ x, y, r }) => {
    const ring = svg("circle", { class: "ring", cx: x, cy: y, r, opacity: 0 });
    over.append(ring);
    return ring;
  });
}

function clearRunners() {
  under.replaceChildren();
  over.replaceChildren();
  runners = [];
  rings = [];
}

/** Кольцо: последний шаг вернул деньги первому счёту. У сбора и раздачи одной из сторон нет, пустое с пустым не сравниваем. */
const isLoop = () => Boolean(steps[0].from) && steps[0].from === steps.at(-1).to;

/** Граница шага: только здесь меняется сам граф, поэтому между границами он не перерисовывается. */
function enter({ step, phase, progress }) {
  const running = phase === "run" && !still, done = phase === "lead" || running ? step - 1 : step, closed = phase === "end" && isLoop();
  if (phase !== "hold" || progress === 1) clearRunners();
  if (running) drawRunners(graph.lines(step));
  graph.show(done, running ? step : 0);
  const home = closed && graph.lines(step)[0]?.to; // стрелки может не быть: роль спрятали фильтром
  if (home) { // первый счёт остаётся отмеченным
    const { x, y, r } = home;
    over.append(svg("circle", { class: "ring home", cx: x, cy: y, r }));
  }
  const caption = (closed ? loopCaption : stepCaption)(steps[step - 1]);
  if ($("path-caption").textContent !== caption) $("path-caption").textContent = caption; // иначе программа чтения с экрана повторит её
  markStep(step);
}

function paint() {
  const { step, phase, progress, playing } = player.state, now = `${step} ${phase} ${phase === "hold" && progress === 1}`;
  if (now !== shown) {
    shown = now;
    enter(player.state);
  }
  $("path").dataset.icon = playing ? "pause" : "play";
  $("path-label").textContent = t(phase === "end" ? "path/again" : playing ? "path/pause" : "path/resume");
  if (phase === "run") {
    for (const { line, dot, length, start, lasts } of runners) {
      const gone = easeInOut(Math.min(1, Math.max(0, (progress * TIMES.run - start) / lasts))) * length, { x, y } = line.getPointAtLength(gone);
      line.setAttribute("stroke-dashoffset", length - gone);
      dot.setAttribute("transform", `translate(${x} ${y})`);
    }
  } else if (phase === "hold" && progress < 1) {
    for (const { dot } of runners) dot.remove();
    const ms = progress * TIMES.hold, light = ms < TIMES.arrive ? easeOut(ms / TIMES.arrive) : 1 - easeOut(Math.min(1, (ms - TIMES.arrive) / TIMES.arrive));
    for (const ring of rings) ring.setAttribute("opacity", light);
  }
}

function tick(now) {
  frame = 0;
  player.tick(last ? now - last : 0);
  last = now;
  paint();
  play();
}

/** Кадры нужны, только пока показ идёт: на паузе и в конце страница ничего не считает. */
function play() {
  if (!player.state.playing) last = 0;
  else frame ||= requestAnimationFrame(tick);
}

function start() {
  still = lessMotion.matches;
  graph = openPath({ still, onMove: () => follow() });
  under = addLayer("prepend");
  over = addLayer("append");
  player = createPlayer(steps.length, { ...TIMES, dim: still ? 0 : TIMES.dim });
  shown = "";
  $("trail-foot").classList.add("playing");
  $("path-caption").hidden = false;
  follow();
}

/** Настройку сменили посреди показа: текущий шаг рисуем заново, с точкой или без неё. */
lessMotion.addEventListener("change", () => {
  if (!player) return;
  still = lessMotion.matches;
  shown = "";
  paint();
});

export const isPathOn = () => Boolean(player);

/** Включить, пауза, продолжить, а в конце повторить. Без шагов ничего не делает. */
export function togglePath() {
  if (!steps.length) return;
  if (player) player.toggle();
  else start();
  paint();
  play();
}

export function stepPath(side) {
  player[side > 0 ? "next" : "back"]();
  paint();
  play();
}

/** Единственное место, где показ убирается с экрана. Вызывать можно сколько угодно раз. */
export function stopPath() {
  if (!player) return false;
  cancelAnimationFrame(frame);
  player = null;
  frame = last = 0;
  clearRunners();
  for (const group of [under, over]) group.parentNode.remove();
  closePath();
  markStep(null);
  $("trail-foot").classList.remove("playing");
  $("path-caption").hidden = true;
  $("path-caption").textContent = "";
  $("path").dataset.icon = "play";
  $("path-label").textContent = t("path/show");
  return true;
}

/** Новый счёт или язык. Кнопка есть, только если есть что показывать. */
export function setSteps(next) {
  stopPath();
  steps = next;
  $("path").hidden = !steps.length;
  $("path-hint").hidden = Boolean(steps.length); // вместе с кнопкой подсказка про стрелки в строку не помещается
  $("trail-foot").classList.toggle("stepped", Boolean(steps.length));
  $("path-label").textContent = t("path/show");
}
