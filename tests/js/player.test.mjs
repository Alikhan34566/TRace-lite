// Запуск из корня проекта: node --test "tests/js/*.test.mjs". Настоящего времени здесь нет: сколько прошло, говорит тест
import assert from "node:assert/strict";
import { test } from "node:test";
import { createPlayer, TIMES } from "../../frontend/js/player.js";

const play = (player, ms, frame = 10) => { for (let at = 0; at < ms; at += frame) player.tick(Math.min(frame, ms - at)); };
const where = ({ state }) => [state.step, state.phase, state.playing];

test("шаги идут по порядку, пять шагов занимают 7,7 секунды", () => {
  for (const frame of [16, 50]) {
    const player = createPlayer(5, TIMES), seen = [];
    let time = 0;
    while (player.state.phase !== "end" && time < 20000) {
      player.tick(frame);
      time += frame;
      const name = `${player.state.phase}${player.state.step}`;
      if (seen.at(-1) !== name) seen.push(name);
    }
    assert.deepEqual(seen, ["lead1", "run1", "hold1", "run2", "hold2", "run3", "hold3", "run4", "hold4", "run5", "hold5", "end5"]);
    assert.ok(Math.abs(time - 7700) <= frame, `${time}`);
  }
});

test("пауза держит место, продолжение идёт с него же", () => {
  const player = createPlayer(3, TIMES);
  play(player, 200 + 350);
  assert.equal(player.state.progress, 0.5);
  player.toggle();
  play(player, 5000);
  assert.deepEqual([...where(player), player.state.progress], [1, "run", false, 0.5]);
  player.toggle();
  play(player, 350);
  assert.deepEqual(where(player), [1, "hold", true]);
});

test("вперёд и назад: готовый шаг и пауза, после последнего шага вывод", () => {
  const player = createPlayer(3, TIMES);
  play(player, 400);
  player.back();
  assert.deepEqual([...where(player), player.state.progress], [1, "hold", false, 1]);
  for (const step of [2, 3]) { player.next(); assert.deepEqual(where(player), [step, "hold", false]); }
  for (let n = 0; n < 2; n++) { player.next(); assert.deepEqual(where(player), [3, "end", false]); } // «деньги вернулись», дальше некуда
  for (const step of [2, 1, 1]) { player.back(); assert.deepEqual(where(player), [step, "hold", false]); }
});

test("после ручного шага показ продолжается со следующего", () => {
  const player = createPlayer(3, TIMES);
  player.next();
  player.toggle();
  player.tick(10);
  assert.deepEqual(where(player), [3, "run", true]);
  player.next();
  player.toggle();
  player.tick(10);
  assert.deepEqual(where(player), [3, "end", false]);
});

test("назад из конца, повтор с начала", () => {
  const player = createPlayer(2, TIMES);
  play(player, 4000);
  assert.deepEqual(where(player), [2, "end", false]);
  player.next();
  assert.deepEqual(where(player), [2, "end", false]);
  player.back();
  assert.deepEqual(where(player), [1, "hold", false]);
  play(player, 100);
  player.toggle();
  play(player, 4000);
  player.toggle();
  assert.deepEqual([...where(player), player.state.progress], [1, "lead", true, 0]);
});

test("вкладку свернули на минуту: показ не перепрыгивает в конец", () => {
  const player = createPlayer(5, TIMES);
  player.tick(60000);
  assert.deepEqual([...where(player), player.state.progress], [1, "lead", true, 0.5]);
});

test("один шаг тоже доходит до конца", () => {
  const player = createPlayer(1, TIMES);
  play(player, 1700);
  assert.deepEqual(where(player), [1, "end", false]);
});
