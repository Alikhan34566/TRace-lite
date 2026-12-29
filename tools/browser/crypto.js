async page => {
  const out = [], errors = [], size = page.viewportSize();
  page.on("console", m => { if (["error", "warning"].includes(m.type())) errors.push(m.text()); }); page.on("pageerror", e => errors.push("page: " + e.message));
  page.setDefaultTimeout(10000);
  const ok = (n, v) => out.push((v ? "ok   " : "FAIL ") + n), wait = ms => page.waitForTimeout(ms), view = v => page.waitForSelector(`body[data-view=${v}]`);
  const text = id => page.locator("#" + id).innerText(), seen = id => page.locator("#" + id).isVisible(), shot = n => page.screenshot({ path: `shots/crypto-${n}-${size.width}.png` });
  const until = (id, part) => page.waitForFunction(([id, part]) => document.getElementById(id).textContent.includes(part), [id, part]);
  const open = async a => { await page.fill("#command-input", a); await page.press("#command-input", "Enter"); await until("card-account", a); await wait(900); };
  const csv = rows => ({ name: "c.csv", mimeType: "text/csv", buffer: Buffer.from(["tx_id,timestamp,from_wallet,to_wallet,amount,currency", ...rows].join("\n")) });
  const demo = async () => { await page.click("#demo"); await page.waitForSelector("#upload-report:not([hidden])"); await page.click("#open-accounts"); await view("main"); await until("card-account", "ACC72141"); await wait(900); };
  const scores = () => page.evaluate(async () => JSON.stringify((await (await fetch("api/accounts?limit=500")).json()).map(a => [a.account, a.score])));
  const inside = id => page.evaluate(id => { const box = document.getElementById(id), r = box.getBoundingClientRect(); return [...box.querySelectorAll("*")].every(n => n.getBoundingClientRect().right <= r.right + 1); }, id);

  await page.goto("BASE"); await view("upload"); await demo();
  ok("до крипто: кнопки есть, раздела в досье нет", await seen("choose-crypto") && await seen("demo-crypto") && !(await seen("crypto-block")) && await text("crypto-status") === ""); await shot("before");
  const before = await scores(), rows = await page.locator("#list").evaluate(n => n.clientHeight / n.querySelector("li").offsetHeight); ok(`список счетов не сжался: строк видно ${rows.toFixed(1)}`, rows >= 6);
  await page.focus("#demo-crypto"); await page.keyboard.press("Enter"); await until("crypto-status", "Найдено связей: 3");
  ok("список счетов: " + (await text("crypto-accounts")).replace(/\s+/g, " "), (await page.locator("#crypto-accounts button").allInnerTexts()).sort().join() === "ACC28017,ACC69617,ACC72141");
  await page.waitForSelector("#crypto-block:not([hidden])"); ok("раздел открытого счёта появился сам", await page.locator("#crypto-links table").count() === 1);
  ok("оценки до и после одинаковые", before === await scores());
  await page.focus("#crypto-accounts [data-account=ACC28017]"); await page.keyboard.press("Enter"); await until("card-account", "ACC28017"); await wait(900);
  const block = await text("crypto-block"); ok("подпись", block.includes("Возможная связь по сумме и времени. Не доказательство")); ok("заголовок КРИПТО-СВЯЗИ", /^КРИПТО-СВЯЗИ/.test(block));
  ok("кошелёк, совпадения, сумма, пары", /DEMO_WALLET_004/.test(block) && /СОВПАДЕНИЙ/.test(block) && /TX\d+/.test(block) && /CT\d+/.test(block) && /USDT/.test(block) && /через/.test(block));
  await page.locator("#crypto-block").scrollIntoViewIfNeeded(); await shot("ru"); ok("раздел помещается по ширине", await inside("crypto-block") && await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await open("ACC79130"); ok("счёт без связей: " + await text("crypto-note"), await text("crypto-note") === "У этого счёта связей не найдено." && await page.locator("#crypto-links table").count() === 0);
  await open("ACC96277"); ok("зелёный счёт: " + await text("crypto-note"), /не проверялся/.test(await text("crypto-note")));

  // Медленный ответ о прошлом счёте не должен попасть в досье нового
  await page.route("**/api/accounts/ACC28017/crypto", async r => { const response = await r.fetch(); await wait(1200); await r.fulfill({ response }); });
  await page.evaluate(() => { for (const a of ["ACC28017", "ACC69617", "ACC28017", "ACC79130"]) document.querySelector(`#list [data-account=${a}]`).click(); }); await wait(2200);
  ok("быстрая смена счетов: " + await text("card-account"), await text("card-account") === "ACC79130" && await text("crypto-note") === "У этого счёта связей не найдено."); await page.unroute("**/api/accounts/ACC28017/crypto");

  await page.click("[data-lang=kz]"); await until("crypto-status", "Табылған байланыстар: 3"); await page.click("#crypto-accounts [data-account=ACC69617]"); await until("card-account", "ACC69617"); await wait(900);
  const kz = await text("crypto-block"); ok("KZ: " + kz.slice(0, 90).replace(/\s+/g, " "), /Дәлел емес/.test(kz) && /кейін/.test(kz) && !/crypto\/|ui\//.test(kz)); await page.locator("#crypto-block").scrollIntoViewIfNeeded(); await shot("kz"); ok("KZ: раздел помещается", await inside("crypto-block"));
  await open("ACC79130"); ok("KZ без связей: " + await text("crypto-note"), await text("crypto-note") === "Бұл шотта байланыс табылмады."); await page.click("[data-lang=ru]"); await until("crypto-status", "Найдено связей");

  // Остальное работает и с загруженным крипто
  await page.evaluate(() => { window.print = () => { window.printed = document.getElementById("report").innerText; dispatchEvent(new Event("afterprint")); }; });
  await open("ACC72141"); await page.waitForSelector("#explain-text:not([hidden])"); ok("объяснение и основание", (await text("explain-text")).length > 50 && await page.locator("#evidence-rows .evidence-row").count() > 0);
  await page.locator("#evidence-rows .evidence-row").first().click(); ok("основание открыло переводы", await seen("transfers"));
  await page.click("#path"); await wait(1200); ok("«Показать путь» идёт", await seen("path-caption")); await page.keyboard.press("Escape");
  await page.click("#report-pdf"); await page.waitForFunction(() => window.printed); ok("PDF собран, раздела о крипто в нём нет", /ACC72141/.test(await page.evaluate(() => window.printed)) && !/КРИПТО|WALLET/i.test(await page.evaluate(() => window.printed)));
  const [file] = await Promise.all([page.waitForEvent("download"), page.click("#report-csv")]); ok("CSV: " + file.suggestedFilename(), file.suggestedFilename() === "trace_ACC72141.csv");
  await page.click("[data-mode=quality]"); await view("quality"); await page.click("#demo-labels"); await page.waitForSelector("#quality-result:not([hidden])"); ok("«Качество»", await text("precision") === "100%"); await page.click("[data-mode=main]"); await view("main");
  ok("разметка связи не стёрла", /: 3/.test(await text("crypto-status"))); ok("консоль чистая " + errors.join(" | "), !errors.length);

  // Свои файлы: два перевода ACC28017 из демо-файла, 02.11 и 14.11, и кошелёк с разметкой вместо номера
  const table = await page.evaluate(async () => (await (await fetch("demo.csv")).text()).split(/\r?\n/).map(l => l.split(",")).filter(r => r[2] === "ACC28017" && r[5] === "KZT").slice(0, 2));
  const evil = table.map((r, n) => `X${n},${r[1]},S,<img src=x onerror=alert(1)>,${r[4] / 500},USDT`); let alerts = 0; page.on("dialog", d => { alerts += 1; d.dismiss(); });
  await page.setInputFiles("#crypto-file", csv(evil)); await until("crypto-status", ": 1"); await page.click("#crypto-accounts [data-account=ACC28017]"); await until("card-account", "ACC28017"); await wait(900);
  ok("разметка в кошельке видна как текст", (await text("crypto-links")).includes("<img src=x onerror=alert(1)>") && !(await page.locator("#crypto-links img").count()) && !alerts); await page.locator("#crypto-block").scrollIntoViewIfNeeded(); await shot("text"); ok("длинный кошелёк помещается", await inside("crypto-block"));
  await page.setInputFiles("#crypto-file", csv(["1,2026-11-01,A,B,-5,USDT"])); await until("crypto-error", "Битых строк"); ok("плохой файл: причина названа, прошлые связи на месте: " + await text("crypto-skipped"), /: 1/.test(await text("crypto-status")) && /1 из 1.*отрицательная/.test(await text("crypto-skipped")) && await page.locator("#crypto-links table").count() === 1); await shot("bad");
  await page.setInputFiles("#crypto-file", { name: "x.csv", mimeType: "text/csv", buffer: Buffer.from("a,b\n1,2") }); await until("crypto-error", "не хватает колонок"); ok("неверные колонки названы", /from_wallet/.test(await text("crypto-error")));
  await page.setInputFiles("#crypto-file", csv(["1,2026-11-01 10:00:00,A,B,5,USDT"])); await until("crypto-status", "Связей не найдено"); ok("связей нет: " + await text("crypto-status"), await page.locator("#crypto-accounts button").count() === 0 && await text("crypto-error") === "" && await page.locator("#crypto-links table").count() === 0);
  ok("в консоли только отказы двум плохим файлам " + errors.join(" | "), errors.length === 2 && errors.every(e => /400/.test(e)));
  await page.click("#demo-crypto"); await until("crypto-status", ": 3"); await page.reload(); await view("main"); await until("crypto-status", ": 3"); ok("после перезагрузки страницы связи на месте", true);
  await page.click("#new-file"); await demo(); ok("новый банковский файл сбросил связи", await text("crypto-status") === "" && !(await seen("crypto-block")) && await page.locator("#crypto-accounts button").count() === 0);
  return out.join("\n");
}
