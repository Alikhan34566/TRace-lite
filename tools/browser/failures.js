async page => {
  const out = [], alerts = []; page.on("dialog", d => { alerts.push(d.message()); d.dismiss(); });
  const ok = (n, v) => out.push((v ? "ok   " : "FAIL ") + n), text = id => page.locator("#" + id).innerText(), view = v => page.waitForSelector(`[data-view=${v}]`);
  const file = async f => { await page.setInputFiles("#file", f); await page.waitForTimeout(700); };
  await page.goto("BASE"); await view("upload");
  await file("badcols.csv"); ok("нет колонок: " + (await text("upload-error-text")).slice(0, 70), /timestamp, from_account, to_account, amount/.test(await text("upload-error-text"))); ok("ссылка на пример", await page.locator("#example-link").isVisible()); await page.screenshot({ path: "shots/live-badcols.png" });
  await file("dupcols.csv"); ok("тег в колонке виден как текст", (await text("upload-error-text")).includes("<img src=x"));
  await file("broken.csv"); ok("битых много: " + await text("upload-error-text"), /2 из 3/.test(await text("upload-error-text"))); 
  const [d] = await Promise.all([page.waitForEvent("download"), page.click("#refused-link")]); ok("скачан " + d.suggestedFilename(), d.suggestedFilename() === "skipped.csv");
  await file("odd.csv"); await page.click("#open-accounts"); await view("main"); await page.fill("#command-input", "KZ86125KZT5004100100-KZ86125KZT500410010"); await page.keyboard.press("Enter"); await page.waitForTimeout(700);
  ok("счёт из 40 знаков помещается", await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)); await page.screenshot({ path: "shots/live-long.png" });
  const box = await page.locator("#graph").boundingBox(), mid = await page.evaluate(() => document.getElementById("graph")._cyreg.cy.edges()[0].renderedMidpoint()); await page.mouse.click(box.x + mid.x, box.y + mid.y); await page.waitForTimeout(200);
  ok("валюта и дата без времени: " + (await text("transfers-rows")).trim(), /^0\d\.11\.2026\s+\d.000,5.USD$/.test((await text("transfers-rows")).trim()));
  ok("скрипты из файла не запустились", !alerts.length && !(await page.locator("img").count()));
  await page.click("#new-file"); await page.click("#demo"); await page.waitForSelector("#upload-report:not([hidden])"); await page.click("#open-accounts"); await page.waitForTimeout(500);
  await page.route("**/api/accounts/ACC72141", async r => { await new Promise(d => setTimeout(d, 1200)); await r.continue(); });
  await page.fill("#command-input", "ACC72141"); await page.keyboard.press("Enter"); await page.fill("#command-input", "ACC79130"); await page.keyboard.press("Enter"); await page.waitForTimeout(1900);
  ok("поздний ответ отброшен", (await text("card-account")) === "ACC79130" && /^31/.test(await text("trail-count")));
  await page.route("**/api/trail*", r => r.abort()); await page.fill("#command-input", "ACC28017"); await page.keyboard.press("Enter"); await page.waitForTimeout(400); ok("обрыв: в поиске открытый счёт", await page.inputValue("#command-input") === await text("card-account")); ok("обрыв: " + (await text("notice")).replace(/\s+/g, " "), /Сервер не отвечает/.test(await text("notice"))); await page.screenshot({ path: "shots/live-notice.png" });
  await page.unroute("**/api/trail*"); await page.click("#notice .retry"); await page.waitForTimeout(500); ok("«Повторить» открыло счёт", (await text("card-account")) === "ACC28017" && await page.locator("#notice").isHidden());
  await page.route("**/i18n/kz.json", r => r.abort()); await page.click("[data-lang=kz]"); await page.waitForTimeout(300); ok("язык не загрузился: сообщение", await page.locator("#notice").isVisible()); await page.unroute("**/i18n/kz.json"); await page.click("#notice .retry"); await page.waitForTimeout(400); ok("повтор сменил язык", (await text("h-list")).toLowerCase().includes("шоттар")); await page.click("[data-lang=ru]"); await page.waitForTimeout(300);
  await page.context().clearCookies(); await page.fill("#command-input", "ACC72141"); await page.keyboard.press("Enter"); await page.waitForTimeout(500);
  ok("сессия пропала: экран загрузки без пути назад", await page.evaluate(() => document.body.dataset.view === "upload" && document.getElementById("back").hidden));
  await page.context().addCookies([{ name: "trace_session", value: "old", url: "BASE" }]); await page.evaluate(() => localStorage.setItem("loaded", "1")); await page.reload(); await view("upload"); await page.waitForTimeout(200); ok("сессия истекла: " + (await text("upload-error-text")).slice(0, 40), /удалены/.test(await text("upload-error-text")));
  // Сервер перезапустился: у браузера id прошлого запуска
  for (const [lang, want] of [["ru", /Сервер перезапустился, загрузите файл ещё раз/], ["kz", /Сервер қайта іске қосылды/]]) {
    await page.click(`[data-lang=${lang}]`); await page.waitForTimeout(300); await page.context().addCookies([{ name: "trace_session", value: "00000000." + "x".repeat(43), url: "BASE" }]); await page.evaluate(() => localStorage.setItem("loaded", "1")); await page.reload(); await view("upload"); await page.waitForTimeout(300);
    ok(`${lang}: перезапуск: ` + await text("upload-error-text"), want.test(await text("upload-error-text")) && await page.locator("#choose").isVisible() && await page.locator("#demo").isVisible());
  }
  await page.click("[data-lang=ru]"); await page.waitForTimeout(200);
  // Сервер просыпается: вместо JSON страница посредника
  await page.evaluate(() => localStorage.setItem("loaded", "1")); await page.route("**/api/summary*", r => r.fulfill({ status: 503, contentType: "text/html", body: "<html>waking up" })); await page.reload(); await view("problem"); ok("503 без JSON: " + await text("problem-title"), /Сервер не отвечает/i.test(await text("problem-title")) && await page.locator("#problem .retry").isVisible()); await page.unroute("**/api/summary*"); await page.evaluate(() => localStorage.removeItem("loaded")); await page.reload(); await view("upload");
  // Демо-сервер: страница знает его предел и предупреждает, что анализ долгий
  await page.route("BASE", async r => { const a = await r.fetch(); await r.fulfill({ response: a, body: (await a.text()).replace('data-max-rows="50000"', 'data-max-rows="30000" data-demo') }); }); await page.reload(); await view("upload"); ok("демо-сервер: " + (await text("file-rules")), /30.000 строк/.test(await text("file-rules")));
  await page.route("**/api/upload", async r => { await new Promise(d => setTimeout(d, 900)); await r.continue(); }); await page.click("#demo"); await page.waitForTimeout(600); ok("демо-сервер: " + await text("checking"), /Анализируем 20.793 строки, на демо-сервере это может занять до минуты/i.test(await text("checking"))); await page.waitForSelector("#upload-report:not([hidden])"); await page.unroute("**/api/upload"); await page.unroute("BASE"); await page.reload(); await page.waitForTimeout(700); await page.click("#new-file");
  await page.route("**/api/upload", r => r.abort()); await page.click("#demo"); await page.waitForTimeout(700); ok("обрыв загрузки: сообщение", /Связь прервалась/.test(await text("upload-error-text")));
  await page.unroute("**/api/upload"); await page.route("**/api/upload", r => r.fulfill({ status: 502, body: "<html>bad gateway" })); await page.click("#demo"); await page.waitForTimeout(700); ok("502 без JSON: сообщение", /Связь прервалась/.test(await text("upload-error-text")));
  return out.join("\n");
}