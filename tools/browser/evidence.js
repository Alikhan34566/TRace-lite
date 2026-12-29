async page => {
  const out = [], errors = [], alerts = [], size = page.viewportSize();
  page.on("console", m => { if (["error", "warning"].includes(m.type())) errors.push(m.text()); }); page.on("pageerror", e => errors.push("page: " + e.message)); page.on("dialog", d => { alerts.push(d.message()); d.dismiss(); });
  const ok = (n, v) => out.push((v ? "ok   " : "FAIL ") + n), wait = ms => page.waitForTimeout(ms), key = k => page.keyboard.press(k), shot = n => page.screenshot({ path: `shots/evidence-${n}-${size.width}.png` });
  const text = id => page.locator("#" + id).innerText({ timeout: 1500 }).catch(() => "нет #" + id), seen = id => page.locator("#" + id).isVisible(), plain = s => s.replace(/\s+/g, " ").trim();
  const api = path => page.evaluate(p => fetch(p).then(r => r.json()), path), cy = f => page.evaluate(`(() => { const cy = document.getElementById("graph")._cyreg.cy; return ${f}; })()`);
  const open = async a => { await page.fill("#command-input", a); await key("Enter"); await page.waitForFunction(name => document.getElementById("card-account").textContent === name && !document.getElementById("explain-text").hidden, a); await wait(900); };
  const lines = page.locator("#evidence-rows button"), cells = () => page.locator("#transfers-rows tr").evaluateAll(all => all.map(row => [...row.cells].map(cell => cell.textContent)));
  const digits = s => Number(s.replace(/[^\d,]/g, "").replace(",", ".")), total = rows => rows.reduce((sum, row) => sum + digits(row[2]), 0);
  const load = async button => { await button(); await page.waitForSelector("#upload-report:not([hidden])"); await page.click("#open-accounts"); await page.waitForSelector("#dossier:not([hidden])"); await wait(1500); };

  await page.goto("BASE"); await load(() => page.click("#demo"));
  // Кольцо: каждая строка открывает ровно свой перевод, сумма та же, что на стрелке
  await open("ACC72141"); const ring = (await api("api/accounts/ACC72141/explain")).evidence, trail = await api("api/trail?account=ACC72141");
  ok("кольцо, строки: " + plain(await text("evidence-rows")), await lines.count() === 5 && plain(await lines.first().innerText()) === "1 TX008031"); await shot("ring");
  let same = true; for (const [n, one] of ring.entries()) {
    await lines.nth(n).click(); const rows = await cells(), arrow = trail.edges.find(e => e.step === one.step);
    same &&= rows.map(r => r[0]).join() === one.tx_ids.join() && rows[0][3] === arrow.from && rows[0][4] === arrow.to && digits((await text("transfers-title")).split(":")[1]) === arrow.total_kzt && await cy(`cy.edges(".opened").map(e => e.data("step")).join()`) === String(one.step);
  }
  ok("кольцо: переводы, счета и сумма как на стрелке, 5 строк", same); ok("валюта в сумме: " + (await cells())[0][2], /USD/.test((await cells())[0][2])); await shot("ring-table");
  await key("Escape"); ok("Esc закрыл таблицу, счёт открыт", !(await seen("transfers")) && await seen("dossier"));
  await page.locator("#explain-text [data-step='3']").first().click(); ok("кружок 3 в тексте: " + await text("transfers-title"), (await cells()).map(r => r[0]).join() === ring[2].tx_ids.join());
  await lines.nth(1).focus(); await key("Enter"); ok("клавиатура: Enter открыл шаг 2", (await cells())[0][0] === ring[1].tx_ids[0]);
  ok("номера в таблице не рвутся", await page.evaluate(() => [0, 3, 4].every(n => { const range = document.createRange(); range.selectNodeContents(document.querySelector("#transfers-rows tr").cells[n]); return range.getClientRects().length === 1; })));
  await page.focus("#list"); await key("Escape"); await key("t"); ok("стрелка: таблица как раньше, дата и сумма", (await cells()).every(r => r.length === 2) && await page.locator("#transfers th:visible").count() === 2 && /→/.test(await text("transfers-title")));
  await lines.first().click(); await page.click("[data-lang=kz]"); await wait(900); ok("KZ: " + await text("transfers-title") + ", " + await page.locator("#evidence h3").innerText(), /1-қадам: 3.000.000/.test(await text("transfers-title")) && /негіздеме/i.test(await page.locator("#evidence h3").innerText()) && /Қайдан/i.test(await page.locator("#transfers thead").innerText()) && !/ui\/|rule_names\/|undefined/.test(await page.locator("body").innerText())); await shot("kz"); await page.click("[data-lang=ru]"); await wait(900);
  await key("p"); await wait(700); await lines.nth(2).click(); await wait(200); ok("клик посреди «Показать путь» убрал показ и открыл таблицу", !(await page.locator(".path-layer").count()) && await seen("transfers"));

  // Сбор и раздача: два шага, переводов больше двух
  await open("ACC79130"); ok("сменили счёт: таблица закрыта, строки новые", !(await seen("transfers")) && await lines.count() === 2);
  ok("дроп: " + plain(await text("evidence-rows")), /^1 TX\d+, TX\d+ · ещё 23 2 TX\d+, TX\d+ · ещё 7$/.test(plain(await text("evidence-rows")))); await shot("drop");
  for (const [n, count, sum] of [[0, 25, 2618000], [1, 9, 2487100]]) {
    await lines.nth(n).click(); const rows = await cells(), arrows = (await api("api/trail?account=ACC79130")).edges.filter(e => e.step === n + 1).reduce((all, e) => all + e.total_kzt, 0);
    ok(`дроп, шаг ${n + 1}: ${rows.length} переводов, ${total(rows)}`, rows.length === count && Math.abs(total(rows) - sum) < 1 && Math.abs(arrows - sum) < 5 && digits((await text("transfers-title")).split(":")[1]) === sum && rows.every(r => r[n ? 3 : 4] === "ACC79130"));
  } await shot("drop-table");
  ok("таблица помещается по ширине", await page.evaluate(() => { const box = document.querySelector("#transfers .table-scroll"); return box.scrollWidth <= box.clientWidth && document.documentElement.scrollWidth <= innerWidth; }));

  // Дробление: шагов нет, строка называется правилом
  await open("ACC28017"); await lines.first().click(); const parts = await cells(); await shot("structuring");
  ok(`дробление: ${plain(await text("evidence-rows"))}; ${await text("transfers-title")}; ${total(parts)}`, await lines.count() === 1 && parts.length === 9 && total(parts) === 8020000 && /Дробление: 9.переводов/.test(await text("transfers-title")));
  await page.focus("#list"); await key("Escape"); await key("t"); ok("сумма дробления как на стрелке: " + await text("transfers-title"), digits((await text("transfers-title")).split(":")[1]) === 8020000);
  await open("ACC72648"); await lines.first().click(); ok("новый счёт: " + await text("transfers-note"), /только самые крупные/.test(await text("transfers-note")) && (await cells()).length === 10);
  await open("ACC96277"); ok("признаков нет: раздела нет", !(await seen("evidence")) && !(await seen("transfers")));
  // Пока новое объяснение грузится, старых ссылок не видно
  await open("ACC72141"); await page.route("**/explain?*", async r => { await wait(1200); await r.continue(); }); await page.fill("#command-input", "ACC79130"); await key("Enter"); await wait(600); ok("объяснение грузится: старых ссылок нет", await text("card-account") === "ACC79130" && !(await seen("evidence"))); await wait(1500); await page.unroute("**/explain?*");

  // Транзит без шагов и тег вместо номера перевода
  await page.click("#new-file"); await load(() => page.setInputFiles("#file", "transit.csv")); await open("ACC20000"); await lines.first().click(); const found = await cells(); await shot("transit");
  ok("транзит: " + plain(await text("evidence-rows")) + "; " + await text("transfers-title"), await lines.count() === 1 && found.length === 5 && total(found) === 3900000 && /Транзит: 5.переводов/.test(await text("transfers-title")));
  const edges = (await api("api/trail?account=ACC20000")).edges; ok("транзит: сумма как на стрелках", edges.reduce((all, e) => all + e.total_kzt, 0) === total(found));
  ok("тег в tx_id остался текстом", found[0][0] === "<img src=x onerror=alert(1)>" && (await text("evidence-rows")).includes("<img src=x") && !(await page.locator("#main img").count()) && !alerts.length);
  // Номера переводов и счетов как в банке: сумма видна без прокрутки вбок
  const bank = n => `KZ86125KZT500410010${n % 5}`, real = [0, 1, 2, 3, 4].map(n => `3f2b8c1e-7a4d-4e9b-9c55-0a1b2c3d4e5${n},2026-11-2${n} 10:00:00,${bank(n)},${bank(n + 1)},${3000000 - n * 40000}`);
  await page.click("#new-file"); await load(() => page.setInputFiles("#file", { name: "bank.csv", mimeType: "text/csv", buffer: Buffer.from(["tx_id,timestamp,from_account,to_account,amount", ...real].join("\n")) })); await open(bank(0)); await lines.first().click(); await shot("bank");
  ok("длинные номера: сумма видна", await page.evaluate(() => { const box = document.querySelector("#transfers .table-scroll"), sum = box.querySelector("tbody .num"); return sum.getBoundingClientRect().right <= box.getBoundingClientRect().left + box.clientWidth + 1; })); ok("длинные номера: таблица без прокрутки вбок", await page.evaluate(() => { const box = document.querySelector("#transfers .table-scroll"); return box.scrollWidth <= box.clientWidth; }));
  // Больше 200 отправителей: граф часть скрывает, а «Основание» показывает все
  const day = n => `2026-11-${String(n).padStart(2, "0")}`, crowd = [...Array(20).keys()].map(n => `B${n},${day(n + 1)} 08:00:00,ACC5${1000 + n},ACC6${1000 + n},5000`), gather = [...Array(260).keys()].map(n => `IN${n},${day(21)} ${String(8 + Math.floor(n / 60)).padStart(2, "0")}:${String(n % 60).padStart(2, "0")}:00,ACC1${1000 + n},ACC90001,20000`), spread = [0, 1, 2, 3].map(n => `OUT${n},${day(21)} 20:0${n}:00,ACC90001,ACC2${1000 + n},1250000`);
  await page.click("#new-file"); await load(() => page.setInputFiles("#file", { name: "crowd.csv", mimeType: "text/csv", buffer: Buffer.from(["tx_id,timestamp,from_account,to_account,amount", ...crowd, ...gather, ...spread].join("\n")) })); await open("ACC90001"); await lines.first().click();
  ok(`260 отправителей: ${(await cells()).length} строк, ${plain(await text("evidence-rows"))}`, (await cells()).length === 260 && total(await cells()) === 5200000 && /ещё 258/.test(await text("evidence-rows")) && !(await text("transfers-note")));
  ok("консоль чистая " + errors.join("; "), !errors.length);
  return out.join("\n");
}
