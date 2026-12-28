/** Фон загрузки: растр из точек, в котором справа проступает граф переводов, и по связям идут деньги. */
import { $, calm, css } from "./dom.js";

const STEP = 12, LAP_MS = 7000;
// Сбор и раздача: отправители слева, счёт посередине, получатели справа. Доли ширины и высоты поля
const NODES = [[0.08, 0.1, 9], [0, 0.36, 9], [0.03, 0.64, 9], [0.12, 0.9, 9], [0.46, 0.5, 26], [0.86, 0.14, 13], [1, 0.48, 13], [0.84, 0.86, 13]];
const LINKS = [[0, 4], [1, 4], [2, 4], [3, 4], [4, 5], [4, 6], [4, 7]];
const canvas = $("dots"), context = canvas.getContext("2d");
let dots = [], frame = 0, size = { width: 0, height: 0 };

/** Для каждой точки растра заранее считаем, лежит ли она на узле или на связи и в каком месте связи. */
function build() {
  size = canvas.getBoundingClientRect();
  const { width, height } = size, scale = devicePixelRatio;
  canvas.width = width * scale;
  canvas.height = height * scale;
  context.setTransform(scale, 0, 0, scale, 0, 0);
  const left = width * 0.56, nodes = NODES.map(([x, y, r]) => [left + x * width * 0.37, height * (0.14 + y * 0.72), r * Math.max(1, width / 1366)]);
  dots = [];
  for (let x = STEP / 2; x < width; x += STEP) {
    for (let y = STEP / 2; y < height; y += STEP) {
      const dot = { x, y, node: 0, line: 0, turn: 0, fade: Math.min(1, Math.max(0, (x / width - 0.42) / 0.16)) };
      if (!dot.fade) continue; // под текстом точек нет
      for (const [nx, ny, r] of nodes) dot.node = Math.max(dot.node, Math.min(1, Math.max(0, (r + STEP - Math.hypot(x - nx, y - ny)) / STEP)));
      LINKS.forEach(([from, to], n) => {
        const [ax, ay] = nodes[from], dx = nodes[to][0] - ax, dy = nodes[to][1] - ay;
        const at = Math.min(1, Math.max(0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)));
        const line = Math.max(0, 1 - Math.hypot(x - ax - at * dx, y - ay - at * dy) / (STEP * 0.8));
        if (line > dot.line) Object.assign(dot, { line, turn: (at + (to === 4 ? 0 : 1)) / 2 + (n % 4) * 0.03 }); // сначала сбор, потом раздача
      });
      dots.push(dot);
    }
  }
}

function draw(now) {
  const head = (now / LAP_MS) % 1.4;
  context.clearRect(0, 0, size.width, size.height);
  context.fillStyle = css("--line-strong");
  for (const { x, y, node, line, turn, fade } of dots) {
    const passing = line * Math.max(0, 1 - Math.abs(head - turn) / 0.09);
    context.globalAlpha = fade * Math.min(0.85, 0.22 + node * 0.55 + line * 0.3 + passing * 0.4);
    context.beginPath();
    context.arc(x, y, 1 + node * 3 + line * 1.1 * (1 - node) + passing * 1.4, 0, Math.PI * 2);
    context.fill();
  }
  if (!calm.matches) frame = requestAnimationFrame(draw);
}

export function startDots() {
  stopDots();
  build();
  draw(calm.matches ? 0 : performance.now());
}
export const stopDots = () => cancelAnimationFrame(frame);
