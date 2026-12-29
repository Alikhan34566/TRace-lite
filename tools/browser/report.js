async page => {
  const out = [], errors = [], alerts = [], size = page.viewportSize();
  page.on("console", m => { if (["error", "warning"].includes(m.type())) errors.push(m.text()); }); page.on("pageerror", e => errors.push("page: " + e.message)); page.on("dialog", d => { alerts.push(d.message()); d.dismiss(); });
  const ok = (n, v) => out.push((v ? "ok   " : "FAIL ") + n), wait = ms => page.waitForTimeout(ms), key = k => page.keyboard.press(k);
  const text = id => page.locator("#" + id).innerText({ timeout: 1500 }).catch(() => "нет #" + id), seen = id => page.locator("#" + id).isVisible(), plain = s => s.replace(/\s+/g, " ").trim();
  const asked = []; page.on("request", r => { if (/\/explain\?/.test(r.url())) asked.push(r.url()); });
  const open = async a => { await page.fill("#command-input", a); await key("Enter"); await page.waitForFunction(name => document.getElementById("card-account").textContent === name && !document.getElementById("explain-text").hidden, a); await wait(300); };
  const load = async button => { await button(); await page.waitForSelector("#upload-report:not([hidden])"); await page.click("#open-accounts"); await page.waitForSelector("#dossier:not([hidden])"); await wait(1500); };
  // Окно печати автомату недоступно: window.print только отмечает вызов, а PDF создаёт тот же движок Chrome
  await page.addInitScript(() => { window.printed = 0; window.print = () => { window.printed += 1; }; });
  const printing = () => page.waitForFunction(() => document.body.classList.contains("printing")), done = () => page.evaluate(() => dispatchEvent(new Event("afterprint")));
  const screen = () => page.evaluate(() => ["card-account", "card-score", "card-level", "explain-text", "trail-count", "threshold-value"].map(id => document.getElementById(id).textContent).join("|"));
  const colors = () => page.evaluate(() => { const { cy } = document.getElementById("graph")._cyreg; return JSON.stringify([cy.nodes()[0].style("color"), cy.nodes()[0].style("border-width"), cy.edges()[0].style("line-color"), cy.zoom(), cy.pan(), cy.nodes().map(n => n.position())]); });
  const sheet = () => page.evaluate(() => { const r = document.getElementById("report"), q = s => [...r.querySelectorAll(s)]; return { text: r.textContent, reasons: q(".reasons li").map(x => x.textContent), rows: q("tbody tr").map(x => [...x.cells].map(c => c.textContent)), image: q("img").map(x => [x.src.slice(0, 22), x.naturalWidth])[0], ids: q("[id]").length, images: q("img").length }; });

  await page.goto("BASE"); await page.waitForSelector("body[data-view=upload]"); await load(() => page.click("#demo"));
  await page.focus("#list"); await key("Escape"); ok("счёт не выбран: кнопок нет", !(await seen("report-pdf")) && !(await seen("report-csv")));
  for (const [name, account, file] of [["ring", "ACC72141"], ["structuring", "ACC28017"], ["transit", "ACC20000", "transit.csv"]]) {
    if (file) { await page.click("#new-file"); await load(() => page.setInputFiles("#file", file)); }
    for (const lang of ["ru", "kz"]) {
      await page.click(`[data-lang=${lang}]`); await open(account); await wait(2200); // анимации закончились: сравниваем готовый экран
      const api = await page.evaluate(a => fetch(`api/accounts/${a}/explain`).then(r => r.json()), account), before = await screen(), look = await colors(), reasons = await page.locator("#reasons li, #extras li").evaluateAll(all => all.map(x => x.textContent)), calls = asked.length;
      if (lang === "ru") await page.click("#report-pdf"); else { await page.focus("#report-pdf"); await key("Enter"); }
      await printing(); const paper = await sheet();
      await page.pdf({ path: `shots/${name}-${lang}.pdf`, preferCSSPageSize: true });
      ok(`${name} ${lang}: оценка, причины и объяснение как на экране`, paper.text.includes(account) && paper.text.includes(before.split("|")[1] + " / 100 · " + before.split("|")[2]) && paper.reasons.join() === reasons.join() && paper.text.includes(before.split("|")[3]));
      ok(`${name} ${lang}: переводов ${paper.rows.length}, те же`, paper.rows.map(r => r[0]).join() === api.evidence.flatMap(one => one.tx_ids).join() && paper.rows.length > 0);
      ok(`${name} ${lang}: пометки, граф ${paper.image}`, (lang === "ru" ? /^ЧЕРНОВИК\. Требует проверки аналитиком.*Синтетические данные$/s : /^ЖОБА\..*Синтетикалық деректер$/s).test(paper.text) && paper.image[1] > 300 && !paper.ids && !/report\/|ui\/|undefined|\{/.test(paper.text));
      await done(); const back = await screen(), again = await colors(); ok(`${name} ${lang}: экран вернулся${back === before ? "" : " ТЕКСТ " + back.slice(0, 200)}${again === look ? "" : " ГРАФ " + look.slice(0, 160) + " / " + again.slice(0, 160)}`, back === before && again === look && await page.evaluate(() => !document.querySelector(".printing, .paper, #report *") && document.title === "TRACE Lite") && asked.length === calls);
      if (file && lang === "ru") ok("тег остался текстом", paper.rows[0][0] === "<img src=x onerror=alert(1)>" && paper.images === 1 && !alerts.length);
    }
    await page.click("[data-lang=ru]"); await wait(400);
  }
  // Скачивание CSV, в том числе с клавиатуры
  await page.focus("#report-csv"); const [file] = await Promise.all([page.waitForEvent("download"), key("Enter")]); ok("CSV: " + file.suggestedFilename(), file.suggestedFilename() === "trace_ACC20000.csv");
  // Экран после печати живой
  await page.click("#new-file"); await load(() => page.click("#demo")); await open("ACC72141"); await wait(2000); await page.click("#report-pdf"); await printing(); await page.pdf({ path: "shots/after.pdf" }); await done(); await wait(300);
  await key("p"); await wait(1500); ok("после печати «Показать путь»: " + await text("path-caption"), /①|②/.test(await text("path-caption"))); await page.click("#report-pdf"); await printing(); ok("печать посреди показа убрала его", !(await page.locator(".path-layer").count())); await done();
  await page.focus("#list"); await key("t"); ok("после печати стрелки: " + await text("transfers-title"), /→/.test(await text("transfers-title"))); await key("Escape");
  await open("ACC79130"); ok("после печати открылся другой счёт", await text("card-account") === "ACC79130" && await page.evaluate(() => document.getElementById("graph")._cyreg.cy.nodes().length > 5));
  // Объяснение ещё грузится: ждём его, второй раз не спрашиваем
  await open("ACC69617"); await page.click("#report-pdf"); await printing(); ok("длинный отчёт: строк " + (await sheet()).rows.length, (await sheet()).rows.length === 69); await page.pdf({ path: "shots/long-ru.pdf", preferCSSPageSize: true }); await done();
  let calls = asked.length, count = await page.evaluate(() => window.printed); await page.route("**/explain?*", async r => { await wait(1500); await r.continue(); });
  await page.fill("#command-input", "ACC28017"); await key("Enter"); await wait(500); await page.click("#report-pdf"); await wait(200); ok("ждём объяснение: " + await text("report-status"), /Ждём объяснение/.test(await text("report-status")) && !(await page.locator(".printing").count())); await printing();
  ok("дождались: объяснение в отчёте, запрос один", (await sheet()).text.includes(await page.locator("#explain-text").textContent()) && asked.length === calls + 1 && await page.evaluate(() => window.printed) === count + 1); await done();
  await page.fill("#command-input", "ACC72141"); await key("Enter"); await wait(400); await page.click("#report-pdf"); await page.fill("#command-input", "ACC69617"); await key("Enter"); await wait(2500); ok("пока ждали, счёт сменили: печати нет", await page.evaluate(() => window.printed) === count + 1 && !(await text("report-status")).trim()); await page.unroute("**/explain?*");
  // Сразу после выбора счёта или языка, а ответ ещё в пути: отчёт о новом, а не о том, что пока на экране
  const heading = () => page.evaluate(() => document.querySelector("#report h1").textContent), slow = (url, ms) => page.route(url, async r => { const response = await r.fetch(); await wait(ms); await r.fulfill({ response }).catch(() => {}); }); // маршрут могли уже снять
  await open("ACC79130"); await slow("**/api/accounts/ACC72141", 700); await page.fill("#command-input", "ACC72141"); await key("Enter"); await wait(100); await page.click("#report-pdf"); await printing(); ok("счёт ещё открывается, PDF: " + await heading(), /ACC72141/.test(await heading())); await done();
  await open("ACC79130"); await page.fill("#command-input", "ACC72141"); await key("Enter"); await wait(100); const [fresh] = await Promise.all([page.waitForEvent("download"), page.click("#report-csv")]); ok("счёт ещё открывается, CSV: " + fresh.suggestedFilename(), fresh.suggestedFilename() === "trace_ACC72141.csv"); await page.unroute("**/api/accounts/ACC72141");
  await open("ACC72141"); await slow("**/i18n/kz.json", 600); await page.click("[data-lang=kz]"); await wait(100); await page.click("#report-pdf"); await printing(); const kz = (await sheet()).text; ok("язык ещё грузится: " + kz.slice(0, 30), /^ЖОБА/.test(kz) && /ұқсайды/.test(kz) && !/Счёт|Причины|Похоже/.test(kz)); await done(); await page.unroute("**/i18n/kz.json"); await page.click("[data-lang=ru]"); await wait(800);
  // Лист говорит, чего на графе нет
  await open("ACC79130"); const note = await text("trail-note"); await page.click("#report-pdf"); await printing(); let paper = (await sheet()).text; ok("пометка под графом есть в отчёте: " + note, note.length > 5 && paper.includes(note) && !/фильтр/.test(paper)); await done();
  await page.click("#filter"); await page.locator("#roles input").nth(1).click(); await page.click("#report-pdf"); await printing(); ok("скрытая роль: в отчёте сказано про фильтр", /фильтр/.test((await sheet()).text)); await done();
  ok("консоль чистая " + errors.join("; "), !errors.length);
  // Счёт не открылся: старый отчёт не подсовываем
  count = await page.evaluate(() => window.printed); await page.route("**/api/accounts/ACC28017", async r => { await wait(500); await r.abort(); }); await page.fill("#command-input", "ACC28017"); await key("Enter"); await wait(100); await page.click("#report-pdf"); await wait(1200); ok("счёт не открылся: печати нет, сообщение есть", await page.evaluate(() => window.printed) === count && await seen("notice")); await page.unroute("**/api/accounts/ACC28017");
  await page.route("**/explain?*", r => r.fulfill({ status: 500, contentType: "application/json", body: '{"code":"internal_error"}' })); await page.fill("#command-input", "ACC79130"); await key("Enter"); await wait(600); await page.click("#report-pdf"); await printing(); ok("объяснения нет: в отчёте сказано почему", /Объяснение не загрузилось: Внутренняя ошибка/.test((await sheet()).text)); ok("и что переводов нет", /Переводы не загрузились/.test((await sheet()).text)); await done(); await page.unroute("**/explain?*");
  await page.evaluate(() => { document.getElementById("graph")._cyreg.cy.png = () => { throw new Error("нет картинки"); }; }); count = await page.evaluate(() => window.printed); await page.click("#report-pdf"); await wait(500);
  ok("картинка не вышла: экран тёмный, есть сообщение: " + await text("report-status"), /не получилось/i.test(await text("report-status")) && await page.evaluate(() => window.printed) === count && await page.evaluate(() => !document.documentElement.classList.contains("paper")));
  await page.context().clearCookies(); await page.click("#report-csv"); await wait(500); ok("CSV без сессии: понятный экран загрузки", await page.evaluate(() => document.body.dataset.view) === "upload");
  return out.join("\n");
}
