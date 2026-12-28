/**
 * Все анимации экрана. Правило одно: сначала экран рисует конечное состояние, потом движение ведёт к нему.
 * Поэтому без GSAP, с настройкой «меньше движения» или при обрыве на экране всё равно правильные данные.
 */
import { $, css } from "./dom.js";
import { number } from "./format.js";

const { gsap } = window;
const lessMotion = matchMedia("(prefers-reduced-motion: reduce)");
export const isStill = () => !gsap || lessMotion.matches;
const bit = () => (Math.random() < 0.5 ? "0" : "1");

/** Заголовок расшифровывается из 0 и 1. Ширину слов закрепляем, чтобы строки не прыгали. */
export async function decode(node) {
  if (isStill()) return;
  gsap.set(node, { autoAlpha: 0 });
  await Promise.race([document.fonts.ready, new Promise((done) => setTimeout(done, 600))]);
  gsap.set(node, { clearProps: "opacity,visibility" });
  const text = node.textContent, words = text.split(" ").map((word) => {
    const span = document.createElement("span");
    span.textContent = word;
    span.style.display = "inline-block";
    return span;
  });
  node.setAttribute("aria-label", text); // программа чтения с экрана услышит слова, а не нули
  node.replaceChildren(...words.flatMap((span, n) => (n ? [" ", span] : [span])));
  for (const [span, width] of words.map((one) => [one, one.offsetWidth])) span.style.width = `${width}px`;
  const parts = words.map((span) => [span, span.textContent]), state = { shown: 0 };
  gsap.to(state, {
    shown: text.length, duration: 0.9, ease: "power1.in",
    onUpdate() {
      let before = 0;
      for (const [span, word] of parts) {
        span.textContent = [...word].map((letter, n) => (before + n < state.shown ? letter : bit())).join("");
        before += word.length + 1;
      }
    },
    onComplete() {
      node.removeAttribute("aria-label");
      if (words[0].parentNode === node) node.textContent = text; // иначе язык уже сменили и текст другой
    },
  });
}

/** Экран загрузки рассыпается на клетки, под ними уже готовые панели: клавиши работают сразу. */
let wiping;
export function wipe() {
  if (isStill()) return;
  wiping?.kill();
  const canvas = $("wipe"), context = canvas.getContext("2d"), { innerWidth: width, innerHeight: height } = window;
  const size = Math.ceil(width / 32), cells = [], state = { gone: 0 };
  canvas.width = width;
  canvas.height = height;
  canvas.hidden = false;
  for (let x = 0; x < width; x += size) for (let y = 0; y < height; y += size) cells.push({ x, y, sign: bit(), at: 0.25 * (x / width) + 0.6 * Math.random() + 0.05 });
  context.font = `500 ${size / 2}px ${css("--mono")}`;
  context.textAlign = "center";
  context.textBaseline = "middle";
  const [black, white, dim] = ["--bg", "--text", "--muted"].map(css);
  const draw = () => {
    context.clearRect(0, 0, width, height);
    for (const { x, y, sign, at } of cells) {
      if (at < state.gone) continue;
      const last = at - state.gone < 0.1; // перед исчезновением клетка вспыхивает белым
      context.fillStyle = last ? white : black;
      context.fillRect(x, y, size, size);
      context.fillStyle = last ? black : dim;
      context.fillText(sign, x + size / 2, y + size / 2);
    }
  };
  draw();
  wiping = gsap.to(state, { gone: 1, duration: 0.7, ease: "none", onUpdate: draw, onComplete() { canvas.hidden = true; } });
}

/** Число добегает до нового значения. Новый запуск на том же месте отменяет прошлый. */
const counting = new Map();
function count(node, from, to, duration) {
  counting.get(node)?.kill();
  if (from === to) return;
  const state = { value: from };
  node.textContent = number(from);
  counting.set(node, gsap.to(state, { value: to, duration, ease: "power2.out", onUpdate() { node.textContent = number(Math.round(state.value)); } }));
}

export function revealDossier(card) {
  if (isStill()) return;
  count($("card-score"), 0, card.score, 0.5);
  gsap.from("#dossier .reasons li", { autoAlpha: 0, x: 12, duration: 0.25, stagger: 0.06, ease: "power2.out", clearProps: "all" });
}

const tiles = () => [...$("tiles").querySelectorAll("b")];
const valueOf = (node) => Number(node.textContent.replace(/\D/g, ""));

/** Плитки: запоминаем числа, перерисовываем список и ведём от старых чисел к новым. */
export function rollTiles(redraw) {
  const before = tiles().map(valueOf);
  redraw();
  if (!isStill()) tiles().forEach((node, n) => count(node, before[n], valueOf(node), 0.3));
}

/** Стрелки появляются по шагам, пунктир бежит туда, куда шли деньги. Стрелки без номера идут последними. */
let trailing;
export function revealTrail(cy) {
  trailing?.kill();
  if (isStill()) return;
  const steps = [...new Set(cy.edges().map((edge) => edge.data("step") ?? Infinity))].sort((a, b) => a - b);
  const each = Math.min(0.22, 0.9 / steps.length);
  cy.edges().style("opacity", 0);
  trailing = gsap.timeline();
  steps.forEach((step, n) => {
    const edges = cy.edges().filter((edge) => (edge.data("step") ?? Infinity) === step), state = { shown: 0 };
    trailing.to(state, {
      shown: 1, duration: 0.3, ease: "power1.out",
      onUpdate() { cy.batch(() => edges.style({ opacity: state.shown, "line-dash-offset": 30 * (1 - state.shown) })); },
      onComplete() { edges.removeStyle("opacity line-dash-offset"); },
    }, n * each);
  });
}
/** Граф перерисовали: старые стрелки больше не существуют. */
export const stopTrail = () => trailing?.kill();
