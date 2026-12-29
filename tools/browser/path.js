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
  ok("кнопка: " + await text("path"), /показать путь/i.test(await text("path"))); ok("панель кнопок помещается", await page.evaluate(() => { const b = document.querySelector(".toolbar"); return b.scrollWidth <= b.clientWidth && document.documentElement.scrollWidth <= innerWidth; }));
  ok("подсказки внизу помещаются", await page.evaluate(() => { const h = document.querySelector(".hints"); return h.scrollWidth <= h.clientWidth && /путь.*пауза.*шаги/is.test(h.innerText); }));
  const before = await graph(), places = () => cy(`JSON.stringify(cy.nodes().map(n => n.position()).concat([cy.pan(), { z: cy.zoom() }]))`), still = await places(), height = await cy("cy.height()"); await shot("before");

  // Порядок, время и перерисовки: записывает сама страница
  await page.evaluate(() => {
    const cy = document.getElementById("graph")._cyreg.cy, log = window.pathLog = { writes: 0, steps: [], frames: [], renders: [], begin: performance.now() };
    const caption = document.getElementById("path-caption"); if (!caption) return;
    new MutationObserver(() => { log.writes += 1; const now = caption.textContent; if (now && now !== log.steps.at(-1)?.[0]) log.steps.push([now, performance.now() - log.begin]); }).observe(caption, { childList: true, characterData: true, subtree: true });
    cy.on("render", () => { const line = document.querySelector(".path-layer .grown"); if (!line) return; const gone = 1 - line.getAttribute("stroke-dashoffset") / line.getTotalLength(); log.seen = (log.seen ?? 0) + 1; if (gone > .02 && gone < .98) log.renders.push(gone); });
    let last = 0; const frame = now => { if (last) log.frames.push(now - last); last = now; if (now - log.begin < 7600) requestAnimationFrame(frame); }; requestAnimationFrame(frame);
  });
  await key("p"); await until(/①/, 1500); await wait(500); await shot("step1"); ok("кнопка во время показа: " + await text("path"), /пауза/i.test(await text("path"))); const wide = async () => (await page.locator("#path").boundingBox()).width, first = await wide();
  await until(/③/); await wait(420); const lit3 = await page.locator(".step-mark.playing").allInnerTexts(); await shot("step3"); ok("плашка шага 3 в тексте: " + lit3, lit3.length > 0 && lit3.every(x => x === "3"));
  ok("во время бега узлы на месте", await places() === still);
  ok("деньги вернулись: " + await text("path-caption"), await until(/вернулись к ACC16545 за 29\sч\s32\sмин/)); await wait(300); await shot("end");
  const log = await page.evaluate(() => window.pathLog), order = log.steps.map(([s]) => s[0]).join("");
  ok("порядок " + order, order === "①②③④⑤д"); ok(`подпись записана ${log.writes} раз`, log.writes === 6); ok(`конец через ${Math.round(log.steps.at(-1)?.[1])} мс`, log.steps.length === 6 && log.steps.at(-1)[1] < 8000);
  const slow = log.frames.sort((a, b) => a - b)[Math.floor(log.frames.length * .95)]; ok(`95% кадров короче ${Math.round(slow)} мс`, slow < 34); ok(`перерисовок графа посреди бега: ${log.renders.length}, на границах ${log.seen}`, log.renders.length === 0 && log.seen >= 4);
  ok("после конца путь подсвечен, лишнее гаснет", await cy(`cy.edges(".lit").length`) === 5 && await cy(`cy.elements(".off").length`) === 10); ok("кнопка в конце: " + await text("path"), /повторить/i.test(await text("path"))); ok(`кнопка не меняет ширину: ${first} и ${await wide()}`, await wide() === first);
  ok("граф не менял размер", await cy("cy.height()") === height);
  await key("Escape"); await wait(250); await clean("Esc"); await shot("after"); ok("граф точка в точку как до показа", (await graph()).equals(before)); ok("счёт ещё открыт", await text("card-account") === "ACC72141");

  // Управление
  await start(); await wait(250); await key(" "); const held = await text("path-caption"), dot = () => page.locator(".path-layer .dot").first().getAttribute("transform", { timeout: 1000 }).catch(() => "нет"), at = await dot(); await wait(1500);
  ok("пробел: пауза посреди бега", at !== "нет" && await dot() === at && await text("path-caption") === held && /продолжить/i.test(await text("path"))); await key(" "); ok("пробел: продолжить", await until(/②/, 2500));
  await key("ArrowRight"); ok("→ шаг 3 и пауза", /③/.test(await text("path-caption")) && /продолжить/i.test(await text("path"))); await key("ArrowLeft"); await key("ArrowLeft"); await key("ArrowLeft"); ok("← до первого и не дальше", /①/.test(await text("path-caption")) && await cy(`cy.edges(".lit").length`) === 1);
  for (let n = 0; n < 7; n++) await key("ArrowRight"); ok("→ после последнего: вывод и «Повторить»", /вернулись к ACC16545 за 29\sч\s32\sмин/.test(await text("path-caption")) && await cy(`cy.edges(".lit").length`) === 5);
  await page.focus("#graph"); await key("ArrowLeft"); ok("граф в фокусе: ← это шаг", /④/.test(await text("path-caption")) && !(await cy(`cy.nodes(".cursor").length`)));
  const slider = page.locator("#threshold"); await slider.focus(); const was = Number(await slider.inputValue()); await key("ArrowRight"); ok("на ползунке → двигает ползунок", Number(await slider.inputValue()) === was + 1 && /④/.test(await text("path-caption"))); await key("ArrowLeft"); await wait(300);
  await page.focus("#list"); await page.locator(".step-mark").last().hover(); await wait(100); ok("мышь на плашке во время показа чужой шаг не зажигает", !(await cy(`cy.edges(".hinted").length`)) && !(await page.locator(".step-mark.hinted").count())); await away();
  await slider.focus(); await key("Escape"); await clean("Esc на ползунке"); ok("Esc на ползунке: счёт открыт", await page.locator("#dossier").isVisible()); await page.focus("#list"); await start(); for (let n = 0; n < 3; n++) await key("ArrowRight");
  await page.focus("#command-input"); await page.fill("#command-input", ""); await page.keyboard.type("p p"); ok("в поиске p и пробел печатаются", await page.inputValue("#command-input") === "p p" && /④/.test(await text("path-caption"))); await page.fill("#command-input", ""); await page.focus("#list");
  await page.locator("#path").click({ timeout: 1000 }).catch(() => {}); ok("кнопка мышью продолжает", await until(/⑤/, 2500)); await page.focus("#list"); await key("Escape"); await clean("Esc после ручных шагов"); await key("Escape"); ok("второй Esc закрыл счёт", await page.locator("#dossier").isHidden());

  // Дроп: много точек сразу
  await open("ACC79130"); await start(); await wait(350); const dots = await page.locator(".path-layer .dot").count(); ok(`дроп: точек ${dots}, ${await text("path-caption")}`, dots === 8 && /25 отправителей → ACC79130/.test(await text("path-caption"))); await shot("drop"); ok("дроп: шаг 2", await until(/5 получателей.*обычно через 1\sч\s\d+\sмин/, 3000)); await wait(2000); ok("дроп дошёл до конца", /повторить/i.test(await text("path"))); await key("Escape");
  await start(); await page.click("#show-all"); await wait(300); await clean("показать всё");
  await open("ACC28017"); ok("без шагов: кнопки нет, P молчит", await page.locator("#path").isHidden() && (await key("p"), await wait(200), await left()) === "0,0,0,0");

  ok("консоль чистая " + errors.join("; ").slice(0, 160), !errors.length);
  return out.join("\n");
}
