/** Экран загрузки: степь из линий и три сценки про путь денег. Сбор, вывод, проверка. */
import * as THREE from "../vendor/three.module.min.js";
import { $ } from "./dom.js";
import { loadModels } from "./models.js";
import { isStill } from "./motion.js";
import { ACCENT, BACK, RED, box, drone, mint, pens, strokes, tower } from "./props.js";

const GAP = 18, LASTS = 8, CHECK = 2; // шаг между сценами, секунд на сцену, номер сцены проверки
const FOUND = 7; // пачка, на которой сканер останавливается
const VIEWS = [{ far: 6.6, high: 1.9, look: 1.25 }, { far: 8.2, high: 2.3, look: 1.35 }, { far: 8.9, high: 2.7, look: 1.5 }];
const ease = (t) => t * t * (3 - 2 * t), clamp = (t) => Math.min(1, Math.max(0, t));
const random = (n) => { const x = Math.sin(n * 91.7 + 3.1) * 4375.85; return x - Math.floor(x); };

/** Степь: у ног ровно, вдали холмы. По сетке пробегает цветная волна, когда сцена меняется. */
function steppe() {
  const left = -26, right = GAP * 2 + 26, near = 9, away = -52, points = [];
  const rise = (x, z) => ease(clamp((-z - 7) / 26)) * (2.6 + Math.sin(x * 0.21) * 1.5 + Math.sin(x * 0.09 + z * 0.13) * 2 + Math.sin(x * 0.47 + z * 0.3) * 0.6);
  for (let x = left; x <= right; x++) for (let z = near; z > away; z--) {
    points.push(x, rise(x, z), z, x, rise(x, z - 1), z - 1);
    if (x < right) points.push(x, rise(x, z), z, x + 1, rise(x + 1, z), z);
  }
  const uniforms = { wave: { value: 99 }, center: { value: 0 }, accent: { value: new THREE.Color(ACCENT) } };
  const material = new THREE.ShaderMaterial({
    uniforms, transparent: true, depthWrite: false,
    vertexShader: `varying float far; varying float ring; uniform float center;
      void main() { vec4 eye = modelViewMatrix * vec4(position, 1.0); far = -eye.z; ring = length(position.xz - vec2(center, 0.0)); gl_Position = projectionMatrix * eye; }`,
    fragmentShader: `varying float far; varying float ring; uniform float wave; uniform vec3 accent;
      void main() { float lit = smoothstep(5.0, 0.0, abs(ring - wave)) * smoothstep(46.0, 8.0, wave);
        float haze = far < 24.0 ? 0.13 + 0.12 * smoothstep(6.0, 24.0, far) : 0.25 * exp(-(far - 24.0) * 0.035);
        gl_FragColor = vec4(mix(vec3(0.7, 0.72, 0.9), accent, lit), haze + lit * 0.6); }`,
  });
  return { mesh: strokes(points, material), uniforms };
}

/** Щит команды линиями: контур в два слоя, таблица, найденная строка и отпечаток. */
function emblem() {
  const group = new THREE.Group(), rim = [];
  const edge = [[0, 2.91], [0.9, 2.62], [1.8, 2.3], [2.66, 2.04], [2.7, 1], [2.55, 0], [2.15, -1], [1.35, -2], [0, -2.91]];
  const side = (grow) => edge.map(([x, y]) => [x * grow, y * grow]);
  for (const mirror of [-1, 1]) {
    for (const grow of [1, 0.88]) for (const z of [-0.18, 0.18]) side(grow).forEach(([x, y], n, all) => n && rim.push(all[n - 1][0] * mirror, all[n - 1][1], z, x * mirror, y, z));
    side(1).forEach(([x, y]) => rim.push(x * mirror, y, -0.18, x * mirror, y, 0.18, x * mirror, y, 0.18, x * 0.88 * mirror, y * 0.88, 0.18));
  }
  const grid = [], top = 1.35, step = 0.36, columns = [-1.9, -1.2, -0.5, 0.2, 0.9];
  for (let n = 0; n <= 6; n++) grid.push(columns[0] + Math.max(0, n - 4) * 0.25, top - n * step, 0, 0.9, top - n * step, 0);
  for (const x of columns) grid.push(x, top, 0, x, top - 6 * step + (x < -1.5 ? step * 1.6 : 0), 0);
  const row = [], y = top - 2.5 * step;
  for (let n = 0; n < 9; n++) row.push(-1.9, y + (n / 8 - 0.5) * step * 0.8, 0, 0.9, y + (n / 8 - 0.5) * step * 0.8, 0);
  row.push(0.9, y, 0, 1.6, y, 0);
  const print = [];
  for (let ring = 1; ring < 7; ring++) for (let k = 0; k < 24; k++) {
    if (random(ring * 40 + k) < 0.14) continue;
    for (const at of [k, k + 1]) print.push(1.6 + Math.cos(at / 12 * Math.PI) * ring * 0.075, y + Math.sin(at / 12 * Math.PI) * ring * 0.13, 0);
  }
  group.add(strokes(rim, pens.main), strokes(grid, pens.dim), strokes(row, pens.red), strokes(print, pens.accent));
  return group;
}

/** Уголки прицела вокруг предмета. */
function aim(w, h, d) {
  const points = [], [x, y, z] = [w / 2, h / 2, d / 2], arm = 0.12;
  for (const a of [-1, 1]) for (const b of [-1, 1]) for (const c of [-1, 1]) {
    points.push(a * x, b * y, c * z, a * (x - arm), b * y, c * z, a * x, b * y, c * z, a * x, b * (y - arm), c * z, a * x, b * y, c * z, a * x, b * y, c * (z - arm));
  }
  return strokes(points, new THREE.LineBasicMaterial({ color: ACCENT }));
}

function world(canvas, models) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
  renderer.debug.checkShaderErrors = false; // драйвер Windows пишет в консоль безобидные предупреждения
  renderer.setClearColor(BACK);
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(34, 1, 0.1, 90), money = mint(models.animals), land = steppe();
  scene.add(land.mesh);
  const stand = (n) => {
    const group = new THREE.Group();
    group.position.x = n * GAP;
    scene.add(group);
    return group;
  };
  const put = (group, thing, x, y, z, turn = 0) => {
    thing.position.set(x, y, z);
    thing.rotation.y = turn;
    group.add(thing);
    return thing;
  };
  const towers = [[-5, -19, 1], [GAP - 5, -21, 1.15], [GAP * 2 + 9, -20, 1]].map(([x, z, size]) => {
    const one = put(scene, tower(), x, 0.5, z);
    one.scale.setScalar(size);
    return one;
  });

  // 1. Сбор: люди в степи отправляют деньги, банкноты слетаются в банкомат
  const first = stand(0), machine = put(first, models.cashMachine(), 0.55, 0, -0.35, -2.3), man = put(first, models.person("reach"), -0.42, 0, 0.42, 2.25);
  machine.sign.rotation.y += 0.55; // знак смотрит на зрителя
  const senders = [[-3.3, -6.2], [2.9, -7.4], [3.4, -3.8], [-1.6, -10], [5, -8]].map(([x, z], n) => {
    const sender = put(first, models.person("phone", n * 2.3), x, 0, z, Math.atan2(0.55 - x, -z) + (n % 2 ? 0.35 : -0.3));
    sender.scale.set(n % 2 ? -1 : 1, 0.95 + random(n) * 0.09, 1); // через одного зеркально: иначе видно, что модель одна
    return sender;
  });
  const arriving = Array.from({ length: 10 }, (_, n) => {
    const sender = senders[n % senders.length];
    sender.updateMatrix();
    const from = sender.hand.clone().applyMatrix4(sender.matrix);
    return { note: put(first, money.note(n), 0, 0, 0), from, high: 1.2 + random(n + 9) * 1.4, lap: n / 10, spin: random(n + 70) * 6 };
  });
  const slot = new THREE.Vector3(0.46, 1.13, 0).applyAxisAngle(new THREE.Vector3(0, 1, 0), machine.rotation.y).add(machine.position);

  // 2. Вывод: машина едет по степи, за ней дрон, из дверей вылетают банкноты
  const second = stand(1), car = put(second, models.van(), 0, 0, 0), watcher = put(second, drone(), 0, 3, 0), road = [];
  car.scale.setScalar(0.66);
  for (let x = -14; x < 14; x += 1.2) road.push(x, 0.01, 1.05, x + 0.6, 0.01, 1.05);
  for (const z of [-1.3, 1.9]) road.push(-15, 0.01, z, 15, 0.01, z);
  second.add(strokes(road, pens.dim));
  const leaving = Array.from({ length: 12 }, (_, n) => ({ note: put(second, money.note(n + 1), 0, 0, 0), lap: n / 12, side: random(n + 5) * 2 - 1, up: random(n + 33) }));

  // 3. Проверка: пачки в комнате, прицел обходит их, одна оказывается красной
  const third = stand(CHECK), bundles = [], ring = aim(1.1, 0.46, 0.63);
  third.add(box(9, 4.4, 6.4, [1, 1, 1], pens.ghost).children[1]);
  third.children[0].position.y = 2.2;
  put(third, box(3.9, 0.14, 2.1, [13, 1, 7], pens.dim), 0, 0.07, 0);
  for (let layer = 0; layer < 3; layer++) for (let row = 0; row < 3; row++) for (let column = 0; column < 3; column++) {
    if (layer === 2 && (row + column) % 2) continue;
    const bundle = put(third, money.bundle(bundles.length), (column - 1) * 1.12 + (random(bundles.length) - 0.5) * 0.08, 0.3 + layer * 0.315, (row - 1) * 0.6, (random(bundles.length + 8) - 0.5) * 0.14);
    bundle.home = bundle.position.y;
    bundles.push(bundle);
  }
  // Осматриваем только то, что видно: верх и передний ряд
  const visible = bundles.filter((bundle) => bundle.position.y > 0.85 || bundle.position.z > 0.3), guilty = visible[FOUND % visible.length];
  const badPen = new THREE.LineBasicMaterial({ color: RED }), paper = guilty.top.material.color, white = paper.clone(), red = new THREE.Color(RED), calmPen = guilty.children[1].material;
  third.add(ring);
  const expert = put(third, models.person("tablet"), 2.35, 0, 0.75, -1.0);
  const shield = put(third, emblem(), -0.5, 2.55, -1.7);
  shield.scale.setScalar(0.36);

  const point = new THREE.Vector3(), eye = { x: 0, far: VIEWS[0].far, high: VIEWS[0].high, look: VIEWS[0].look };
  return {
    eye,
    resize(width, height) {
      renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      // Предмет стоит правее середины: слева текст
      if (width > 1100) camera.setViewOffset(width, height, -width * 0.19, -height * 0.02, width, height);
      else camera.clearViewOffset();
      camera.updateProjectionMatrix();
    },
    /** at: время внутри сцены, checking: сервер проверяет файл */
    render({ time, at, wave, center, stage, checking, lean }) {
      money.flutter(time);
      land.uniforms.wave.value = wave;
      land.uniforms.center.value = center;
      for (const one of towers) one.visible = Math.abs(one.position.x - eye.x) < 21; // башня прошлой сцены иначе встаёт за логотипом

      for (const human of [man, ...senders, expert]) human.live(time);
      for (const { note, from, high, lap, spin } of arriving) {
        const way = (time * 0.12 + lap) % 1, t = ease(way);
        point.copy(from).lerp(slot, t);
        point.y += Math.sin(t * Math.PI) * high;
        note.position.copy(point);
        note.rotation.set(Math.sin(time * 1.3 + spin) * 0.6 * (1 - t), -0.32 + spin * (1 - t), Math.cos(time + spin) * 0.5 * (1 - t));
        note.scale.setScalar(Math.min(1, way * 5, (1 - way) * 10));
        note.material.opacity = clamp(way * 8);
      }

      const drive = stage === 1 ? at * 0.75 - 2.6 : 0;
      car.position.x = drive;
      car.hull.position.y = Math.sin(time * 9) * 0.015;
      for (const wheel of car.wheels) wheel.rotation.z = -drive / 0.34;
      watcher.position.set(drive - 0.5 + Math.sin(time * 0.9) * 0.35, 3.15 + Math.sin(time * 1.7) * 0.1, 0.2);
      watcher.rotation.set(Math.sin(time * 1.1) * 0.05, Math.sin(time * 0.4) * 0.3, -0.1);
      for (const rotor of watcher.rotors) rotor.rotation.y = time * 26;
      watcher.beam.material.opacity = 0.26 + Math.sin(time * 5) * 0.12;
      for (const { note, lap, side, up } of leaving) {
        const way = (time * 0.22 + lap) % 1;
        note.position.set(drive - 2.2 - way * 2.6, 1.1 + Math.sin(way * Math.PI) * (0.5 + up) - way * 0.9, side * way * 1.8);
        note.rotation.set(time * 1.5 + lap * 9, lap * 6, way * 5);
        note.material.opacity = clamp(way * 6) * clamp((1 - way) * 3);
      }

      const pace = checking ? 0.32 : 0.5, turn = Math.floor(at / pace), done = !checking && turn >= FOUND, n = done ? FOUND % visible.length : turn % visible.length;
      ring.position.lerp(visible[n].position, 0.2);
      ring.material.color.set(done ? RED : ACCENT);
      ring.scale.setScalar(done ? 1.05 + Math.sin(time * 5) * 0.03 : 1);
      guilty.position.y += (guilty.home + (done ? 0.5 : 0) - guilty.position.y) * 0.08;
      guilty.children[1].material = done ? badPen : calmPen;
      paper.lerp(done ? red : white, 0.12);
      shield.rotation.y = Math.sin(time * 0.6) * 0.5;
      shield.position.y = 2.6 + Math.sin(time * 1.2) * 0.05;

      const follow = stage === 1 ? drive * 0.85 : 0;
      camera.position.set(eye.x + follow + 1 + Math.sin(time * 0.2) * 0.5 + lean.x * 0.5, eye.high - lean.y * 0.3, eye.far);
      camera.lookAt(eye.x + follow, eye.look, 0);
      renderer.render(scene, camera);
    },
  };
}

const canvas = $("scene"), steps = [...document.querySelectorAll("[data-stage]")];
let land = null, frame = 0, was = 0, time = 0, at = 0, stage = 0, checking = false;
let paused = false;
const still = () => isStill() || paused;
const surf = { wave: 0 }, pointer = { x: 0, y: 0 }, lean = { x: 0, y: 0 };

function draw() {
  land?.render({ time, at, wave: surf.wave, center: stage * GAP, stage, checking, lean });
}

function go(next) {
  stage = next;
  at = 0;
  steps.forEach((step, n) => step.setAttribute("aria-current", n === stage));
  if (!land) return;
  const view = { x: stage * GAP, ...VIEWS[stage] };
  if (still()) {
    window.gsap?.killTweensOf([land.eye, surf]);
    Object.assign(land.eye, view);
    surf.wave = 99;
    at = LASTS; // сразу конец сценки: на проверке видно найденную пачку
    for (let n = 0; n < 60; n++) draw();
    return;
  }
  window.gsap.to(land.eye, { ...view, duration: 1.9, ease: "power3.inOut", overwrite: true });
  window.gsap.fromTo(surf, { wave: 0 }, { wave: 46, duration: 2.6, ease: "power1.out", overwrite: true });
}

function tick(now) {
  const passed = Math.min(0.05, (now - was) / 1000);
  was = now;
  time += passed;
  at += passed;
  for (const axis of ["x", "y"]) lean[axis] += (pointer[axis] - lean[axis]) * Math.min(1, passed * 3);
  steps[stage].style.setProperty("--done", checking ? 1 : Math.min(1, at / LASTS));
  if (at > LASTS && !checking) go((stage + 1) % VIEWS.length);
  draw();
  frame = requestAnimationFrame(tick);
}

/** Пока сервер считает, показываем проверку: прицел обходит пачки без остановки. */
export function runScene(busy) {
  if (checking === busy) return;
  checking = busy;
  if (busy) go(CHECK);
}

function play() {
  cancelAnimationFrame(frame);
  if (!still() && canvas.clientWidth) frame = requestAnimationFrame((now) => { was = now; tick(now); });
}

$("pause").addEventListener("click", () => {
  paused = !paused;
  $("pause").setAttribute("aria-pressed", paused);
  play();
});
steps.forEach((step, n) => step.addEventListener("click", () => { if (!checking) go(n); }));
addEventListener("pointermove", ({ clientX, clientY }) => {
  pointer.x = clientX / innerWidth * 2 - 1;
  pointer.y = clientY / innerHeight * 2 - 1;
});

// Ждём модели и шрифт: им подписаны банкноты. Чего-то нет: остаётся тёмный фон, форма работает и так
Promise.all([loadModels(), Promise.all([600, 700].map((weight) => document.fonts.load(`${weight} 40px "Exo 2"`, "0ТҢ"))).catch(() => {})]).then(([models]) => {
  land = world(canvas, models);
  go(stage);
  $("pause").hidden = isStill();
  // Экран скрыт: ширина ноль, и рисовать нечего
  new ResizeObserver(([{ contentRect: { width, height } }]) => {
    cancelAnimationFrame(frame);
    if (!width) return;
    land.resize(width, height);
    draw();
    play();
  }).observe(canvas);
}).catch(() => {
  land = null;
  canvas.hidden = $("steps").hidden = true;
});
