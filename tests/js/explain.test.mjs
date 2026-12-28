// Запуск из корня проекта: node --test "tests/js/*.test.mjs"
import assert from "node:assert/strict";
import { test } from "node:test";
import * as format from "../../frontend/js/format.js";

test("номера шагов в тексте становятся плашками", () => {
  assert.deepEqual(format.splitSteps("Круг (шаги ①②). Конец", [1, 2]), [{ text: "Круг (шаги " }, { step: 1 }, { step: 2 }, { text: "). Конец" }]);
});

test("номер, которого нет среди шагов, остаётся текстом", () => {
  assert.deepEqual(format.splitSteps("Шаг ③ и ①", [1]), [{ text: "Шаг ③ и " }, { step: 1 }]);
});

test("сумма и её знак не разрываются переносом строки", () => {
  assert.deepEqual(format.splitSteps("Пришло 2 618 000 ₸ за 7 дней", []), [{ text: "Пришло 2\u00a0618\u00a0000\u00a0₸ за 7 дней" }]);
});

test("разметка в ответе остаётся текстом", () => {
  assert.deepEqual(format.splitSteps("<b>92%</b>", [1]), [{ text: "<b>92%</b>" }]);
});
