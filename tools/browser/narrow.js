async page => {
  const out = [];
  await page.goto("BASE"); await page.waitForSelector("[data-view=upload]");
  const wide = () => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  out.push("upload overflow " + await wide());
  await page.click("#demo"); await page.waitForSelector("#upload-report:not([hidden])");
  await page.click("#open-accounts"); await page.waitForSelector("[data-view=main]"); await page.waitForTimeout(200); await page.keyboard.press("Enter"); await page.waitForTimeout(700);
  out.push("main overflow " + await wide());
  await page.screenshot({ path: `shots/narrow-${page.viewportSize().width}.png`, fullPage: true });
  return out.join("; ");
}
