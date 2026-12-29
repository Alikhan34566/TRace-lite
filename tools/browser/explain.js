async page => {
  const out = [], errors = [], asked = [];
  page.on("console", m => { if (["error", "warning"].includes(m.type())) errors.push(m.text()); }); page.on("pageerror", e => errors.push("page: " + e.message));
  const ok = (n, v) => out.push((v ? "ok   " : "FAIL ") + n), text = id => page.locator("#" + id).innerText({ timeout: 1500 }).catch(() => "нет #" + id);
  const shown = id => page.locator("#" + id).isVisible(), size = page.viewportSize(), shot = n => page.screenshot({ path: `shots/explain-${n}-${size.width}.png` });
  const open = async a => { await page.fill("#command-input", a); await page.keyboard.press("Enter"); };
  const wait = ms => page.waitForTimeout(ms), cy = f => page.evaluate(`(() => { const cy = document.getElementById("graph")._cyreg.cy; return ${f}; })()`);
  // Ответ LLM подменяем: настоящих запросов здесь нет
  const LLM = { text: "Деньги прошли по кругу из 5 счетов за 29 ч 32 мин (шаги ①②③④⑤). Похоже на кольцо, требует проверки <img src=x>.", steps_used: [1, 2, 3, 4, 5], source: "gemini", evidence: [1, 2, 3, 4, 5].map(step => ({ step, tx_ids: ["TX" + step] })) };
  let reply = null, delay = () => 0;
  await page.route("**/explain?*", async r => { const url = r.request().url(), mine = reply; asked.push(url); await new Promise(d => setTimeout(d, delay(url))); mine ? await r.fulfill(mine) : await r.continue(); });
  const say = answer => { reply = { status: 200, contentType: "application/json", body: JSON.stringify(answer) }; };

  say(LLM); delay = () => 1500;
  await page.goto("BASE"); await page.click("#demo"); await page.waitForSelector("#upload-report:not([hidden])"); await page.click("#open-accounts"); await page.waitForSelector("#dossier:not([hidden])"); await wait(700);
  ok("ожидание: подпись и полосы", /готовим объяснение/i.test(await text("explain-wait")) && !(await shown("explain-text")));
  ok("досье и граф не ждут объяснения", (await text("card-score")) === "94" && await cy("cy.nodes().length") === 10); await shot("wait");
  await wait(1500); delay = () => 0;
  ok("текст LLM виден, ожидание ушло", /Деньги прошли по кругу/.test(await text("explain-text")) && !(await shown("explain-wait")));
  ok("источник: " + await text("explain-source"), /источник: gemini/i.test(await text("explain-source"))); ok("решает аналитик", /Решение принимает аналитик/.test(await text("explain-note")));
  ok("тег остался текстом", (await text("explain-text")).includes("<img src=x>") && !(await page.locator("#explain-text img").count()));
  const marks = page.locator("#explain-text button"); ok("плашки " + await marks.allInnerTexts(), (await marks.allInnerTexts()).join("") === "12345"); await shot("llm");
  ok("блок сразу под оценкой", await page.evaluate(() => document.getElementById("card-risk").nextElementSibling.id === "explain"));

  const hinted = () => cy(`cy.edges(".hinted").map(e => e.data("step")).join()`);
  if (await marks.count()) {
    await marks.nth(2).hover(); await wait(100); ok("наведение на 3: стрелка " + await hinted(), await hinted() === "3"); await shot("hint");
    await page.mouse.move(5, 5); await wait(100); ok("увели мышь: подсветки нет", await hinted() === "");
    await marks.nth(3).focus(); await wait(100); ok("фокус с клавиатуры: стрелка " + await hinted(), await hinted() === "4"); await page.focus("#list"); await wait(100); ok("фокус ушёл: подсветки нет", await hinted() === "");
    const graph = await page.locator("#graph").boundingBox(), mid = await cy(`cy.edges("[step = 2]")[0].renderedMidpoint()`);
    await page.mouse.move(graph.x + mid.x, graph.y + mid.y); await wait(150); ok("стрелка 2 подсветила плашку", (await page.locator("#explain-text .hinted").allInnerTexts()).join() === "2");
    await page.mouse.move(5, 5); await wait(150); ok("ушли со стрелки: плашка обычная", !(await page.locator("#explain-text .hinted").count()));
  } else ok("плашки и стрелки связаны", false);

  const before = asked.length; await page.locator("#threshold").fill("90"); await wait(500); await page.click("#reset"); await wait(300); ok("порог не спрашивает объяснение заново", asked.length === before);
  reply = null; await open("ACC79130"); await wait(900);
  ok("шаблон с сервера: " + await text("explain-source"), /источник: шаблон/i.test(await text("explain-source")) && /25 \(шаг/.test(await text("explain-text"))); await shot("template");
  ok("длинный текст виден без прокрутки", await page.evaluate(() => { const a = document.getElementById("explain-note")?.getBoundingClientRect(), b = document.getElementById("dossier").getBoundingClientRect(); return Boolean(a?.height) && a.bottom <= b.bottom; }));
  if (await marks.count()) { await marks.nth(0).hover(); await wait(100); const lit = await cy(`cy.edges(".hinted").length`), all = await cy(`cy.edges("[step = 1]").length`); ok(`шаг 1 дропа: стрелок ${lit} из ${all}`, lit > 5 && lit === all); await page.mouse.move(5, 5); }
  await open("ACC96277"); await wait(700); ok("без признаков: спокойный текст", /признаков у счёта ACC96277 не найдено/.test(await text("explain-text")));

  // Первый ответ приходит позже второго
  delay = url => url.includes("ACC72141") ? 1200 : 0; await open("ACC72141"); await wait(250); await open("ACC28017"); await wait(1700);
  ok("поздний ответ отброшен", (await text("card-account")) === "ACC28017" && /ACC23087/.test(await text("explain-text"))); delay = () => 0;
  await page.click("[data-lang=kz]"); await wait(700); ok("KZ: новый текст", /бөлшектеуге ұқсайды/.test(await text("explain-text")) && /үлгі/i.test(await text("explain-source"))); await shot("kz");
  await page.click("[data-lang=ru]"); await wait(500);
  const clean = errors.length; ok("консоль чистая " + errors.join("; ").slice(0, 100), clean === 0);

  reply = { status: 500, contentType: "application/json", body: '{"code":"internal_error"}' }; await open("ACC72141"); await wait(600);
  ok("ошибка: " + await text("explain-error"), /Внутренняя ошибка сервера/.test(await text("explain-error")) && await page.locator("#dossier").isVisible() && await page.locator("#notice").isHidden()); await shot("error");
  say({ ...LLM, source: "groq" }); await page.locator("#explain-retry").click({ timeout: 1500 }).catch(() => {}); await wait(400); ok("«Повторить»: " + await text("explain-source"), /groq/i.test(await text("explain-source")) && !(await shown("explain-error")));
  // Настоящий длинный текст: «Причины» под ним не прыгают, плашки со скобкой не рвутся ни при какой ширине
  reply = null; delay = () => 900; const reasonsAt = () => page.evaluate(() => Math.round(document.getElementById("reasons").getBoundingClientRect().top));
  await open("ACC79130"); await wait(600); await open("ACC72141"); await wait(600); const early = await reasonsAt(); await wait(1400); delay = () => 0;
  const jump = Math.abs(await reasonsAt() - early); ok(`текст пришёл, «Причины» сдвинулись на ${jump} px`, jump <= 50);
  const torn = []; for (const width of [1280, 1366, 1440, 1600, 1700, 1920]) {
    await page.setViewportSize({ width, height: 900 }); await wait(150); if (width === 1920) await shot("wide");
    if (await page.evaluate(() => {
      const rows = [...document.querySelectorAll("#explain-text .step-row")]; // каждая группа плашек вместе со скобкой после неё
      return rows.length !== 3 || rows.some(row => row.getClientRects().length !== 1 || !/\)[.,]?$/.test(row.textContent));
    })) torn.push(width);
  }
  ok("плашки и скобка на одной строке, порвано при ширине: " + (torn.join() || "нет"), !torn.length); await page.setViewportSize(size); await wait(200);
  await page.focus("#list"); await page.keyboard.press("Escape"); await wait(100); ok("Esc закрыл счёт вместе с объяснением", await page.locator("#dossier").isHidden() && !(await page.locator("#explain-text").textContent({ timeout: 1000 }).catch(() => "есть")));
  ok("помещается по ширине", await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)); ok("без пропусков в текстах", !/undefined|null|ui\/|\{/.test(await page.locator("body").innerText()));
  return out.join("\n");
}
