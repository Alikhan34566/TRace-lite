/** Фон загрузки: поле из 0 и 1. Единицы складываются в счета и связи между ними. */
import { $, css } from "./dom.js";
import { isStill } from "./motion.js";

const CELL = 22, FRAME = 0.07, LAP = 1.5; // секунды: поле щёлкает, а не плывёт
const CENTER = 4;
// Сбор и раздача: отправители слева, счёт посередине, получатели справа. Доли ширины и высоты, размер в клетках
const NODES = [[0.53, 0.14, 1], [0.5, 0.4, 1], [0.51, 0.66, 1], [0.56, 0.9, 1], [0.73, 0.52, 3], [0.91, 0.2, 2], [0.93, 0.52, 2], [0.91, 0.84, 2]];
const LINKS = [[0, 4], [1, 4], [2, 4], [3, 4], [4, 5], [4, 6], [4, 7]];
const canvas = $("field"), context = canvas.getContext("2d");
let cells = [], lap = null;

/** Постоянный «случайный» знак клетки: при изменении размера окна поле не мигает. */
const noise = (column, row) => { const x = Math.sin(column * 127.1 + row * 311.7) * 43758.5453; return x - Math.floor(x); };

/** Для каждой клетки схемы считаем, когда до неё доходят деньги: 0 у отправителей, 0,5 у счёта, 1 у получателей. */
function build() {
  const { width, height } = canvas.getBoundingClientRect(), scale = devicePixelRatio;
  canvas.width = width * scale;
  canvas.height = height * scale;
  context.setTransform(scale, 0, 0, scale, 0, 0);
  const columns = Math.ceil(width / CELL), rows = Math.ceil(height / CELL), lit = new Map();
  const light = (column, row, turn) => { const key = `${column},${row}`; lit.set(key, Math.min(turn, lit.get(key) ?? 1)); };
  const nodes = NODES.map(([x, y, size]) => [Math.round(x * columns), Math.round(y * rows), size]);
  nodes.forEach(([column, row, size], n) => {
    const turn = n < CENTER ? 0 : n === CENTER ? 0.45 : 0.95;
    for (let x = -size; x <= size; x++) for (let y = -size; y <= size; y++) if (Math.abs(x) + Math.abs(y) < size * 2) light(column + x, row + y, turn);
  });
  for (const [from, to] of LINKS) {
    const [ax, ay] = nodes[from], [bx, by] = nodes[to], steps = Math.max(Math.abs(bx - ax), Math.abs(by - ay));
    for (let n = 0; n <= steps; n++) light(Math.round(ax + (bx - ax) * n / steps), Math.round(ay + (by - ay) * n / steps), (n / steps + (to === CENTER ? 0 : 1)) / 2);
  }
  cells = [];
  for (let column = 0; column < columns; column++) for (let row = 0; row < rows; row++) {
    cells.push({ column, row, turn: lit.get(`${column},${row}`), shade: noise(column, row), sign: noise(row, column) });
  }
}

/** head: докуда дошли деньги, beat: сколько раз поле щёлкнуло. */
function draw(head = 1, beat = 0) {
  const [bg, text, dim] = ["--bg", "--text", "--muted"].map(css);
  context.clearRect(0, 0, canvas.width, canvas.height);
  context.font = `500 13px ${css("--mono")}`;
  context.textAlign = "center";
  context.textBaseline = "middle";
  for (const { column, row, turn, shade, sign } of cells) {
    const on = turn <= head, x = column * CELL, y = row * CELL; // у клеток вне схемы turn нет, и сравнение ложно
    context.globalAlpha = on ? 1 : 0.35 + shade * 0.45;
    if (on) {
      context.fillStyle = text;
      context.fillRect(x, y, CELL, CELL);
    }
    context.fillStyle = on ? bg : dim;
    context.fillText(on || (sign + beat * shade * 0.37) % 1 > 0.7 ? "1" : "0", x + CELL / 2, y + CELL / 2 + 1);
  }
  context.globalAlpha = 1;
}

/** Пока сервер считает, схема собирается заново и заново: сначала сбор, потом раздача. */
export function runField(run) {
  lap?.kill();
  lap = null;
  draw();
  if (!run || isStill()) return;
  const state = { time: 0 };
  let beat = -1;
  lap = window.gsap.to(state, { time: LAP, duration: LAP, ease: "none", repeat: -1, onUpdate() {
    const now = Math.floor(lap.totalTime() / FRAME);
    if (now === beat) return;
    beat = now;
    draw(state.time / LAP * 1.2, beat);
  } });
}

// Размер поля меняет и окно, и сообщение об ошибке под формой
new ResizeObserver(([{ contentRect }]) => {
  if (!contentRect.width) return; // экран скрыт
  build();
  if (!lap) draw();
}).observe(canvas);
document.fonts.load(`500 13px ${css("--mono")}`, "01").then(() => { if (!lap) draw(); }, () => {});
