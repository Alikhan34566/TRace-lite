// Запуск из корня проекта: node --test "tests/js/*.test.mjs"
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { dateText, levelAt, money, number, loopCaption, percent, reasonParts, shortName, shortReason, stepCaption, tileCounts, wholePoints } from "../../frontend/js/format.js";
import { plural, t, useTexts } from "../../frontend/js/i18n.js";

const texts = (lang) => JSON.parse(readFileSync(new URL(`../../frontend/i18n/${lang}.json`, import.meta.url)));
useTexts(texts("ru"));
const plain = (text) => text.replaceAll("\u00a0", " ");

test("проценты: делить не на что, значит прочерк", () => {
  assert.deepEqual([null, 0, 1 / 16, 5 / 9, 299 / 300, 4999 / 5000, 1].map(percent), ["—", "0%", "6,3%", "55,6%", "99,7%", "99,9%", "100%"]);
});

test("числа и суммы", () => {
  assert.equal(plain(money(1250000)), "1 250 000 ₸");
  assert.equal(plain(money(1500.5, "USD")), "1 500,5 USD");
  assert.equal(number(29.5), "29,5");
  assert.equal(number(999), "999");
  assert.equal(dateText("2026-11-01"), "01.11.2026");
  assert.equal(dateText("2026-11-01 08:04:07"), "01.11.2026 08:04");
  assert.equal(dateText("2026-11-01 00:00:00"), "01.11.2026");
});

test("порог двигает границу красного", () => {
  const yellow = { score: 69, level: "yellow" }, red = { score: 70, level: "red" }, green = { score: 39, level: "green" };
  assert.deepEqual([yellow, red, green].map((card) => levelAt(card, 70)), ["yellow", "red", "green"]);
  assert.deepEqual([yellow, red, green].map((card) => levelAt(card, 80)), ["yellow", "yellow", "green"]);
  assert.deepEqual([yellow, red, green].map((card) => levelAt(card, 30)), ["red", "red", "red"]);
  assert.deepEqual(tileCounts({ green: 10, yellow: 4, red: 5, above: 1 }), { all: 19, red: 1, yellow: 8 });
  assert.deepEqual(tileCounts({ green: 10, yellow: 4, red: 5, above: 12 }), { all: 19, red: 12, yellow: 0 });
});

test("причина: название отдельно от факта", () => {
  const ring = { rule: "ring", reason_key: "rule.ring.reason", facts: { length: 5, span_hours: 29.533, retained_percent: 92 } };
  const { name, fact } = reasonParts(ring);
  assert.equal(name, "Кольцо");
  assert.match(plain(fact), /^Деньги прошли по кругу .*за 29 ч 32 мин, вернулось 92%$/);
  const bonus = reasonParts({ rule: "bonus", reason_key: "rule.bonus.reason", facts: { groups: ["movement", "structure"] } });
  assert.match(bonus.fact, /движение денег, структура переводов/);
  assert.equal(reasonParts(null), null);
});

test("у каждой причины есть название и факт на двух языках", () => {
  for (const lang of ["ru", "kz"]) {
    useTexts(texts(lang));
    for (const key of Object.keys(texts(lang)).filter((name) => name.startsWith("rule."))) {
      const { name, fact } = reasonParts({ rule: key.split(".")[1], reason_key: key, facts: {} });
      assert.ok(name && fact && !name.includes("{") && name.length < 40, `${lang} ${key}: ${name}`);
    }
  }
  useTexts(texts("ru"));
});

test("тексты", () => {
  assert.equal(t("upload_errors/missing_columns", { missing: ["amount", "tx_id"] }),
    "В файле не хватает колонок: amount, tx_id. Добавьте их и загрузите файл снова.");
  assert.deepEqual([1, 3, 11, 21, 25].map((n) => plural("ui/accounts_count", n)),
    ["1 счёт", "3 счета", "11 счетов", "21 счёт", "25 счетов"]);
  assert.equal(t("ui/нет_такого"), "ui/нет_такого");
});

test("длинный номер счёта сокращается", () => {
  assert.equal(shortName("ACC72141"), "ACC72141");
  assert.equal(shortName("KZ86125KZT5004100100KZ86125KZT5004100100"), "KZ86125K…0100");
});

const card = (score, ...given) => ({ score, reasons: given.map((points) => ({ points })) });
const sum = (all) => all.reduce((a, b) => a + b, 0);

test("целые баллы сходятся с оценкой", () => {
  assert.deepEqual(wholePoints(card(94, 35, 25.5, 20, 13.3)), [35, 26, 20, 13]);
  // Простое округление дало бы 10 + 10 + 10 = 30 вместо 29
  assert.deepEqual(wholePoints(card(29, 9.6, 9.6, 9.5)), [10, 10, 9]);
  assert.deepEqual(wholePoints(card(0)), []);
  const demo = JSON.parse(readFileSync(new URL("./cards.json", import.meta.url)));
  for (const one of demo) assert.equal(sum(wholePoints(one)), one.score, one.account);
});

test("оценка упёрлась в предел: баллы не подгоняем", () => {
  assert.equal(sum(wholePoints(card(100, 35, 30, 40, 13.3))), 118);
});

test("короткая метка", () => {
  const short = (reason_key, facts) => shortReason({ reason_key, facts });
  assert.equal(plain(short("rule.ring.reason", { length: 5, span_hours: 29.533 })), "кольцо · 5 сч · 29 ч");
  assert.equal(plain(short("rule.transit.reason", { share_out_percent: 95, hours: 2.1 })), "транзит · 95% · 2 ч");
  assert.equal(plain(short("rule.transit.reason", { share_out_percent: 95, hours: 0.4 })), "транзит · 95% · 24 мин");
  assert.equal(short("rule.structuring.out", { count: 9 }), "дробление · 9 опер");
  assert.equal(short("rule.spike.reason", { ratio: 6.4 }), "рост ×6");
  assert.equal(short("rule.account_age.new", {}), "новый счёт");
  assert.equal(shortReason(null), "без признаков");
  for (const lang of ["ru", "kz"]) {
    const { short: all, ...rest } = texts(lang), main = Object.keys(rest).filter((key) => /^rule\.(?!bonus|floor)/.test(key));
    assert.deepEqual(main.filter((key) => !all[key]), []);
  }
});

test("подписи шагов для «Показать путь»", () => {
  const ring = { step: 2, from: "ACC30496", to: "ACC39364", amount_kzt: 2950600, hours: 7.8 };
  const collect = { step: 1, senders: 25, to: "ACC79130", amount_kzt: 2618000 }, last = { step: 5, from: "ACC29257", to: "ACC16545", amount_kzt: 1, loop_hours: 29.533 };
  const handOut = { step: 2, from: "ACC79130", receivers: 5, amount_kzt: 2487100, hours: 1.7 };
  const all = () => [stepCaption(ring), stepCaption(collect), stepCaption(handOut), loopCaption(last)].map(plain);
  assert.deepEqual(all(), ["② ACC30496 → ACC39364 · 2 950 600 ₸ · через 7 ч 48 мин", "① 25 отправителей → ACC79130 · 2 618 000 ₸",
    "② ACC79130 → 5 получателей · 2 487 100 ₸ · обычно через 1 ч 42 мин", "деньги вернулись к ACC16545 за 29 ч 32 мин"]);
  assert.equal(plain(stepCaption({ ...ring, hours: undefined })), "② ACC30496 → ACC39364 · 2 950 600 ₸");
  assert.equal(loopCaption({ ...last, loop_hours: undefined }), "деньги вернулись к ACC16545");
  assert.match(stepCaption({ ...ring, from: "KZ86125KZT5004100100-KZ86125KZT500410010" }), /^② KZ86125K…0010 → /);
  assert.match(plain(stepCaption({ ...ring, hours: 0.033 })), / · через 2 мин$/);
  assert.match(plain(stepCaption({ ...handOut, hours: 6 })), / · обычно через 6 ч$/); // ровное время остаётся в часах
  assert.match(plain(stepCaption({ ...ring, hours: 0.999 })), / · через 1 ч$/); // не «0 ч 60 мин»
  assert.match(plain(stepCaption({ ...ring, hours: 0 })), / · через 1 мин$/); // меньше минуты
  assert.equal(plain(loopCaption({ ...last, loop_hours: 0.067 })), "деньги вернулись к ACC16545 за 4 мин");
  useTexts(texts("kz"));
  assert.match(plain(stepCaption({ ...ring, hours: 0.033 })), / · 2 минуттан кейін$/);
  assert.match(plain(stepCaption(ring)), / · 7 сағат 48 минуттан кейін$/);
  assert.match(plain(stepCaption({ ...ring, hours: 6 })), / · 6 сағаттан кейін$/);
  assert.ok(all().every((text) => !/[{}]|undefined|path\//.test(text)), all().join("\n"));
  useTexts(texts("ru"));
});
