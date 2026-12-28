/** Чертёжные предметы для сцены: всё нарисовано линиями, внутри непрозрачная заливка цветом фона. */
import * as THREE from "../vendor/three.module.min.js";

export const BACK = 0x03050e, ACCENT = 0x19d3e6, RED = 0xff3b46;
const line = (color, opacity) => new THREE.LineBasicMaterial({ color, opacity, transparent: true });
export const pens = { main: line(0xc9cdea, 0.8), dim: line(0xaab0d8, 0.32), accent: line(ACCENT, 1), red: line(RED, 1), ghost: line(0xaab0d8, 0.14) };
const fill = new THREE.MeshBasicMaterial({ color: BACK, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });

export function strokes(points, pen) {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(points, 3));
  return new THREE.LineSegments(geometry, pen);
}

function solid(geometry, points, pen) {
  const group = new THREE.Group();
  group.add(new THREE.Mesh(geometry, fill), strokes(points, pen));
  return group;
}

/** Ящик с сеткой nx × ny × nz на гранях, без диагоналей. */
export function box(w, h, d, [nx, ny, nz] = [1, 1, 1], pen = pens.main) {
  const points = [], half = [w / 2, h / 2, d / 2], count = [nx, ny, nz];
  for (let axis = 0; axis < 3; axis++) {
    const [a, b] = [(axis + 1) % 3, (axis + 2) % 3];
    for (const side of [-1, 1]) for (const [along, across] of [[a, b], [b, a]]) {
      for (let n = 0; n <= count[along]; n++) for (const end of [-1, 1]) {
        const point = [0, 0, 0];
        point[axis] = half[axis] * side;
        point[along] = half[along] * (n / count[along] * 2 - 1);
        point[across] = half[across] * end;
        points.push(...point);
      }
    }
  }
  return solid(new THREE.BoxGeometry(w, h, d), points, pen);
}

/** Тело вращения: профиль из пар [радиус, высота]. Из него сделаны колёса, люди, башня. */
export function turned(profile, around = 12, pen = pens.main, flat = 1) {
  const points = [], at = ([r, y], k) => [Math.cos(k / around * Math.PI * 2) * r, y, Math.sin(k / around * Math.PI * 2) * r * flat];
  profile.forEach((ring, n) => {
    for (let k = 0; k < around; k++) {
      if (ring[0] > 0) points.push(...at(ring, k), ...at(ring, k + 1));
      if (n) points.push(...at(profile[n - 1], k), ...at(ring, k));
    }
  });
  const geometry = new THREE.LatheGeometry(profile.map(([r, y]) => new THREE.Vector2(r, y)), around);
  geometry.rotateY(Math.PI / 2);
  geometry.scale(1, 1, flat);
  return solid(geometry, points, pen);
}

const place = (thing, x, y, z, turn = [0, 0, 0]) => {
  thing.position.set(x, y, z);
  thing.rotation.set(...turn);
  return thing;
};
const ball = (r, pen) => turned(Array.from({ length: 7 }, (_, n) => [Math.sin(n / 6 * Math.PI) * r, -Math.cos(n / 6 * Math.PI) * r]), 12, pen);

/** Человек. Руку можно поднимать: arm. tool: что в руке, телефон или планшет. hood: капюшон. */
export function person({ tool = [0.09, 0.17], hood = false } = {}) {
  const group = new THREE.Group(), leg = [[0.055, 0], [0.065, 0.12], [0.075, 0.42], [0.1, 0.8]];
  group.add(place(turned(leg, 8), -0.11, 0, 0), place(turned(leg, 8), 0.11, 0, 0));
  group.add(place(box(0.13, 0.07, 0.27, [2, 1, 3]), -0.11, 0.035, 0.05), place(box(0.13, 0.07, 0.27, [2, 1, 3]), 0.11, 0.035, 0.05));
  group.add(place(turned([[0.18, 0], [0.19, 0.14], [0.2, 0.32], [0.235, 0.5], [0.2, 0.59], [0.07, 0.64], [0.06, 0.7]], 14, pens.main, 0.62), 0, 0.78, 0));
  group.add(place(ball(0.13), 0, 1.57, 0.02));
  if (hood) group.add(place(turned([[0.13, 0], [0.165, 0.06], [0.178, 0.14], [0.17, 0.22], [0.13, 0.29], [0.07, 0.335], [0, 0.35]], 14), 0, 1.42, -0.035));
  const sleeve = [[0.05, 0], [0.06, 0.26], [0.075, 0.54]];
  group.add(place(turned(sleeve, 8), -0.29, 0.82, 0, [0, 0, -0.08]));
  const arm = place(new THREE.Group(), 0.27, 1.34, 0);
  arm.add(place(turned(sleeve, 8), 0, -0.54, 0), place(box(tool[0], 0.02, tool[1], [2, 1, 3], pens.accent), -0.02, -0.6, 0.05));
  group.add(arm);
  group.arm = arm;
  return group;
}

export function cashMachine() {
  const group = new THREE.Group();
  group.add(place(box(1.15, 1.05, 0.9, [6, 5, 4]), 0, 0.525, 0), place(box(1.15, 1.0, 0.55, [6, 5, 3]), 0, 1.55, -0.175), place(box(1.3, 0.34, 0.95, [7, 1, 4]), 0, 2.22, 0));
  group.add(place(box(0.7, 0.46, 0.04, [7, 4, 1], pens.accent), -0.1, 1.55, 0.12, [-0.12, 0, 0]));
  group.add(place(box(0.42, 0.03, 0.28, [4, 1, 3]), -0.2, 1.08, 0.26, [0.18, 0, 0]));
  group.add(place(box(0.62, 0.07, 0.08, [6, 1, 1], pens.accent), 0, 0.8, 0.47));
  group.add(place(tenge(0.24, pens.accent), 0, 2.22, 0.49));
  return group;
}

/** Знак ₸ линиями. */
export function tenge(size, pen) {
  const w = size * 0.5, t = size * 0.13, h = size * 0.5, points = [];
  const outline = (corners) => corners.forEach(([x, y], n) => points.push(x, y, 0, ...corners[(n + 1) % corners.length], 0));
  outline([[-w, h], [w, h], [w, h - t], [-w, h - t]]);
  outline([[-w, h - t * 1.8], [w, h - t * 1.8], [w, h - t * 2.8], [t / 2, h - t * 2.8], [t / 2, -h], [-t / 2, -h], [-t / 2, h - t * 2.8], [-w, h - t * 2.8]]);
  return strokes(points, pen);
}

export function van() {
  const group = new THREE.Group(), body = new THREE.Group();
  body.add(place(box(2.5, 1.35, 1.35, [10, 5, 5]), -0.35, 1.13, 0), place(box(0.95, 0.72, 1.3, [4, 3, 5]), 1.37, 0.82, 0));
  // Кабина со скошенным стеклом
  const glass = [[0.9, 1.18], [1.38, 1.18], [0.9, 1.74]], side = 0.64, points = [];
  for (const z of [-side, side]) glass.forEach(([x, y], n) => points.push(x, y, z, ...glass[(n + 1) % 3], z));
  for (let n = 0; n <= 5; n++) points.push(1.38, 1.18, -side + n * side * 0.4, 0.9, 1.74, -side + n * side * 0.4);
  body.add(strokes(points, pens.accent));
  body.add(place(box(0.05, 0.16, 0.26, [1, 2, 3], pens.accent), 1.86, 0.82, 0.42), place(box(0.05, 0.16, 0.26, [1, 2, 3], pens.accent), 1.86, 0.82, -0.42));
  body.add(place(tenge(0.62, pens.accent), -0.45, 1.16, 0.69), place(box(0.5, 0.14, 0.7, [3, 1, 4], pens.dim), -0.3, 1.88, 0));
  group.add(body);
  group.wheels = [[-1.05, 0.68], [-1.05, -0.68], [1.25, 0.68], [1.25, -0.68]].map(([x, z]) => {
    const wheel = place(new THREE.Group(), x, 0.4, z), tyre = turned([[0.17, -0.12], [0.36, -0.12], [0.4, -0.07], [0.4, 0.07], [0.36, 0.12], [0.17, 0.12], [0, 0.13]], 18);
    tyre.rotation.x = Math.PI / 2 * Math.sign(z);
    wheel.add(tyre);
    group.add(wheel);
    return wheel;
  });
  group.body = body;
  return group;
}

export function drone() {
  const group = new THREE.Group();
  group.rotors = [];
  group.add(turned([[0, -0.1], [0.16, -0.08], [0.24, 0], [0.18, 0.08], [0, 0.11]], 12), place(ball(0.09, pens.accent), 0, -0.15, 0.08));
  for (const [x, z] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) {
    group.add(place(box(0.55, 0.035, 0.05, [4, 1, 1]), x * 0.27, 0.02, z * 0.27, [0, -x * z * Math.PI / 4, 0]));
    group.add(place(turned([[0.045, 0], [0.045, 0.1], [0, 0.1]], 8), x * 0.46, 0, z * 0.46));
    const rotor = place(new THREE.Group(), x * 0.46, 0.13, z * 0.46), ring = [];
    for (let k = 0; k < 24; k++) for (const n of [k, k + 1]) ring.push(Math.cos(n / 12 * Math.PI) * 0.27, 0, Math.sin(n / 12 * Math.PI) * 0.27);
    group.add(place(strokes(ring, pens.dim), x * 0.46, 0.13, z * 0.46));
    rotor.add(strokes([-0.26, 0, -0.025, 0.26, 0, 0.025, -0.26, 0, 0.025, 0.26, 0, -0.025], pens.main));
    group.add(rotor);
    group.rotors.push(rotor);
  }
  const cone = [];
  for (let k = 0; k < 16; k++) {
    const [x, z] = [Math.cos(k / 8 * Math.PI), Math.sin(k / 8 * Math.PI)], [u, v] = [Math.cos((k + 1) / 8 * Math.PI), Math.sin((k + 1) / 8 * Math.PI)];
    cone.push(0, -0.2, 0.08, x * 0.9, -1.75, z * 0.9, x * 0.9, -1.75, z * 0.9, u * 0.9, -1.75, v * 0.9, x * 0.45, -0.98, z * 0.45, u * 0.45, -0.98, v * 0.45);
  }
  group.beam = strokes(cone, new THREE.LineBasicMaterial({ color: ACCENT, opacity: 0.4, transparent: true }));
  group.add(group.beam);
  return group;
}

/** Байтерек: решётчатый ствол, крона и шар. */
export function tower() {
  const group = new THREE.Group(), points = [];
  for (let k = 0; k < 12; k++) {
    const angle = k / 6 * Math.PI, next = angle + Math.PI / 6;
    for (let n = 0; n < 8; n++) {
      const r = (y) => 0.16 + (y - 3) ** 2 * 0.035, y0 = n * 0.62, y1 = y0 + 0.62;
      for (const [a, b] of [[angle, next], [next, angle]]) points.push(Math.cos(a) * r(y0), y0, Math.sin(a) * r(y0), Math.cos(b) * r(y1), y1, Math.sin(b) * r(y1));
    }
    points.push(Math.cos(angle) * 0.3, 4.96, Math.sin(angle) * 0.3, Math.cos(angle) * 0.95, 6.5, Math.sin(angle) * 0.95);
  }
  const globe = ball(0.62, pens.accent);
  globe.position.y = 5.95;
  group.add(strokes(points, pens.dim), globe);
  return group;
}

/** Рисунок банкноты: свой, в духе тенге. Точной копии настоящей купюры нет, стоит пометка «ҮЛГІ», образец. */
function noteTexture(value, color) {
  const canvas = Object.assign(document.createElement("canvas"), { width: 1024, height: 512 }), pen = canvas.getContext("2d");
  pen.fillStyle = "#050B1A";
  pen.fillRect(0, 0, 1024, 512);
  pen.strokeStyle = pen.fillStyle = color;
  pen.lineWidth = 5;
  pen.strokeRect(10, 10, 1004, 492);
  pen.lineWidth = 2;
  pen.strokeRect(24, 24, 976, 464);
  // Гильош: сетка волн, как на защитном фоне
  pen.globalAlpha = 0.4;
  for (let n = 0; n < 15; n++) {
    pen.beginPath();
    for (let x = 30; x <= 994; x += 6) pen.lineTo(x, 256 + Math.sin(x / 58 + n * 0.42) * (30 + n * 11) * Math.cos(x / 310));
    pen.stroke();
  }
  pen.globalAlpha = 1;
  // Рога барана вдоль краёв: казахский орнамент
  pen.lineWidth = 4;
  for (const y of [58, 454]) for (let x = 70; x < 980; x += 64) {
    const up = y < 256 ? 1 : -1;
    for (const side of [-1, 1]) {
      pen.beginPath();
      for (let k = 0; k <= 26; k++) {
        const angle = k / 26 * Math.PI * 1.7, r = 14 - k * 0.38;
        pen.lineTo(x + side * (14 - Math.cos(angle) * r), y + up * (Math.sin(angle) * r - 4));
      }
      pen.stroke();
    }
  }
  // Байтерек в круге лучей
  pen.fillStyle = "#050B1A";
  pen.beginPath();
  pen.arc(250, 256, 142, 0, Math.PI * 2);
  pen.fill();
  pen.stroke();
  for (let k = 0; k < 40; k++) {
    const angle = k / 20 * Math.PI;
    pen.beginPath();
    pen.moveTo(250 + Math.cos(angle) * 122, 256 + Math.sin(angle) * 122);
    pen.lineTo(250 + Math.cos(angle) * 138, 256 + Math.sin(angle) * 138);
    pen.stroke();
  }
  for (let n = -3; n <= 3; n++) {
    pen.beginPath();
    pen.moveTo(250 + n * 13, 372);
    pen.quadraticCurveTo(250 + n * 3, 280, 250 + n * 5, 232);
    pen.lineTo(250 + n * 19, 158);
    pen.stroke();
  }
  pen.beginPath();
  pen.arc(250, 182, 32, 0, Math.PI * 2);
  pen.fill();
  pen.stroke();
  pen.fillStyle = color;
  pen.textBaseline = "middle";
  pen.fillStyle = "#050B1A";
  pen.fillRect(424, 150, 540, 212);
  pen.fillStyle = color;
  pen.font = '500 132px "Jura", sans-serif';
  pen.fillText(value, 440, 222);
  pen.font = '600 52px "Jura", sans-serif';
  pen.fillText("ТЕҢГЕ", 446, 324);
  pen.textAlign = "right";
  pen.fillText("ҮЛГІ", 952, 324);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

/** Банкноты: три номинала и несколько изгибов на всех, чтобы не считать каждую отдельно. */
export function mint() {
  const papers = [["20 000", "#19D3E6"], ["10 000", "#C9CDEA"], ["5 000", "#7FE3EF"]].map(([value, color]) =>
    new THREE.MeshBasicMaterial({ map: noteTexture(value, color), side: THREE.DoubleSide, transparent: true }));
  const shapes = [0, 1, 2, 3].map(() => new THREE.PlaneGeometry(0.62, 0.31, 10, 3));
  return {
    papers,
    note: (n) => new THREE.Mesh(shapes[n % shapes.length], papers[n % papers.length].clone()),
    flutter(time) {
      shapes.forEach((shape, n) => {
        const at = shape.attributes.position;
        for (let k = 0; k < at.count; k++) at.setZ(k, Math.sin(at.getX(k) * 7 + time * 6 + n * 1.7) * 0.035 + Math.sin(at.getY(k) * 6 + time * 4) * 0.015);
        at.needsUpdate = true;
      });
    },
    /** Пачка: стопка с рисунком сверху и бандеролью. */
    bundle(n) {
      const group = box(0.94, 0.3, 0.47, [1, 7, 1], pens.main), top = new THREE.Mesh(new THREE.PlaneGeometry(0.94, 0.47), papers[n % papers.length].clone());
      top.rotation.x = -Math.PI / 2;
      top.position.y = 0.153;
      const band = box(0.16, 0.31, 0.485, [2, 1, 1], new THREE.LineBasicMaterial({ color: ACCENT }));
      group.add(top, band);
      group.top = top;
      return group;
    },
  };
}
