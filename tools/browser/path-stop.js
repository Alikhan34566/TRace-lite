async page => {
  const out = [], errors = [];
  page.on("console", m => { if (["error", "warning"].includes(m.type())) errors.push(m.text()); }); page.on("pageerror", e => errors.push("page: " + e.message));
  const ok = (n, v) => out.push((v ? "ok   " : "FAIL ") + n), wait = ms => page.waitForTimeout(ms), size = page.viewportSize(), shot = n => page.screenshot({ path: `shots/path-${n}-${size.width}.png` });
  const text = id => page.locator("#" + id).innerText({ timeout: 1000 }).catch(() => "нет #" + id), key = k => page.keyboard.press(k);
  const open = async (a, ms = 2600) => { await page.fill("#command-input", a); await key("Enter"); await wait(ms); };
  const away = async () => { await page.mouse.move(5, 5); await wait(80); }, graph = () => page.locator("#graph").screenshot();
  const cy = f => page.evaluate(`(() => { const cy = document.getElementById("graph")._cyreg.cy; return ${f}; })()`);
  // Что осталось от показа на экране: слой, классы, подпись, подсветка
  const left = () => page.evaluate(() => { const cy = document.getElementById("graph")._cyreg?.cy; return [document.querySelectorAll(".path-layer").length, cy && !cy.destroyed() ? cy.elements(".off, .path, .running, .lit").length : 0, document.querySelectorAll(".step-mark.playing").length, document.getElementById("path-caption")?.hidden === false ? 1 : 0].join(); });
  const clean = async name => ok(`${name}: ничего не застряло (${await left()})`, await left() === "0,0,0,0");
  const until = async (match, ms = 9000) => { for (let at = 0; at < ms; at += 40) { if (match.test(await text("path-caption"))) return true; await wait(40); } return false; };
  const start = async () => { await key("p"); await until(/①/, 1500); };

  await page.goto("BASE"); await page.click("#demo"); await page.waitForSelector("#upload-report:not([hidden])"); await page.click("#open-accounts"); await page.waitForSelector("#dossier:not([hidden])"); await wait(2800); await away(); await page.focus("#list");
  if (!(await page.locator("#path").count())) return out.concat("FAIL нет кнопки «Показать путь»").join("\n");
  // Всё, что перерисовывает граф, останавливает показ
  for (const [name, act, undo] of [
    ["другой счёт", () => open("ACC29257", 300)], ["язык KZ", () => page.click("[data-lang=kz]"), () => page.click("[data-lang=ru]")],
    ["новый файл", () => page.click("#new-file"), () => page.click("#back")], ["размер окна", () => page.setViewportSize({ width: size.width - 80, height: size.height - 40 }), () => page.setViewportSize(size)],
    ["раскладка", () => page.click("#layout"), () => page.click("#layout")], ["фильтр", () => page.click("#filter"), () => page.click("#filter")], ["таблица переводов", () => key("t"), () => key("Escape")]]) {
    await open("ACC72141", 900); await start(); await wait(350); const going = await left(); await act(); await wait(350); ok(`${name}: показ шёл`, !going.startsWith("0")); await clean(name); if (undo) { await undo(); await wait(300); }
  }
  await open("ACC72141", 100); await key("p"); await wait(500); ok("P сразу после открытия: банкнот нет", !(await page.locator(".flying").count())); await key("Escape"); await wait(100); ok("стрелки снова яркие", await cy(`cy.edges().every(e => +e.style("opacity") === 1)`));
  await open("ACC72141", 900); for (let n = 0; n < 5; n++) await key("p"); await wait(200); await open("ACC30496", 900); await clean("5 раз P и смена счёта"); ok("консоль чистая " + errors.join("; ").slice(0, 160), !errors.length);

  // Роль «Источник» спрятана фильтром: у последнего шага кольца нет ни стрелки, ни получателя
  await open("ACC72141", 900); await page.click("#filter"); await page.locator("#roles input").first().click(); await page.click("#filter"); await page.focus("#list"); await start(); ok("спрятана роль: показ дошёл до конца", await until(/вернулись к ACC16545/)); await wait(200);
  ok("спрятанный счёт не отмечен, кнопка «Повторить»", !(await page.locator(".path-layer .home").count()) && /повторить/i.test(await text("path"))); await key("Escape"); await clean("спрятана роль"); ok("без ошибок " + errors.join("; ").slice(0, 120), !errors.length); errors.length = 0;

  // Масштаб посреди бега: точка остаётся на стрелке
  await open("ACC72141"); await start(); await wait(300); await key(" "); const box = await page.locator("#graph").boundingBox(); await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2); await page.mouse.wheel(0, -240); await wait(300);
  const off = await page.evaluate(() => { const d = document.querySelector(".path-layer .dot"); if (!d) return 99; const b = d.getBoundingClientRect(), g = document.getElementById("graph").getBoundingClientRect(), e = document.getElementById("graph")._cyreg.cy.edges("[step = 1]")[0], p = e.renderedSourceEndpoint(), q = e.renderedTargetEndpoint(), x = b.x + b.width / 2 - g.x - p.x, y = b.y + b.height / 2 - g.y - p.y; return Math.abs(x * (q.y - p.y) - y * (q.x - p.x)) / Math.hypot(q.x - p.x, q.y - p.y); });
  ok(`после масштаба точка в ${off.toFixed(1)} px от стрелки`, off <= 2); await key("Escape"); await away();

  // Текст приходит посреди показа
  await page.route("**/explain?*", async r => { await new Promise(d => setTimeout(d, 2000)); await r.continue().catch(() => {}); }); await page.click("#new-file"); await page.click("#demo"); await page.waitForSelector("#upload-report:not([hidden])"); await page.click("#open-accounts"); await wait(900); await start(); await wait(300);
  ok("текста ещё нет, показ идёт", /①/.test(await text("path-caption")) && !(await page.locator(".step-mark").count())); await wait(1500); ok("текст пришёл: плашка горит", (await page.locator(".step-mark.playing").count()) > 0); await key("Escape"); await page.unroute("**/explain?*");

  // Настройку «меньше движения» включили посреди бега
  await open("ACC72141", 900); await start(); await wait(300); const ran = await page.locator(".path-layer .dot").count(); await page.emulateMedia({ reducedMotion: "reduce" }); await wait(100); ok("меньше движения посреди бега: точка исчезла", ran === 1 && !(await page.locator(".path-layer .dot").count()) && /①/.test(await text("path-caption"))); ok("меньше движения посреди бега: показ идёт дальше", await until(/②/, 3000)); await key("Escape"); await clean("смена настройки"); await page.emulateMedia({ reducedMotion: "no-preference" });

  // Меньше движения
  await page.emulateMedia({ reducedMotion: "reduce" }); await open("ACC72141", 500); await start(); await wait(300); ok("меньше движения: точки нет, шаг виден", !(await page.locator(".path-layer .dot").count()) && await cy(`cy.edges(".lit").length`) === 1); await shot("still"); ok("меньше движения: шаги сменяются", await until(/③/, 4000)); await key(" "); await key("ArrowRight"); ok("меньше движения: → работает", /④/.test(await text("path-caption"))); await key("Escape"); await clean("меньше движения"); await page.emulateMedia({ reducedMotion: "no-preference" });

  // Номера по 40 знаков, оба языка
  await page.click("#new-file"); await page.setInputFiles("#file", "ring40.csv"); await page.waitForSelector("#upload-report:not([hidden])"); await page.click("#open-accounts"); await wait(1500);
  for (const lang of ["ru", "kz"]) { await page.click(`[data-lang=${lang}]`); await wait(500); const tall = await cy("cy.height()"); await page.focus("#list"); await start(); await until(/②/, 3000); const lines = await page.evaluate(() => { const c = document.getElementById("path-caption"); return c ? Math.round(c.getBoundingClientRect().height / parseFloat(getComputedStyle(c).lineHeight) * 10) / 10 : 9; }); ok(`${lang}, 40 знаков: строк ${lines}, граф не сжался: ${await text("path-caption")}`, lines <= 2.5 && await cy("cy.height()") === tall); await key("Escape"); }
  ok("kz: подсказки помещаются", await page.evaluate(() => { const h = document.querySelector(".hints"); return h.scrollWidth <= h.clientWidth; })); ok("в конце консоль чистая " + errors.join("; ").slice(0, 160), !errors.length);
  return out.join("\n");
}
