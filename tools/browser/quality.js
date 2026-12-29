async page => {
  const out = [], errors = [], size = page.viewportSize();
  page.on("console", m => { if (["error", "warning"].includes(m.type())) errors.push(m.text()); }); page.on("pageerror", e => errors.push("page: " + e.message));
  const ok = (n, v) => out.push((v ? "ok   " : "FAIL ") + n), wait = ms => page.waitForTimeout(ms), view = v => page.waitForSelector(`body[data-view=${v}]`);
  const text = id => page.locator("#" + id).innerText(), seen = id => page.locator("#" + id).isVisible(), shot = n => page.screenshot({ path: `shots/quality-${n}-${size.width}.png`, fullPage: true });
  const slide = async (id, value) => { await page.locator("#" + id).fill(String(value)); await wait(600); };
  const fits = async n => ok(`${n}: нет прокрутки вбок`, await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  const mode = async m => { await page.click(`[data-mode=${m}]`); await view(m); };
  const labels = async f => { await page.setInputFiles("#labels-file", f); await wait(500); };

  await page.goto("BASE"); await view("upload"); ok("до загрузки переключателя нет", !(await page.locator(".modes").isVisible()));
  await page.click("#demo"); await page.waitForSelector("#upload-report:not([hidden])"); await page.click("#open-accounts"); await page.waitForSelector("#dossier:not([hidden])"); await wait(1500); await shot("main"); await fits("расследование");
  await mode("quality"); ok("без разметки: фраза и две кнопки", await seen("quality-empty") && await seen("choose-labels") && await seen("demo-labels") && !(await seen("quality-result"))); await shot("empty");
  await page.click("#demo-labels"); await page.waitForSelector("#quality-result:not([hidden])");
  ok(`порог 70: ${await text("precision")}, ${await text("recall")}, ${await text("quality-count")}`, await text("precision") === "100%" && await text("recall") === "55,6%" && await text("quality-count") === "Из 5 помеченных 5 подозрительные, найдено 5 из 9.");
  ok("пропущены 4 счёта", await page.locator("#missed tr").count() === 4 && /ACC69617\s+42\s+Рост оборота, Веер\s+Веер наружу/.test(await text("missed"))); ok("лишних тревог нет: " + await text("false-alarms-note"), !(await seen("false-alarms-box")));
  ok("подпись о синтетике", (await text("quality")).includes("Посчитано на синтетических данных. На реальных результат может отличаться")); await shot("ru"); await fits("качество RU");
  await slide("quality-threshold", 15); ok("порог 15: " + await text("quality-count"), /ACC49736/.test(await text("false-alarms")) && await text("recall") === "100%" && await seen("false-alarms-box") && !(await seen("missed-box"))); await shot("alarms");
  await slide("quality-threshold", 100); ok("никто не помечен: прочерк", await text("precision") === "—" && await text("recall") === "0%");
  await slide("quality-threshold", 0); ok("длинный список обрезан: " + await text("false-alarms-note"), /Показаны 500 из 1.098/.test(await text("false-alarms-note")));
  await slide("quality-threshold", 45); await mode("main"); ok("порог общий: качество → список", await page.inputValue("#threshold") === "45" && await text("threshold-value") === "45" && await page.locator("#tiles [data-filter=red] b").innerText() === "6");
  await slide("threshold", 70); await mode("quality"); ok("порог общий: список → качество", await page.inputValue("#quality-threshold") === "70" && await text("recall") === "55,6%");
  ok("консоль чистая " + errors.join(" | "), !errors.length);
  await page.setInputFiles("#labels-file", { name: "bad.csv", mimeType: "text/csv", buffer: Buffer.from("a,b\n1,2") }); await wait(500); ok("неверные колонки: " + await text("labels-error-text"), /main_account, is_suspicious, scheme/.test(await text("labels-error-text")) && await text("recall") === "55,6%"); await shot("error");
  const rows = ["main_account,is_suspicious,scheme", "ACC72141,1,<img src=x>", "ACC79130,0,ok", "GHOST,1,drop", "ACC16545,1,own", "ACC28017,да,drop", "ACC1,0,", "ACC2,0,"];
  await labels({ name: "own.csv", mimeType: "text/csv", buffer: Buffer.from(rows.join("\n")) }); ok("своя разметка: " + await text("labels-skipped") + " " + await text("not-in-data"), /1 из 7.*0 или 1/.test(await text("labels-skipped")) && /: 3\./.test(await text("not-in-data")) && !(await seen("labels-error")) && /ACC79130/.test(await text("false-alarms")) && /own/.test(await text("missed")));
  await slide("quality-threshold", 95); ok("название схемы из файла видно как текст", (await text("missed")).includes("<img src=x>") && !(await page.locator("#quality img").count())); await slide("quality-threshold", 70);
  await page.click("#demo-labels"); await wait(500); await page.click("[data-lang=kz]"); await wait(400); ok("KZ: " + await text("quality-count"), /күдікті/.test(await text("quality-count")) && !/quality\/|rule_names\/|schemes\/|ui\//.test(await text("quality"))); await shot("kz"); await fits("качество KZ"); await page.click("[data-lang=ru]"); await wait(400);
  await page.click("#missed button[data-account=ACC69617]"); await view("main"); await wait(1500); ok("клик по пропуску открыл " + await text("card-account"), await text("card-account") === "ACC69617" && await page.locator("#graph").isVisible()); await shot("opened");
  ok("в консоли только отказ неверному файлу " + errors.join(" | "), errors.length === 1 && /400/.test(errors[0])); // так Chrome пишет ответ 400
  await page.reload(); await view("main"); await wait(500); await mode("quality"); ok("после перезагрузки страницы разметка на месте", await seen("quality-result")); await mode("main");
  await page.route("**/api/metrics*", r => r.abort()); await page.click("[data-mode=quality]"); await wait(400); ok("обрыв: сообщение, экран прежний", await seen("notice") && await page.locator("#main").isVisible()); await page.unroute("**/api/metrics*"); await page.click("#notice .retry"); await view("quality"); ok("«Повторить» открыло качество", !(await seen("notice")) && await seen("quality-result"));
  await mode("main"); await page.click("#new-file"); await page.click("#demo"); await page.waitForSelector("#upload-report:not([hidden])"); await page.click("#open-accounts"); await view("main"); await wait(500); await mode("quality"); ok("новый файл сбросил разметку", await seen("quality-empty") && !(await seen("quality-result")));
  // Медленная связь: на экране числа последнего запроса, а не того, чей ответ пришёл последним
  const slow = async (ms, only = Infinity) => { let n = 0; await page.route("**/api/metrics*", async r => { const response = await r.fetch(); if (n++ < only) await wait(ms); await r.fulfill({ response }); }); };
  const own = body => ({ name: "own.csv", mimeType: "text/csv", buffer: Buffer.from("main_account,is_suspicious,scheme\n" + body) });
  await labels(own("ACC69617,true,a")); ok("отказ с причиной: " + await text("labels-skipped"), await seen("labels-error") && /1 из 1.*0 или 1: 1/.test(await text("labels-skipped")));
  await page.route("**/api/labels", r => r.fulfill({ status: 400, json: { code: "too_many_rows", max_rows: 50000 } })); await labels(own("A,1,a")); await page.unroute("**/api/labels"); ok("разметка велика: " + await text("labels-error-text"), /одной строке на счёт/.test(await text("labels-error-text")));
  await slow(1000, 1); await labels(own("ACC69617,1,a")); await page.click("#demo-labels"); await wait(1800); ok("две разметки подряд: " + await text("quality-count"), /найдено 5 из 9/.test(await text("quality-count"))); await page.unroute("**/api/metrics*");
  await mode("main"); await slow(1000); await page.evaluate(() => { document.querySelector("[data-mode=quality]").click(); const s = document.getElementById("threshold"); setTimeout(() => { s.value = 15; s.dispatchEvent(new Event("input")); }, 50); });
  await view("quality"); await wait(2500); ok("порог сдвинут, пока экран открывался: " + await text("quality-count"), await page.inputValue("#quality-threshold") === "15" && /найдено 9 из 9/.test(await text("quality-count"))); await page.unroute("**/api/metrics*");
  await slow(6000); await slide("quality-threshold", 70); await mode("main"); await page.click("#new-file"); await page.click("#demo"); await page.waitForSelector("#upload-report:not([hidden])"); await page.click("#open-accounts"); await view("main"); await wait(6500); await page.unroute("**/api/metrics*"); await mode("quality"); ok("старые метрики не пришли к новому файлу", await seen("quality-empty") && !(await seen("quality-result")));
  return out.join("\n");
}
