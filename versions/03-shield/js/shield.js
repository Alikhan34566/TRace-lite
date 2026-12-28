/** Щит TRACE Lite в объёме: стальная рама, чёрное стекло, таблица переводов, луч сканера и отпечаток. */
import * as THREE from "../vendor/three.module.min.js";

// Все размеры в точках исходного рисунка, начало координат в центре щита; сотая доля точки — единица сцены
const UNIT = 0.01, RED = 0xff1420;
const COLUMNS = [-212, -139, -64, 13, 89], ROWS = [143, 98, 63, 28, -6, -41, -75, -112, -149];
const FOUND = 3; // подозрительная строка
const CORE = { x: 157, y: 11 }; // середина отпечатка, туда приходит луч

/** Контур щита: вершина, плечо, низ. Внутренний край рамы — тот же контур с другими точками. */
function outline(Type, { top, shoulder: [sx, sy], bottom }) {
  const path = new Type();
  path.moveTo(0, top);
  path.quadraticCurveTo(sx * 0.5, (top + sy) / 2 - 9, sx, sy);
  path.bezierCurveTo(sx * 1.045, sy - 220, sx * 0.72, bottom + 118, 0, bottom);
  path.bezierCurveTo(-sx * 0.72, bottom + 118, -sx * 1.045, sy - 220, -sx, sy);
  path.quadraticCurveTo(-sx * 0.5, (top + sy) / 2 - 9, 0, top);
  return path;
}
const OUTER = { top: 291, shoulder: [266, 204], bottom: -291 }, INNER = { top: 257, shoulder: [238, 183], bottom: -256 };

/** Правая половина контура сверху вниз. Последнюю точку отбрасываем: в ней контур вернулся к вершине. */
const half = (line, steps) => outline(THREE.Path, line).getPoints(steps).filter(({ x }) => x >= 0).slice(0, -1);
/** Докуда стекло доходит вбок на этой высоте: таблица слева внизу срезана краем щита. */
const edge = half(INNER, 60);
function reach(y) {
  for (let n = 1; n < edge.length; n++) {
    const [a, b] = [edge[n - 1], edge[n]];
    if (a.y >= y && b.y <= y) return a.x + (b.x - a.x) * (a.y - y || 0) / (a.y - b.y || 1);
  }
  return 0;
}

/** Студийный свет: в хроме видно не лампы, а их отражения. */
function studio(renderer) {
  const room = new THREE.Scene(), box = new THREE.BoxGeometry(1, 1, 1);
  const lamp = (color, power, [x, y, z], [w, h, d]) => {
    const mesh = new THREE.Mesh(box, new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(power) }));
    mesh.position.set(x, y, z);
    mesh.scale.set(w, h, d);
    room.add(mesh);
  };
  const walls = new THREE.Mesh(new THREE.BoxGeometry(30, 30, 30), new THREE.MeshBasicMaterial({ color: 0x0a0d12, side: THREE.BackSide }));
  room.add(walls);
  // Много узких полос вместо одной большой лампы: плоская грань отражает одну точку и иначе выгорала бы целиком
  lamp(0xffffff, 6, [0, 13, 3], [16, 0.5, 3]);
  lamp(0xe8f0ff, 1.5, [0, 8, 13], [22, 5, 0.5]);
  lamp(0xffffff, 0.6, [0, 0, 14.5], [26, 7, 0.5]);
  lamp(0xffffff, 0.35, [0, -8, 14], [22, 5, 0.5]);
  for (const [x, z, power] of [[-14, 9, 1.6], [-14, 4, 4], [-14, -2, 1.2], [14, 9, 1.2], [14, 5, 3], [14, 0, 1]]) lamp(0xf2f6ff, power, [x, 2, z], [0.5, 13, 1.4]);
  lamp(0x3a6bb0, 0.5, [0, -14, 2], [18, 0.5, 8]);
  const maker = new THREE.PMREMGenerator(renderer), { texture } = maker.fromScene(room, 0.025);
  maker.dispose();
  return texture;
}

/** Картинка из холста: шлифовка металла и мягкие пятна света. */
function paint(width, height, draw) {
  const canvas = document.createElement("canvas");
  Object.assign(canvas, { width, height });
  draw(canvas.getContext("2d"), width, height);
  return new THREE.CanvasTexture(canvas);
}
const brushed = () => {
  const texture = paint(256, 256, (context, width, height) => {
    for (let y = 0; y < height; y++) {
      const tone = 150 + Math.random() * 80;
      context.fillStyle = `rgb(${tone} ${tone} ${tone})`;
      context.fillRect(0, y, width, 1);
    }
  });
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.repeat.set(0.006, 0.006);
  return texture;
};
/** Переливы стали: плоская грань отражает одну точку, поэтому свет и тень вдоль рамы рисуем сами. */
const shades = () => {
  const texture = paint(512, 512, (context, width, height) => {
    const around = context.createConicGradient(-Math.PI / 2, width / 2, height * 0.46);
    for (const [at, tone] of [[0, 235], [0.07, 120], [0.15, 190], [0.2, 70], [0.27, 95], [0.34, 175], [0.41, 80], [0.47, 150], [0.5, 215], [0.54, 95], [0.61, 165], [0.68, 80], [0.76, 140], [0.82, 65], [0.88, 180], [0.95, 105], [1, 235]]) {
      around.addColorStop(at, `rgb(${tone} ${tone} ${tone + 6})`);
    }
    context.fillStyle = around;
    context.fillRect(0, 0, width, height);
    for (let y = 0; y < height; y++) { // шлифовка
      context.fillStyle = `rgb(${Math.random() < 0.5 ? "0 0 0" : "255 255 255"} / ${Math.random() * 0.13})`;
      context.fillRect(0, y, width, 1);
    }
  });
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.repeat.set(1 / 600, 1 / 600);
  texture.offset.set(0.5, 0.5);
  return texture;
};
const spot = () => paint(128, 128, (context, width) => {
  const light = context.createRadialGradient(64, 64, 0, 64, 64, 64);
  for (const [at, power] of [[0, 1], [0.12, 0.75], [0.35, 0.22], [1, 0]]) light.addColorStop(at, `rgb(255 255 255 / ${power})`);
  context.fillStyle = light;
  context.fillRect(0, 0, width, width);
});
const ray = () => paint(256, 32, (context, width, height) => {
  for (let x = 0; x < width; x++) for (let y = 0; y < height; y++) {
    const across = Math.max(0, 1 - Math.abs(y - 15.5) / 15.5);
    context.fillStyle = `rgb(255 255 255 / ${(x / width) ** 1.5 * across ** 3})`;
    context.fillRect(x, y, 1, 1);
  }
});

/** Много мелких деталей из одного материала в одну: видеокарта рисует их за один раз, а не за сотню. */
function merge(parts) {
  const points = [], normals = [], index = [];
  for (const part of parts) {
    const from = points.length / 3;
    points.push(...part.attributes.position.array);
    normals.push(...part.attributes.normal.array);
    index.push(...Array.from(part.index.array, (n) => n + from));
    part.dispose();
  }
  const whole = new THREE.BufferGeometry();
  whole.setAttribute("position", new THREE.Float32BufferAttribute(points, 3));
  whole.setAttribute("normal", new THREE.Float32BufferAttribute(normals, 3));
  return whole.setIndex(index);
}

/**
 * Папиллярные линии: петли расходятся от середины, кверху гуще, книзу шире и уходят влево.
 * Крупные петли обрезает овал пальца, поэтому по краям остаются дуги, как на настоящем отпечатке.
 */
function ridges() {
  const parts = [], thick = 1.9;
  const inside = (x, y) => (x / 54) ** 2 + ((y + 1) / 99) ** 2 < 1;
  const random = (n) => { const x = Math.sin(n * 91.7) * 4375.85; return x - Math.floor(x); };
  let points = [];
  const finish = () => {
    if (points.length > 6) {
      parts.push(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points), points.length, thick, 6));
      for (const { x, y, z } of [points[0], points.at(-1)]) parts.push(new THREE.SphereGeometry(thick, 6, 5).translate(x, y, z));
    }
    points = [];
  };
  for (let n = 0; n < 15; n++) {
    const a = 3.5 + n * 5.7, b = 6 + n * 8.1, from = 0.6 + random(n) * 2.4, torn = [random(n + 20), random(n + 40)].map((at) => at * Math.PI * 2);
    const whole = n === 0 ? 1.45 : 2; // самая маленькая петля разомкнута
    for (let k = 0; k <= 150; k++) {
      const angle = from + k / 150 * Math.PI * whole, sin = Math.sin(angle), low = Math.max(0, -sin);
      const x = Math.cos(angle) * a - low * low * n * 2.6 + Math.sin(angle * 2 + n) * 0.8;
      const y = sin * b - n * 1.5 + 4;
      const gap = n > 1 && torn.some((at) => Math.abs(((angle - at) % (Math.PI * 2) + Math.PI * 3) % (Math.PI * 2) - Math.PI) < 1.1 / a + 0.03);
      if (gap || !inside(x, y)) finish();
      else points.push(new THREE.Vector3(x, y, 0));
    }
    finish();
  }
  return merge(parts);
}

export function createShield(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: "high-performance" });
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  renderer.debug.checkShaderErrors = false; // драйвер Windows пишет в консоль безобидные предупреждения
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(22, 1, 1, 60), shield = new THREE.Group();
  camera.position.z = 19.5;
  const envMap = studio(renderer); // у каждого материала свой: сила отражения у стали и стекла разная
  shield.scale.setScalar(UNIT);
  scene.add(shield);
  const add = (geometry, material, x = 0, y = 0, z = 0) => {
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.set(x, y, z);
    shield.add(mesh);
    return mesh;
  };
  const glow = (map, color, opacity = 1) => new THREE.MeshBasicMaterial({ map, color, opacity, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false });

  const steel = new THREE.MeshStandardMaterial({ color: 0xffffff, map: shades(), metalness: 1, roughness: 0.48, roughnessMap: brushed(), envMap, envMapIntensity: 1.15 });
  const thin = new THREE.MeshStandardMaterial({ color: 0xa3a9b1, metalness: 1, roughness: 0.4, envMap, envMapIntensity: 1.3 });
  const redEdge = new THREE.MeshStandardMaterial({ color: 0x3a0305, metalness: 0.6, roughness: 0.4, emissive: RED, emissiveIntensity: 0.22, envMap });
  const glass = new THREE.MeshStandardMaterial({ color: 0x05070a, metalness: 0, roughness: 0.12, side: THREE.DoubleSide, envMap, envMapIntensity: 0.32 });

  // Рама с широкой фаской, под ней красная кромка чуть шире: на рисунке она выглядывает снизу и справа
  const frame = outline(THREE.Shape, OUTER);
  frame.holes.push(outline(THREE.Path, INNER));
  add(new THREE.ExtrudeGeometry(frame, { depth: 22, bevelEnabled: true, bevelThickness: 9, bevelSize: 7, bevelOffset: -7, bevelSegments: 1, curveSegments: 48 }), steel, 0, 0, 0);
  const rim = outline(THREE.Shape, OUTER);
  rim.holes.push(outline(THREE.Path, { top: 268, shoulder: [248, 190], bottom: -268 }));
  add(new THREE.ExtrudeGeometry(rim, { depth: 5, bevelEnabled: false, curveSegments: 48 }), redEdge, 2, -4, -10);
  // Светлые канты: кромка, на которой рама ловит свет
  const shine = new THREE.MeshBasicMaterial({ color: 0xd6dbe2 });
  for (const line of [{ top: 283, shoulder: [258.5, 199], bottom: -282 }, { top: 264.5, shoulder: [245, 188], bottom: -264.5 }]) {
    const curve = new THREE.CatmullRomCurve3(half(line, 48).map(({ x: px, y: py }) => new THREE.Vector3(px, py, 31)));
    for (const side of [-1, 1]) add(new THREE.TubeGeometry(curve, 200, 0.75, 5), shine).scale.x = side;
  }
  // Красная нить по внутреннему краю рамы и свечение вокруг неё
  const thread = new THREE.CatmullRomCurve3(edge.map(({ x: px, y: py }) => new THREE.Vector3(px - 1, py, 9)));
  for (const side of [-1, 1]) add(new THREE.TubeGeometry(thread, 160, 1.1, 6), new THREE.MeshBasicMaterial({ color: 0xc20d16 })).scale.x = side;
  const aura = new THREE.MeshBasicMaterial({ color: RED, opacity: 0.09, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false });
  for (const side of [-1, 1]) for (const thick of [3, 6, 10]) add(new THREE.TubeGeometry(thread, 120, thick, 8), aura).scale.x = side;
  const back = new THREE.ShapeGeometry(outline(THREE.Shape, OUTER), 48);
  add(back, new THREE.MeshStandardMaterial({ color: 0x11151b, metalness: 1, roughness: 0.5, side: THREE.BackSide, envMap }), 0, 0, -13);

  // Стекло из двух половин с ребром посередине: каждая отражает своё
  for (const side of [-1, 1]) {
    const geometry = new THREE.ShapeGeometry(new THREE.Shape(edge.map(({ x, y }) => new THREE.Vector2(x * side, y))), 1), at = geometry.attributes.position;
    for (let n = 0; n < at.count; n++) at.setZ(n, 13 - Math.abs(at.getX(n)) * 0.05);
    if (side < 0) geometry.setIndex([...geometry.index.array].reverse());
    geometry.computeVertexNormals();
    add(geometry, glass);
  }

  // Косой отсвет на правой половине
  const sheen = paint(128, 128, (context, width, height) => {
    const light = context.createLinearGradient(0, 0, width * 0.55, height);
    light.addColorStop(0, "rgb(170 195 230 / 0.5)");
    light.addColorStop(1, "rgb(120 150 190 / 0.03)");
    context.fillStyle = light;
    context.fillRect(0, 0, width, height);
  });
  const gleam = new THREE.ShapeGeometry(new THREE.Shape([[0, 246], [96, 207], [34, 60], [0, 30]].map(([gx, gy]) => new THREE.Vector2(gx, gy))));
  const place = gleam.attributes.position, map = gleam.attributes.uv;
  for (let n = 0; n < place.count; n++) map.setXY(n, place.getX(n) / 100, (place.getY(n) - 30) / 220);
  add(gleam, new THREE.MeshBasicMaterial({ map: sheen, transparent: true, depthWrite: false }), 0, 0, 14).rotation.y = 0.05;

  // Таблица: линии, шапка, найденная строка
  const depth = 5, level = 15;
  const grid = [], bar = (x0, y0, x1, y1) => grid.push(new THREE.BoxGeometry(Math.abs(x1 - x0) + 2.4, Math.abs(y1 - y0) + 2.4, depth).translate((x0 + x1) / 2, (y0 + y1) / 2, level));
  for (const y of ROWS) bar(Math.max(COLUMNS[0], 5 - reach(y)), y, COLUMNS.at(-1), y);
  for (const x of COLUMNS) {
    let low = ROWS.at(-1);
    while (x < 0 && reach(low) - 5 < -x) low += 1;
    bar(x, ROWS[0], x, low);
  }
  for (let n = 0; n < 4; n++) grid.push(new THREE.BoxGeometry(COLUMNS[n + 1] - COLUMNS[n] - 10, 17, 5).translate((COLUMNS[n] + COLUMNS[n + 1]) / 2, 120, level));
  add(merge(grid), thin);
  const lit = paint(8, 64, (context, width, height) => {
    const light = context.createLinearGradient(0, 0, 0, height);
    for (const [at, color] of [[0, "#FF6A6E"], [0.07, "#D80F1B"], [0.45, "#F01522"], [0.85, "#8E0810"], [1, "#FF3A42"]]) light.addColorStop(at, color);
    context.fillStyle = light;
    context.fillRect(0, 0, width, height);
  });
  lit.colorSpace = THREE.SRGBColorSpace;
  const cells = [0, 1, 2, 3].map((n) => add(new THREE.BoxGeometry(COLUMNS[n + 1] - COLUMNS[n] - 5, 30, 5),
    new THREE.MeshBasicMaterial({ map: lit, toneMapped: false }), (COLUMNS[n] + COLUMNS[n + 1]) / 2, 0, level));
  const soft = spot(), halo = add(new THREE.PlaneGeometry(430, 120), glow(soft, RED, 0.55), -62, 0, level + 6);

  // Отпечаток и луч к его середине
  add(ridges(), new THREE.MeshStandardMaterial({ color: 0x9c9797, metalness: 1, roughness: 0.38, envMap, envMapIntensity: 1.2 }), CORE.x, CORE.y, level);
  const beam = add(new THREE.PlaneGeometry(1, 9), glow(ray(), 0xff5a5a), 0, 0, level + 9);
  const flare = add(new THREE.PlaneGeometry(150, 150), glow(soft, RED, 0.95), CORE.x, CORE.y, level + 10);
  const star = add(new THREE.PlaneGeometry(34, 34), glow(soft, 0xffffff), CORE.x, CORE.y, level + 11);
  const lamp = new THREE.PointLight(RED, 2.2, 2.2, 1.4);
  lamp.position.set(CORE.x, CORE.y, 42);
  const key = new THREE.DirectionalLight(0xffffff, 1.4);
  key.position.set(-3, 5, 7);
  shield.add(lamp);
  scene.add(key);

  const middleOf = (row) => (ROWS[row] + ROWS[row + 1]) / 2;
  let height = middleOf(FOUND);
  return {
    resize(size) {
      renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
      renderer.setSize(size, size, false);
    },
    /** turn, tilt: поворот в радианах. busy: сканер ходит по строкам, иначе стоит на найденной. */
    render({ time, passed, turn, tilt, busy }) {
      const target = busy ? middleOf(1 + Math.floor((Math.sin(time * 1.1) * 0.5 + 0.5) * 6.99)) : middleOf(FOUND);
      height += (target - height) * Math.min(1, passed * 14);
      const pulse = 0.88 + Math.sin(time * 2.4) * 0.12, start = -10, end = CORE.x;
      cells.forEach((cell, n) => {
        cell.position.y = height;
        cell.visible = n > 0 || reach(height) > -COLUMNS[0];
        cell.material.color.setScalar(pulse * (0.8 + n * 0.07));
      });
      halo.position.y = height;
      halo.material.opacity = 0.34 * pulse;
      // Луч идёт от строки к отпечатку, поэтому при сканировании он наклонный
      const rise = CORE.y - height;
      beam.position.set((start + end) / 2, height + rise / 2, level + 9);
      beam.scale.x = Math.hypot(end - start, rise);
      beam.rotation.z = Math.atan2(rise, end - start);
      flare.scale.setScalar(pulse);
      star.scale.setScalar(0.85 + pulse * 0.2);
      lamp.intensity = 2.2 * pulse;
      shield.rotation.set(tilt, turn, 0);
      renderer.render(scene, camera);
    },
  };
}
