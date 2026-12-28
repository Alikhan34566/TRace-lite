async page => {
  const out = [], errors = []; page.on("pageerror", e => errors.push(e.message)); page.on("console", m => m.type() === "error" && !/ERR_FAILED/.test(m.text()) && errors.push(m.text()));
  const ok = (n, v) => out.push((v ? "ok   " : "FAIL ") + n), text = id => page.locator("#" + id).innerText();
  // Снимок экрана, а не toDataURL: у WebGL между кадрами он всегда пустой
  const frozen = async () => { const clip = { x: 700, y: 80, width: 600, height: 500 }, a = await page.screenshot({ clip }); await page.waitForTimeout(400); return a.equals(await page.screenshot({ clip })); };
  const tiles = async () => (await page.locator("#tiles b").allInnerTexts()).slice(1).join("/");
  const load = async () => { await page.click("#demo"); await page.waitForSelector("#upload-report:not([hidden])"); await page.click("#open-accounts"); await page.waitForSelector("[data-view=main]"); };
  const open = async (a, wait) => { await page.fill("#command-input", a); await page.keyboard.press("Enter"); await page.waitForFunction(x => document.getElementById("card-account").textContent === x, a); await page.waitForTimeout(wait); };
  await page.goto("BASE"); await page.waitForSelector("[data-view=upload]"); await page.waitForTimeout(250);
  await page.click("[data-lang=kz]"); await page.waitForTimeout(1300); ok("язык сменили посреди расшифровки: " + (await text("upload-heading")).replace(/\s+/g, " "), /^Ақша қайда кетті\?$/i.test((await text("upload-heading")).replace(/\s+/g, " ")));
  await page.click("[data-lang=ru]"); await page.waitForTimeout(200);
  await page.waitForSelector("#pause:not([hidden])"); ok("сцена движется", !(await frozen())); await page.click("#pause"); await page.waitForTimeout(200); ok("пауза остановила сцену", await frozen()); await page.click("#pause"); await page.waitForTimeout(200); ok("сцена снова движется", !(await frozen()));
  await load(); await page.keyboard.press("Enter"); await page.waitForSelector("#dossier:not([hidden])", { timeout: 600 }); ok("Enter сработал во время перехода", true);
  await page.waitForTimeout(900); ok("переход убран", await page.locator(".panel").evaluateAll(l => l.every(n => !n.style.clipPath)));
  await open("ACC72141", 60); await open("ACC79130", 60); await open("ACC28017", 1500);
  ok("три счёта подряд: оценка " + await text("card-score"), (await text("card-score")) === "40");
  ok("стрелки видны полностью", await page.evaluate(() => document.getElementById("graph")._cyreg.cy.edges().every(e => +e.style("opacity") === 1)));
  await open("ACC72141", 80); await page.keyboard.press("Escape"); await open("ACC79130", 1500); ok("закрыли посреди счёта: " + await text("card-score"), (await text("card-score")) === "71");
  ok("причины видны", await page.locator(".reasons li").evaluateAll(l => l.every(n => !n.getAttribute("style") && getComputedStyle(n).opacity === "1")));
  await open("ACC72141", 100); await page.click("#layout"); await page.click("[data-lang=kz]"); await page.click("[data-lang=ru]"); await page.waitForTimeout(1300); ok("граф перерисовали посреди движения", await page.evaluate(() => document.getElementById("graph")._cyreg.cy.edges().every(e => +e.style("opacity") === 1)));
  await open("ACC72141", 0); let most = 0; for (let k = 0; k < 14; k++) { most = Math.max(most, await page.locator(".flying").count()); if (k === 5) await page.screenshot({ path: "shots/fly.png" }); await page.waitForTimeout(90); } await page.waitForTimeout(1500); ok(`банкноты летят по стрелкам, сразу до ${most}, потом убраны`, most > 0 && await page.locator(".flying").count() === 0);
  for (const v of [80, 30, 95, 70, 80]) { await page.locator("#threshold").fill(String(v)); await page.waitForTimeout(330); } await page.waitForTimeout(700); ok("плитки после рывков порога: " + await tiles(), (await tiles()) === "3/6");
  const gaps = async act => { await page.evaluate(() => { window.gaps = []; let was = performance.now(); const f = now => { gaps.push(now - was); was = now; if (gaps.length < 400) requestAnimationFrame(f); }; requestAnimationFrame(f); }); await act(); return page.evaluate(() => { const g = gaps.slice(1).sort((a, b) => a - b); return `медиана ${g[g.length >> 1].toFixed(0)} мс, 95% ${g[Math.floor(g.length * .95)].toFixed(0)} мс, худший ${g.at(-1).toFixed(0)} мс`; }); };
  out.push("     кадры, счёт: " + await gaps(() => open("ACC79130", 1200)));
  await page.click("#new-file"); await page.waitForTimeout(800); out.push("     кадры, клетки: " + await gaps(async () => { await page.goto("BASE"); await page.waitForTimeout(300); }).catch(() => "нет"));
  await page.waitForSelector("[data-view=main]"); await page.click("#new-file"); await page.route("**/api/upload", async r => { await new Promise(d => setTimeout(d, 2500)); await r.continue(); });
  await page.click("#demo"); await page.waitForTimeout(200); out.push("     кадры, поле: " + await gaps(() => page.waitForTimeout(1500))); await page.waitForSelector("#upload-report:not([hidden])"); await page.unroute("**/api/upload");
  out.push("     кадры, переход: " + await gaps(async () => { await page.click("#open-accounts"); await page.waitForTimeout(900); }));
  await page.emulateMedia({ reducedMotion: "reduce" }); await open("ACC79130", 0); await open("ACC72141", 0); ok("меньше движения: сразу 94", (await text("card-score")) === "94" && await page.evaluate(() => document.getElementById("graph")._cyreg.cy.edges().every(e => +e.style("opacity") === 1)));
  await page.click("#new-file"); await page.click("#demo"); await page.waitForSelector("#upload-report:not([hidden])"); await page.waitForTimeout(300); ok("меньше движения: сцена стоит", await frozen()); await page.emulateMedia({ reducedMotion: null });
  await page.route("**/gsap.min.js", r => r.abort()); await page.evaluate(() => localStorage.removeItem("loaded")); await page.reload(); await page.waitForSelector("[data-view=upload]"); await load(); await open("ACC72141", 50);
  ok("GSAP не загрузился: экран работает", (await text("card-score")) === "94"); ok("ошибок нет " + errors.join("|"), !errors.length);
  await page.unroute("**/gsap.min.js"); const drawn = () => page.evaluate(() => { const c = document.getElementById("scene"); return !c.hidden && c.width > 300; });
  await page.evaluate(() => localStorage.removeItem("loaded")); await page.reload(); await page.waitForSelector("[data-view=upload]"); await page.waitForTimeout(1500); ok("сцена нарисована", await drawn());
  await page.route("**/three.module.min.js", r => r.abort()); await page.reload(); await page.waitForSelector("[data-view=upload]"); await page.waitForTimeout(700); ok("3D не загрузилось: форма видна", await page.locator("#demo").isVisible()); await page.screenshot({ path: "shots/no3d.png" }); await load(); ok("файл загружен без 3D", true);
  await page.unroute("**/three.module.min.js"); await page.route("**/models/van.json", r => r.abort()); await page.evaluate(() => localStorage.removeItem("loaded")); await page.reload(); await page.waitForSelector("[data-view=upload]"); await page.waitForTimeout(900); ok("модель не загрузилась: форма видна, сцены нет", await page.locator("#demo").isVisible() && await page.locator("#scene").isHidden());
  return out.join("\n");
}
