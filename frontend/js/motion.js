/**
 * Все анимации экрана. Правило одно: сначала экран рисует конечное состояние, потом движение ведёт к нему.
 * Поэтому без GSAP, с настройкой «меньше движения» или при обрыве на экране всё равно правильные данные.
 */
import { $ } from "./dom.js";
import { number } from "./format.js";

const { gsap } = window;
const lessMotion = matchMedia("(prefers-reduced-motion: reduce)");
export const isStill = () => !gsap || lessMotion.matches;

/** Заголовок проступает по буквам вразброс. Слово не рвём: буквы переносятся вместе. */
export function letters(node) {
  if (isStill()) return;
  const text = node.textContent, words = text.split(" ").map((word) => {
    const span = document.createElement("span");
    span.style.whiteSpace = "nowrap";
    span.append(...[...word].map((letter) => Object.assign(document.createElement("span"), { textContent: letter })));
    return span;
  });
  node.setAttribute("aria-label", text); // программа чтения с экрана услышит слова, а не буквы
  node.replaceChildren(...words.flatMap((span, n) => (n ? [" ", span] : [span])));
  gsap.from(words.flatMap((span) => [...span.children]), {
    opacity: 0, duration: 0.45, ease: "power1.out", stagger: { amount: 0.55, from: "random" },
    onComplete() {
      node.removeAttribute("aria-label");
      if (words[0].parentNode === node) node.textContent = text; // иначе язык уже сменили и текст другой
    },
  });
}

/** Ночь экрана загрузки сжимается в тёмную панель досье. Под ней уже готовый экран: клавиши работают сразу. */
export function foldInto(panel) {
  if (isStill()) return;
  const cover = $("cover"), { left, top, right, bottom } = panel.getBoundingClientRect();
  if (bottom > innerHeight) return; // узкое окно: досье ниже экрана
  cover.hidden = false;
  gsap.fromTo(cover, { clipPath: "inset(0px 0px 0px 0px)" }, {
    clipPath: `inset(${top}px ${innerWidth - right}px ${innerHeight - bottom}px ${left}px)`, duration: 0.75, ease: "power3.inOut", overwrite: true,
    onComplete() { cover.hidden = true; },
  });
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
