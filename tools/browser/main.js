async page => {
  const out = [], errors = [];
  page.on("console", m => { if (["error", "warning"].includes(m.type())) errors.push(m.text()); });
  page.on("pageerror", e => errors.push("page: " + e.message));
  const size = page.viewportSize(), shot = n => page.screenshot({ path: `shots/${n}-${size.width}.png` });
  const ok = (name, value) => out.push((value ? "ok   " : "FAIL ") + name);
  const text = id => page.locator("#" + id).innerText();
  const fits = () => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth && document.documentElement.scrollHeight <= innerHeight);
  await page.goto("BASE"); await page.waitForSelector("[data-view=upload]");
  await page.evaluate(() => document.fonts.ready); await page.waitForTimeout(300);
  await shot("upload"); ok("загрузка помещается", await fits());
  await page.route("**/api/upload", async r => { await new Promise(d => setTimeout(d, 900)); await r.continue(); }); await page.click("#demo"); await page.waitForTimeout(600);
  ok("«Проверяем N строк»", /20.793 строки/i.test(await text("checking"))); await shot("wait");
  await page.waitForSelector("#upload-report:not([hidden])"); ok("итог загрузки: счета и риск", (await page.locator("#found dd").allInnerTexts()).join("/").replace(/\s/g, " ") === "1 107/5/4");
  await page.click("#open-accounts"); await page.waitForSelector("[data-view=main]"); await page.waitForSelector("#dossier:not([hidden])"); await page.waitForTimeout(600);
  ok("самый рискованный счёт открыт сам", (await text("card-account")) === "ACC72141"); ok("причина над графом", /^Кольцо: деньги прошли/.test(await text("trail-lead")));
  await page.keyboard.press("t"); ok("T: переводы по стрелке схемы", /ACC39364 → ACC72141/.test(await text("transfers-title"))); await page.keyboard.press("Escape"); await page.keyboard.press("Escape");
  await shot("empty"); ok("главный помещается", await fits());
  await page.keyboard.press("Enter"); await page.waitForSelector("#dossier:not([hidden])"); await page.waitForTimeout(600);
  await shot("ring"); ok("Enter открыл первый", (await text("card-account")) === "ACC72141");
  ok("цифры одной ширины", await page.evaluate(() => ["#list .score", ".pairs dd", ".points", "#tiles b"].every(q => getComputedStyle(document.querySelector(q)).fontVariantNumeric === "tabular-nums")));
  const sums = await page.locator(".points").allInnerTexts(); ok("баллы " + sums.join(" ") + " = 94", sums.reduce((a, b) => a + Number(b), 0) === 94);
  const crossed = () => page.evaluate(() => {
    const cy = document.getElementById("graph")._cyreg.cy, bad = [];
    for (const n of cy.nodes()) { const b = n.boundingBox({ includeNodes: false, includeOutlines: false, includeOverlays: false });
      for (const e of cy.edges()) { const p = e.sourceEndpoint(), q = e.targetEndpoint();
        for (let k = 0; k <= 60; k++) { const x = p.x + (q.x - p.x) * k / 60, y = p.y + (q.y - p.y) * k / 60;
          if (x > b.x1 + 3 && x < b.x2 - 3 && y > b.y1 + 3 && y < b.y2 - 3) { bad.push(n.id() + "/" + e.data("source")); break; } } } }
    return bad; });
  const reds = () => page.evaluate(() => document.getElementById("graph")._cyreg.cy.nodes(".red").length);
  await page.locator("#threshold").fill("90"); await page.waitForTimeout(600);
  await page.click("#reset"); await page.waitForTimeout(200); await page.focus("#list");
  ok("список: последняя строка целая", await page.evaluate(() => { const l = document.getElementById("list"); return l.clientHeight % l.querySelector("li").offsetHeight === 0; }));
  // Цвет берём из tokens.css: со старым оттенком, вписанным сюда, проверка проходила всегда
  const teal = await page.evaluate(() => {
    const probe = document.body.appendChild(document.createElement("i")); probe.style.color = "var(--accent)"; const accent = getComputedStyle(probe).color; probe.remove();
    const found = new Set();
    for (const n of document.querySelectorAll("body *")) for (const p of n.checkVisibility() ? [null, "::before", "::after"] : []) {
      const s = getComputedStyle(n, p); if (p && s.content === "none") continue;
      if (s.color === accent || s.backgroundColor === accent || s.accentColor === accent || ["Left", "Top", "Bottom", "Right"].some(d => parseFloat(s["border" + d + "Width"]) && s["border" + d + "Color"] === accent)) found.add((n.id || n.className || n.tagName) + (p || ""));
    }
    return [...found];
  });
  ok("бирюза только у выбранной строки: " + teal, teal.length === 1 && /^row-\d+::after$/.test(teal[0]));
  await page.keyboard.press("ArrowDown"); await page.keyboard.press("Enter"); await page.waitForTimeout(400);
  ok("↓ и Enter", (await text("card-account")) === "ACC29257");
  await page.keyboard.press("/"); ok("/ командная строка", await page.evaluate(() => document.activeElement.id === "command-input"));
  await page.keyboard.type("NOPE"); await page.keyboard.press("Enter"); await page.waitForTimeout(400);
  ok("нет счёта: текст", /NOPE не найден/.test(await text("command-error"))); await shot("notfound");
  await page.keyboard.type("1"); ok("ошибка поиска исчезла при наборе", !(await page.locator("#command-error").textContent()));
  await page.fill("#command-input", "ACC79130"); await page.keyboard.press("Enter"); await page.waitForTimeout(600); await shot("drop");
  ok("после команды фокус в списке", await page.evaluate(() => document.activeElement.id === "list"));
  await page.evaluate(() => { const d = document.getElementById("dossier"); d.scrollTop = d.scrollHeight; }); await page.fill("#command-input", "acc72141"); await page.keyboard.press("Enter"); await page.waitForTimeout(400);
  ok("номер в нижнем регистре, оценка видна после прокрутки", (await text("card-account")) === "ACC72141" && await page.evaluate(() => document.getElementById("dossier").scrollTop === 0));
  await page.click("#new-file"); await page.waitForTimeout(200); await page.click("#back"); ok("«Вернуться к счетам»", (await text("card-account")) === "ACC72141" && await page.locator("#main").isVisible());
  await page.click("#new-file"); await page.waitForTimeout(200); await page.keyboard.press("Escape"); ok("Esc вернул к счетам", await page.locator("#main").isVisible());
  await page.fill("#command-input", "ACC79130"); await page.keyboard.press("Enter"); await page.waitForTimeout(600);
  const readable = () => page.evaluate(() => { const cy = document.getElementById("graph")._cyreg.cy, b = cy.nodes().renderedBoundingBox(); return cy.zoom() * parseFloat(cy.nodes()[0].style("font-size")) >= 11.9 && b.x1 > -2 && b.y1 > -2 && b.x2 < cy.width() + 2 && b.y2 < cy.height() + 2; });
  await page.click("#show-all"); await page.waitForTimeout(300); ok("все счета: подписи от 12 px и в панели", await readable()); await shot("all");
  await page.click("#layout"); await page.waitForTimeout(300); ok("свободный вид: подписи от 12 px и в панели", await readable()); await shot("free");
  const steps = await page.evaluate(() => {
    const cy = document.getElementById("graph")._cyreg.cy, circles = cy.nodes().map(n => ({ ...n.position(), r: n.width() / 2 })); let seen = 0, cut = 0;
    for (const e of cy.edges(".gather, .scatter")) {
      const side = e.hasClass("gather") ? "source" : "target", a = e[side](), p = a.position(), q = (side === "source" ? e.target() : e.source()).position();
      if (!e.style(side + "-label")) continue;
      const part = (a.width() / 2 + 6 + parseFloat(e.style(side + "-text-offset"))) / Math.hypot(q.x - p.x, q.y - p.y), x = p.x + (q.x - p.x) * part, y = p.y + (q.y - p.y) * part;
      seen += 1; if (circles.some(c => x - 7 < c.x + c.r && x + 7 > c.x - c.r && y - 9 < c.y + c.r && y + 9 > c.y - c.r)) cut += 1;
    }
    return { seen, cut };
  });
  ok(`номера шагов: видно ${steps.seen} из 30, срезано узлами ${steps.cut}`, steps.seen >= 25 && steps.cut === 0);
  await page.fill("#command-input", "ACC79130"); await page.keyboard.press("Enter"); await page.waitForTimeout(600);
  await page.keyboard.press("g"); ok("G фокус на граф", await page.evaluate(() => document.activeElement.id === "graph"));
  await page.keyboard.press("ArrowRight"); await page.keyboard.press("ArrowRight"); const seen = await text("graph-cursor");
  await page.keyboard.press("Enter"); await page.waitForTimeout(400);
  ok("узел с клавиатуры открыл " + seen, seen.startsWith(await text("card-account")));
  await page.keyboard.press("Escape"); ok("Esc закрыл счёт", await page.locator("#dossier").isHidden());
  await page.fill("#command-input", "ACC28017"); await page.keyboard.press("Enter"); await page.waitForTimeout(500);
  const box = await page.locator("#graph").boundingBox();
  const mid = await page.evaluate(() => document.getElementById("graph")._cyreg.cy.edges()[0].renderedMidpoint());
  await page.mouse.click(box.x + mid.x, box.y + mid.y); await page.waitForTimeout(200);
  ok("клик по стрелке: 9 переводов", (await page.locator("#transfers-rows tr").count()) === 9); await shot("transfers");
  await page.click("#filter"); await page.waitForTimeout(100); await page.locator("#roles input").nth(1).click();
  ok("фильтр: " + await text("trail-count"), (await text("trail-count")).startsWith("1 счёт")); 
  await page.keyboard.press("Escape"); await page.keyboard.press("Escape"); await page.keyboard.press("Escape");
  const slide = async v => { await page.locator("#threshold").fill(String(v)); await page.waitForTimeout(600); return (await page.locator("#tiles b").allInnerTexts()).join("/"); };
  for (const [v, want] of [[80, "3/6"], [30, "9/0"], [100, "0/9"]]) { const got = await slide(v); ok(`порог ${v}: ${got}`, got.endsWith(want)); }
  await page.click("[data-filter=red]"); ok("нет красных: сообщение", /красных счетов нет/.test(await text("list-note"))); await shot("noreds");
  await page.click("#reset"); await page.waitForTimeout(200); await page.click("[data-filter=all]");
  ok("в списке 500 счетов", (await page.locator("#list li").count()) === 500 && /500 из 1.107/.test(await text("list-more")));
  ok("нет undefined", !/undefined|null|NaN|\{|ui\/|short\//.test(await page.locator("body").innerText()));
  await page.click("[data-lang=kz]"); await page.waitForTimeout(300); await page.fill("#command-input", "ACC79130"); await page.keyboard.press("Enter"); await page.waitForTimeout(600);
  await shot("kz"); ok("kz помещается", await fits()); ok("kz без пропусков", !/undefined|ui\//.test(await page.locator("body").innerText()));
  const contrast = await page.evaluate(() => {
    const rgb = c => c.match(/[\d.]+/g).map(Number), lum = c => { const [r, g, b] = c.map(x => (x /= 255) <= .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * b; };
    const worst = {}; let small = 99;
    for (const node of document.querySelectorAll("body *")) {
      if (!node.checkVisibility() || node.closest("svg,canvas,:disabled") || ![...node.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
      const layers = []; for (let up = node; up; up = up.parentElement) { const c = rgb(getComputedStyle(up).backgroundColor); if (c.length === 3 || c[3] > 0) { layers.push(c); if (c.length === 3 || c[3] === 1) break; } }
      let bg = layers.length ? layers.pop().slice(0, 3) : [255, 0, 255]; while (layers.length) { const c = layers.pop(), k = c[3] ?? 1; bg = bg.map((v, i) => v * (1 - k) + c[i] * k); } bg = bg.map(Math.round);
      const s = getComputedStyle(node), a = lum(rgb(s.color)), b = lum(bg), k = `${s.color} на ${bg.join(",")}`;
      worst[k] = Math.round((Math.max(a, b) + .05) / (Math.min(a, b) + .05) * 10) / 10; small = Math.min(small, parseFloat(s.fontSize));
    }
    return { worst, small };
  });
  ok("самый мелкий шрифт " + contrast.small, contrast.small >= 12); ok("контраст ≥ 4.5", Object.values(contrast.worst).every(v => v >= 4.5));
  await page.click("[data-lang=ru]"); await page.waitForTimeout(200);
  await page.reload(); await page.waitForSelector("[data-view=main]"); ok("после перезагрузки файл на месте", true); ok("консоль: только 400 на несуществующий счёт, " + errors.length, errors.length === 2 && errors.every(e => /status of 400/.test(e)));
  await page.route("**/api/summary*", r => r.abort()); await page.reload(); await page.waitForSelector("[data-view=problem]"); await shot("error");
  await page.unroute("**/api/summary*"); await page.click("#problem .retry"); await page.waitForSelector("[data-view=main]"); ok("«Повторить» сработало", true);
  return out.join("\n") + "\n" + JSON.stringify(contrast.worst, null, 1);
}
