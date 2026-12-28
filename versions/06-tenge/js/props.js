/** Простые предметы для сцены: всё нарисовано линиями, внутри непрозрачная заливка цветом фона. */
import * as THREE from "../vendor/three.module.min.js";

export const BACK = 0x03050e, ACCENT = 0x19d3e6, RED = 0xff3b46;
const line = (color, opacity) => new THREE.LineBasicMaterial({ color, opacity, transparent: true });
export const pens = { main: line(0xc9cdea, 0.8), dim: line(0xaab0d8, 0.32), accent: line(ACCENT, 1), red: line(RED, 1), ghost: line(0xaab0d8, 0.14) };
export const fill = new THREE.MeshBasicMaterial({ color: BACK, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });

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

/** Тело вращения: профиль из пар [радиус, высота]. Из него сделаны дрон и башня. */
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

/** Знак ₸ линиями. */
export function tenge(size, pen) {
  const w = size * 0.5, t = size * 0.13, h = size * 0.5, points = [];
  const outline = (corners) => corners.forEach(([x, y], n) => points.push(x, y, 0, ...corners[(n + 1) % corners.length], 0));
  outline([[-w, h], [w, h], [w, h - t], [-w, h - t]]);
  outline([[-w, h - t * 1.8], [w, h - t * 1.8], [w, h - t * 2.8], [t / 2, h - t * 2.8], [t / 2, -h], [-t / 2, -h], [-t / 2, h - t * 2.8], [-w, h - t * 2.8]]);
  return strokes(points, pen);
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

const PAPER = "#050B1A";

/** Завиток бараньего рога: из пары таких сложен казахский орнамент. */
function horns(pen, x, y, size, turn = 0) {
  pen.save();
  pen.translate(x, y);
  pen.rotate(turn);
  for (const side of [-1, 1]) {
    pen.beginPath();
    pen.moveTo(0, size);
    for (let k = 0; k <= 30; k++) {
      const angle = k / 30 * Math.PI * 2.1, r = size * (0.62 - k * 0.017);
      pen.lineTo(side * (size * 0.62 - Math.cos(angle) * r), -Math.sin(angle) * r);
    }
    pen.stroke();
  }
  pen.restore();
}

/**
 * Рисунок банкноты линиями по мотивам серии с животными: зверь, круг с орнаментом, номинал, сумма прописью.
 * Точной копии нет намеренно: без подписи, названия банка и защитных знаков, с пометкой «ҮЛГІ», образец.
 */
function noteTexture({ value, words, color, animal }) {
  const canvas = Object.assign(document.createElement("canvas"), { width: 1024, height: 512 }), pen = canvas.getContext("2d");
  const tint = (alpha) => { pen.globalAlpha = alpha; };
  pen.fillStyle = PAPER;
  pen.fillRect(0, 0, 1024, 512);
  pen.strokeStyle = pen.fillStyle = color;
  pen.lineJoin = pen.lineCap = "round";
  tint(0.07);
  pen.fillRect(0, 0, 1024, 512);
  tint(1);
  pen.lineWidth = 7;
  pen.strokeRect(8, 8, 1008, 496);

  // Волны слева: поле, где на бумаге пейзаж
  pen.lineWidth = 3;
  for (let n = 0; n < 7; n++) {
    tint(0.6 - n * 0.06);
    pen.beginPath();
    pen.moveTo(40 + n * 15, 372);
    pen.bezierCurveTo(-10 + n * 22, 60 + n * 18, 170 + n * 10, 28 + n * 16, 520, 40 + n * 20);
    pen.stroke();
  }
  tint(0.4);
  for (let n = 0; n < 6; n++) {
    pen.beginPath();
    for (let x = 130 - n * 6; x <= 560; x += 10) pen.lineTo(x, 236 + n * 24 + Math.sin(x / 46 + n) * 9);
    pen.stroke();
  }

  // Круг с орнаментом: витой ободок, внутри рога
  const [cx, cy] = [716, 196];
  tint(1);
  pen.fillStyle = PAPER;
  pen.beginPath();
  pen.arc(cx, cy, 180, 0, Math.PI * 2);
  pen.fill();
  pen.lineWidth = 4;
  tint(0.75);
  for (const r of [180, 152]) {
    pen.beginPath();
    pen.arc(cx, cy, r, 0, Math.PI * 2);
    pen.stroke();
  }
  for (let k = 0; k < 56; k++) {
    const [a, b] = [k / 28 * Math.PI, k / 28 * Math.PI + 0.1];
    pen.beginPath();
    pen.moveTo(cx + Math.cos(a) * 156, cy + Math.sin(a) * 156);
    pen.lineTo(cx + Math.cos(b) * 176, cy + Math.sin(b) * 176);
    pen.stroke();
  }
  tint(0.5);
  for (let k = 0; k < 8; k++) horns(pen, cx + Math.cos(k / 4 * Math.PI) * 106, cy + Math.sin(k / 4 * Math.PI) * 106, 34, k / 4 * Math.PI + Math.PI / 2);

  // Зверь поверх круга
  const size = 0.7, trace = (points, from) => {
    pen.beginPath();
    for (let k = from; k < points.length; k += 2) pen.lineTo(440 + points[k] * size, 18 + points[k + 1] * size);
  };
  animal.edge.forEach((points, n) => {
    trace(points, 0);
    pen.closePath();
    if (!n) {
      tint(1);
      pen.fillStyle = PAPER;
      pen.fill();
      tint(0.13);
      pen.fillStyle = color;
      pen.fill();
    }
    tint(1);
    pen.lineWidth = 6;
    pen.stroke();
  });
  tint(0.8);
  pen.lineWidth = 3;
  for (const points of animal.inner) {
    trace(points, 1);
    if (points[0]) pen.closePath();
    pen.stroke();
  }

  // Номинал и лента с суммой прописью
  tint(1);
  pen.textBaseline = "middle";
  pen.font = '600 122px "Exo 2", sans-serif';
  const wide = pen.measureText(value).width, left = 34 + wide + 22, room = 990 - left;
  pen.fillStyle = PAPER;
  pen.fillRect(20, 388, 984, 108);
  pen.fillStyle = color;
  pen.fillText(value, 34, 440);
  pen.lineWidth = 4;
  pen.strokeRect(left, 398, room, 84);
  tint(0.45);
  pen.lineWidth = 3;
  for (let x = left + 20; x < 980; x += 40) {
    horns(pen, x, 408, 11);
    horns(pen, x, 472, 11, Math.PI);
  }
  tint(1);
  let letter = 50;
  do pen.font = `700 ${letter}px "Exo 2", sans-serif`; while (pen.measureText(words).width > room - 28 && letter-- > 20);
  const long = pen.measureText(words).width, start = left + (room - long) / 2;
  pen.fillStyle = PAPER;
  pen.fillRect(start - 8, 418, long + 16, 46);
  pen.fillStyle = color;
  pen.fillText(words, start, 442);
  pen.font = '600 46px "Exo 2", sans-serif';
  pen.fillText("ҮЛГІ", 66, 66);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

/** Банкноты: три номинала и несколько изгибов на всех, чтобы не считать каждую отдельно. Красной купюры нет: красный значит риск. */
export function mint(animals) {
  const papers = [
    { value: "20000", words: "ЖИЫРМА МЫҢ ТЕҢГЕ", color: "#19D3E6", animal: animals.horse },
    { value: "10000", words: "ОН МЫҢ ТЕҢГЕ", color: "#B9A2FF", animal: animals.leopard },
    { value: "1000", words: "БІР МЫҢ ТЕҢГЕ", color: "#D5D8F0", animal: animals.dogs },
  ].map((look) => new THREE.MeshBasicMaterial({ map: noteTexture(look), side: THREE.DoubleSide, transparent: true }));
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
