/** Экран загрузки: монеты связаны, как счета. Слева отправители, справа получатели, в центре щит проверяет деньги. */
import { $, css } from "./dom.js";
import { isStill } from "./motion.js";

const CENTER = 4;
// Место в пространстве, радиус и начальный поворот. Середина: щит, а если 3D недоступно, большая монета
const COINS = [
  { x: -2.5, y: -1.25, z: 0.5, r: 0.26, turn: 0.4 }, { x: -2.9, y: -0.2, z: -0.5, r: 0.2, turn: 1.3 },
  { x: -2.45, y: 0.85, z: 0.7, r: 0.3, turn: 2.2 }, { x: -1.5, y: 1.7, z: -0.4, r: 0.22, turn: 0.9 },
  { x: 0, y: 0, z: 0, r: 1.12, turn: 0.55 },
  { x: 1.6, y: -1.5, z: -0.5, r: 0.4, turn: 2.6 }, { x: 2, y: 0.1, z: 0.6, r: 0.46, turn: 0.2 }, { x: 1.6, y: 1.5, z: 0.1, r: 0.34, turn: 1.7 },
];
const LINKS = COINS.flatMap((_, n) => (n < CENTER ? [[n, CENTER]] : n > CENTER ? [[CENTER, n]] : []));
const CHROME = [[0, "#141B26"], [0.12, "#8E9CB0"], [0.22, "#F6FAFF"], [0.36, "#5C6B80"], [0.5, "#1D2735"], [0.62, "#AEBBCB"], [0.74, "#FFFFFF"], [0.86, "#67778D"], [1, "#0F1620"]];
const FONT = css("--sans"), ACCENT = css("--accent");
const canvas = $("scene"), context = canvas.getContext("2d");
const shieldCanvas = $("shield");
let shield = null, shieldFailed = false, passed = 0, pointer = { x: 0, y: 0 }, lean = { x: 0, y: 0 };
let size = { width: 0, height: 0 }, frame = 0, was = 0, time = 0, speed = 1, wanted = 1;

function metal(x0, y0, x1, y1, shift = 0) {
  const paint = context.createLinearGradient(x0, y0, x1, y1);
  for (const [at, color] of CHROME) paint.addColorStop(Math.min(1, Math.max(0, at + shift)), color);
  return paint;
}

/** Поворот вокруг вертикали и небольшой наклон к зрителю. */
function spin({ x, y, z }, angle) {
  const right = x * Math.cos(angle) + z * Math.sin(angle), deep = z * Math.cos(angle) - x * Math.sin(angle), tilt = 0.2;
  return { x: right, y: y * Math.cos(tilt) - deep * Math.sin(tilt), z: deep * Math.cos(tilt) + y * Math.sin(tilt) };
}

/** Монета: ребро и лицевая сторона. Ось u смотрит туда, куда монета повёрнута, ось v поперёк неё. */
function drawCoin({ x, y, r, normal }) {
  const flat = Math.max(0.06, Math.abs(normal.z)), lean = Math.hypot(normal.x, normal.y), side = normal.z < 0 ? 1 : -1;
  const angle = Math.atan2(normal.y * side, normal.x * side), depth = r * 0.24 * lean, shine = normal.x * 0.22;
  context.save();
  context.translate(x, y);
  context.rotate(angle);
  context.beginPath();
  context.ellipse(-depth, 0, r * flat, r, 0, Math.PI / 2, Math.PI * 1.5);
  context.lineTo(0, -r);
  context.ellipse(0, 0, r * flat, r, 0, -Math.PI / 2, Math.PI / 2, true);
  context.closePath();
  context.fillStyle = metal(0, -r, 0, r, shine);
  context.fill();

  context.beginPath();
  context.ellipse(0, 0, r * flat, r, 0, 0, Math.PI * 2);
  context.fillStyle = metal(-r * flat, -r, r * flat, r, -shine);
  context.fill();
  context.scale(flat, 1); // дальше рисуем на самой монете: круг и знак сожмутся вместе с ней
  context.beginPath();
  context.arc(0, 0, r * 0.8, 0, Math.PI * 2);
  context.fillStyle = "rgb(6 14 28 / 0.42)";
  context.fill();
  context.lineWidth = Math.max(1, r * 0.03);
  context.strokeStyle = "rgb(255 255 255 / 0.7)";
  context.stroke();
  context.rotate(-angle);
  context.font = `600 ${r * 1.05}px ${FONT}`;
  context.textAlign = "center";
  context.textBaseline = "middle";
  context.fillStyle = "rgb(4 10 20 / 0.7)";
  context.fillText("₸", r * 0.03, r * 0.1);
  context.fillStyle = metal(-r * 0.4, -r * 0.5, r * 0.4, r * 0.5, shine);
  context.fillText("₸", 0, r * 0.06);
  context.restore();
}

const unitOf = ({ width, height }) => Math.min(width * 0.115, height * 0.185);
const shieldSide = () => Math.round(unitOf(size) * 3.9);

function draw() {
  const { width, height } = size, unit = unitOf(size);
  const middle = { x: width * (width > 1100 ? 0.69 : 0.5), y: height * 0.47 }, sway = 0.12 + Math.sin(time * 0.35) * 0.42;
  const coins = COINS.map((coin) => {
    const place = spin(coin, sway), near = 7 / (7 + place.z), face = coin.turn + time * 0.45;
    return { ...place, x: middle.x + place.x * unit * near, y: middle.y + place.y * unit * near, r: coin.r * unit * near,
      normal: spin({ x: Math.sin(face) * 0.92, y: 0.16, z: -Math.cos(face) * 0.92 }, sway * 0.5) };
  });
  context.clearRect(0, 0, width, height);
  context.lineWidth = 1;

  // Чертёжные линии через весь экран и рамки слежения вокруг монет
  context.setLineDash([2, 5]);
  context.strokeStyle = "rgb(243 243 243 / 0.2)";
  context.beginPath();
  for (const { x, y } of [coins[CENTER], coins[6]]) {
    context.moveTo(x, 0);
    context.lineTo(x, height);
    context.moveTo(width * 0.5, y);
    context.lineTo(width, y);
  }
  context.stroke();
  context.setLineDash([3, 4]);
  context.strokeStyle = "rgb(243 243 243 / 0.6)";
  context.lineDashOffset = -time * 14;
  for (const [from, to] of LINKS) {
    context.beginPath();
    context.moveTo(coins[from].x, coins[from].y);
    context.lineTo(coins[to].x, coins[to].y);
    context.stroke();
  }
  context.setLineDash([]);
  for (const coin of [...coins].sort((a, b) => b.z - a.z)) if (coin !== coins[CENTER] || shieldFailed) drawCoin(coin);

  // Деньги: светлые квадраты бегут по связям, сначала к счёту, потом от него
  context.fillStyle = "#FFFFFF";
  LINKS.forEach(([from, to], n) => {
    const lap = (time * 0.22 + n * 0.07) % 1, way = to === CENTER ? lap * 2 : lap * 2 - 1;
    if (way < 0 || way > 1) return;
    const a = coins[from], b = coins[to];
    context.fillRect(a.x + (b.x - a.x) * way - 3, a.y + (b.y - a.y) * way - 3, 6, 6);
  });
  for (const coin of coins) {
    const { x, y, r } = coin, [wide, high] = coin === coins[CENTER] && !shieldFailed ? [unit * 1.5, unit * 1.66] : [r * 1.22, r * 1.22];
    context.strokeStyle = "rgb(243 243 243 / 0.5)";
    context.strokeRect(Math.round(x - wide) + 0.5, Math.round(y - high) + 0.5, Math.round(wide * 2), Math.round(high * 2));
    context.fillStyle = ACCENT;
    context.fillRect(Math.round(x - wide) - 2, Math.round(y - high) - 2, 5, 5);
  }
  if (!shield) return;
  for (const axis of ["x", "y"]) lean[axis] += (pointer[axis] - lean[axis]) * Math.min(1, passed * 4);
  const side = shieldSide(), turn = isStill() ? -0.32 : -0.12 + Math.sin(time * 0.35) * 0.4 + lean.x * 0.22;
  shieldCanvas.style.transform = `translate(${coins[CENTER].x - side / 2}px, ${coins[CENTER].y - side / 2}px)`;
  shield.render({ time, passed, turn, tilt: 0.04 + lean.y * 0.12, busy: wanted > 1 });
}

function tick(now) {
  passed = Math.min(0.05, (now - was) / 1000);
  was = now;
  speed += (wanted - speed) * Math.min(1, passed * 3);
  time += passed * speed;
  draw();
  frame = requestAnimationFrame(tick);
}

/** Пока сервер считает, деньги бегут быстрее. */
export function runScene(busy) {
  wanted = busy ? 5 : 1;
}

function fitShield() {
  if (!shield) return;
  shieldCanvas.style.width = shieldCanvas.style.height = `${shieldSide()}px`;
  shield.resize(shieldSide());
}

// 3D грузим отдельно: форма работает и без него. Не вышло (нет WebGL, старый браузер): в центре останется монета
import("./shield.js").then(({ createShield }) => {
  shield = createShield(shieldCanvas);
  if (!size.width) return;
  fitShield();
  draw();
}).catch(() => {
  shield = null;
  shieldFailed = true;
  shieldCanvas.hidden = true;
  if (size.width) draw();
});
addEventListener("pointermove", ({ clientX, clientY }) => {
  pointer = { x: clientX / innerWidth * 2 - 1, y: clientY / innerHeight * 2 - 1 };
});

// Экран скрыт: ширина ноль, и рисовать нечего
new ResizeObserver(([{ contentRect: { width, height } }]) => {
  cancelAnimationFrame(frame);
  if (!width) return;
  size = { width, height };
  canvas.width = width * devicePixelRatio;
  canvas.height = height * devicePixelRatio;
  context.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
  fitShield();
  draw();
  if (isStill()) document.fonts.load(`600 20px ${FONT}`, "₸").then(draw, () => {});
  else frame = requestAnimationFrame((now) => { was = now; tick(now); });
}).observe(canvas);
