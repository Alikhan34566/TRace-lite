/** Готовые модели людей, броневика и банкомата: точки и линии из frontend/models. Авторы указаны там же в CREDITS.txt. */
import * as THREE from "../vendor/three.module.min.js";
import { box, fill, pens, tenge } from "./props.js";

const unpack = (text, Type) => new Type(Uint8Array.from(atob(text), (letter) => letter.charCodeAt(0)).buffer);
const soften = (pen, opacity) => Object.assign(pen.clone(), { opacity });
const mesh = soften(pens.main, 0.2), glow = soften(pens.accent, 0.35);

/** Одна деталь: заливка фоном, яркие рёбра и тусклая сетка на общих точках. */
function build(points, { faces, hard, soft }, bright = pens.main, dull = mesh) {
  const group = new THREE.Group(), at = new THREE.BufferAttribute(points, 3);
  for (const [Kind, index, material] of [[THREE.Mesh, faces, fill], [THREE.LineSegments, hard, bright], [THREE.LineSegments, soft, dull]]) {
    if (!index.length) continue;
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", at);
    geometry.setIndex(new THREE.BufferAttribute(index, 1));
    const thing = new Kind(geometry, material);
    thing.frustumCulled = false; // точки людей двигаются, а границы считались бы по первой позе
    group.add(thing);
  }
  group.points = at;
  return group;
}
const lines = (part) => ({ faces: unpack(part.faces, Uint16Array), hard: unpack(part.hard, Uint16Array), soft: unpack(part.soft, Uint16Array) });
const metres = (text, unit) => Float32Array.from(unpack(text, Int16Array), (value) => value * unit);

async function read(name) {
  const response = await fetch(`static/models/${name}.json`);
  if (!response.ok) throw new Error(`${name} ${response.status}`);
  return response.json();
}

export async function loadModels() {
  const [vanData, atmData, manData, animals] = await Promise.all(["van", "atm", "man", "notes"].map(read));
  const body = lines(manData), clips = Object.fromEntries(Object.entries(manData.clips).map(([name, { frames, hands }]) => [name, { frames: frames.map((frame) => metres(frame, manData.unit)), hands }]));

  return {
    animals, // контуры зверей для банкнот
    van() {
      const group = new THREE.Group(), hull = new THREE.Group(), { unit, parts } = vanData;
      hull.add(build(metres(parts.body.points, unit), lines(parts.body)), build(metres(parts.grille.points, unit), lines(parts.grille)), build(metres(parts.glass.points, unit), lines(parts.glass), pens.accent, glow));
      const side = new THREE.Box3().setFromObject(hull.children[0]).max.z;
      for (const face of [1, -1]) {
        const sign = tenge(0.85, pens.accent);
        sign.position.set(-1.75, 1.6, (side + 0.02) * face);
        sign.rotation.y = face > 0 ? 0 : Math.PI;
        hull.add(sign);
      }
      group.add(hull);
      group.hull = hull;
      // Колесо крутится вокруг своей оси, поэтому переносим его точки в середину
      group.wheels = ["FL", "FR", "RL", "RR"].map((name) => {
        const part = parts[`wheel${name}`], points = metres(part.points, unit), middle = new THREE.Box3().setFromArray(points).getCenter(new THREE.Vector3());
        for (let n = 0; n < points.length; n++) points[n] -= middle.getComponent(n % 3);
        const wheel = build(points, lines(part));
        wheel.position.copy(middle);
        group.add(wheel);
        return wheel;
      });
      return group;
    },
    cashMachine() {
      const group = new THREE.Group(), { unit, parts } = atmData, sign = tenge(0.42, pens.accent);
      group.add(build(metres(parts.body.points, unit), lines(parts.body)), build(metres(parts.screen.points, unit), lines(parts.screen), pens.accent, glow));
      sign.position.set(0.05, 2.2, 0);
      sign.rotation.y = Math.PI / 2;
      group.add(sign);
      group.sign = sign;
      return group;
    },
    /** Человек. kind: reach тянется к банкомату, phone держит телефон, tablet держит планшет. */
    person(kind, shift = 0) {
      const { frames, hands } = clips[kind], points = frames[0].slice(), group = build(points, body);
      const tool = kind === "phone" ? box(0.075, 0.15, 0.012, [2, 3, 1], pens.accent) : kind === "tablet" ? box(0.27, 0.02, 0.2, [4, 1, 3], pens.accent) : null;
      if (tool) group.add(tool);
      group.hand = new THREE.Vector3();
      /** Плавно идём от кадра к кадру: в файле их десять на восемь секунд. */
      group.live = (time) => {
        const at = ((time / 8 * frames.length + shift) % frames.length + frames.length) % frames.length, n = Math.floor(at), part = at - n, next = (n + 1) % frames.length;
        for (let k = 0; k < points.length; k++) points[k] = frames[n][k] + (frames[next][k] - frames[n][k]) * part;
        group.points.needsUpdate = true;
        const hand = hands[n].map((value, k) => value + (hands[next][k] - value) * part);
        if (kind === "tablet") group.hand.set((hand[0] + hand[3]) / 2, (hand[1] + hand[4]) / 2 + 0.05, (hand[2] + hand[5]) / 2 + 0.06);
        else group.hand.set(hand[0], hand[1] + 0.06, hand[2] + 0.02);
        if (!tool) return;
        tool.position.copy(group.hand);
        tool.rotation.set(kind === "tablet" ? 0.75 : -0.35, 0, 0);
      };
      group.live(0);
      return group;
    },
  };
}
