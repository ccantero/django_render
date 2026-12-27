const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const playwright = require("playwright");
const baseURL = "http://127.0.0.1:7310";
const trading = "/bot/buy/";
const tower = "/bot/control-tower/";

(async () => {
  const engine = process.env.TOWER_ENGINE;
  const browser = await playwright[engine].launch(engine === "chromium" ? { channel: "chrome" } : {});
  const context = await browser.newContext({
    ...playwright.devices["iPhone 13"],
    viewport: { width: 390, height: 667 },
    baseURL,
    colorScheme: "dark",
  });
  await context.route("**/*", route => {
    const url = route.request().url();
    if (url.startsWith(baseURL + "/")) return route.continue();
    if (url === "https://stackpath.bootstrapcdn.com/bootstrap/4.3.1/css/bootstrap.min.css") {
      return route.fulfill({ path: path.join(process.env.RUNNER_TEMP, "bootstrap.min.css"), contentType: "text/css", headers: { "access-control-allow-origin": "*" } });
    }
    return route.abort();
  });
  fs.mkdirSync("tower-screenshots", { recursive: true });
  const page = await context.newPage();
  const screenshot = name => page.screenshot({ path: path.join("tower-screenshots", name + ".png"), scale: "css" });
  async function login(email) {
    await page.getByLabel("Correo electrónico").fill(email);
    await page.getByLabel("Contraseña").fill("local-browser-fixture");
    await page.getByRole("button", { name: "Entrar con contraseña" }).click();
  }

  async function collapsed(scheme, width, height) {
    await page.emulateMedia({ colorScheme: scheme });
    const metrics = await page.evaluate(() => ({
      width: innerWidth,
      height: innerHeight,
      scrollHeight: document.documentElement.scrollHeight,
      scrollWidth: document.documentElement.scrollWidth,
      rows: [...document.querySelectorAll(".tower-summary")].map(el => {
        const { top, bottom, height } = el.getBoundingClientRect();
        return { top, bottom, height };
      }),
      background: getComputedStyle(document.body).backgroundColor,
      layout: [...document.querySelectorAll("#navbar, .tower-title, .tower-list, .tower-columns, .tower-summary, .app-version")].map(el => ({
        class: el.className,
        box: [el.getBoundingClientRect().top, el.getBoundingClientRect().width, el.getBoundingClientRect().height],
        tracks: getComputedStyle(el).gridTemplateRows,
        cols: getComputedStyle(el).gridTemplateColumns,
        font: getComputedStyle(el).fontSize,
      })),
      parts: [...document.querySelector(".tower-summary").children].map(el => ({
        class: el.className,
        text: el.textContent.trim().replace(/\s+/g, " "),
        box: [el.getBoundingClientRect().top, el.getBoundingClientRect().width, el.getBoundingClientRect().height],
      })),
    }));
    const last = metrics.rows.at(-1);
    console.log(engine, scheme, width, height, "row end", last?.bottom, "scroll height", metrics.scrollHeight);
    if (metrics.scrollHeight !== height) console.log(JSON.stringify({ layout: metrics.layout, parts: metrics.parts }));
    assert.equal(metrics.width, width);
    assert.equal(metrics.height, height);
    assert.equal(metrics.scrollHeight, height);
    assert.equal(metrics.scrollWidth, width);
    assert.equal(metrics.rows.length, 12);
    assert.ok(metrics.rows.every(row => row.height >= 44 && row.top >= 0 && row.bottom <= height));
    assert.equal(metrics.background, scheme === "dark" ? "rgb(0, 0, 0)" : "rgb(255, 255, 255)");
  }

  try {
    await page.goto(trading);
    assert.equal(new URL(page.url()).searchParams.get("next"), trading);
    await login("mobile-staff@example.test");
    await page.waitForURL(baseURL + trading);
    const entry = page.locator(".trader-header").getByRole("link", { name: "Control Tower" });
    assert.equal(await entry.getAttribute("href"), tower);
    await screenshot("trading-pwa-navigation");

    await entry.tap();
    await page.waitForURL(baseURL + tower);
    await page.getByText("Refreshes every 30 s").waitFor();
    const buy = page.locator("#internal-buy summary");
    const sell = page.locator("#external-sell summary");
    const evidence = page.locator("#internal-buy .tower-evidence");
    await screenshot("control-tower-dark");
    await collapsed("dark", 390, 667);
    await collapsed("light", 390, 667);
    await screenshot("control-tower-light");
    await page.emulateMedia({ colorScheme: "dark" });

    const accessible = (await buy.ariaSnapshot()).replace(/\s+/g, " ");
    for (const text of ["Internal BUY", "Enabled:", "Working:", "Healthy", "Full Slots"]) {
      assert.ok(accessible.includes(text), accessible);
    }
    await buy.tap();
    await sell.tap();
    await buy.focus();
    const before = (await evidence.textContent()).match(/#(\d+)/)[1];
    const lastBuy = evidence.locator("time").last();
    const previousExecution = await lastBuy.getAttribute("datetime");
    const active = await buy.elementHandle();
    const top = await page.evaluate(() => {
      window.scrollTo(0, document.documentElement.scrollHeight);
      return scrollY;
    });
    assert.ok(top > 0);
    const refresh = await page.waitForResponse(resp => resp.url() === baseURL + tower && !resp.request().isNavigationRequest(), { timeout: 35000 });
    assert.equal(refresh.status(), 200);
    assert.match(refresh.headers()["cache-control"], /no-store/);
    await page.waitForFunction(previous => !document.querySelector("#internal-buy .tower-evidence").textContent.includes("#" + previous + " ·"), before);
    const after = (await evidence.textContent()).match(/#(\d+)/)[1];
    assert.equal(Number(after), Number(before) + 1);
    assert.notEqual(await lastBuy.getAttribute("datetime"), previousExecution);
    assert.equal(await page.locator(".tower-row[open]").count(), 2);
    assert.equal(await active.evaluate(el => el === document.activeElement), true);
    assert.equal(await page.evaluate(() => scrollY), top);
    console.log(engine, "background refresh updated cycle #" + before + " to #" + after, "and last BUY; two rows stayed open with the same focus and scroll", top);

    await sell.tap();
    await page.evaluate(() => window.scrollTo(0, 0));
    await screenshot("control-tower-evidence");
    await buy.tap();
    assert.equal(await page.locator(".tower-row[open]").count(), 0);

    await page.setViewportSize({ width: 440, height: 763 });
    await collapsed("dark", 440, 763);
    await page.setViewportSize({ width: 390, height: 667 });
    const large = await page.evaluate(() => {
      document.documentElement.style.fontSize = "200%";
      return { x: document.documentElement.scrollWidth, y: document.documentElement.scrollHeight };
    });
    assert.equal(large.x, 390);
    assert.ok(large.y > 667);
    console.log(engine, "200% text reflow", large);
    await page.evaluate(() => document.documentElement.style.fontSize = "");
    await page.getByRole("link", { name: "← Trading" }).tap();
    await page.waitForURL(baseURL + trading);

    await context.clearCookies();
    await page.goto(tower);
    assert.equal(new URL(page.url()).searchParams.get("next"), tower);
    await login("mobile-user@example.test");
    await page.waitForURL(baseURL + tower);
    assert.equal((await page.goto(tower)).status(), 403);
    assert.equal((await page.goto(trading)).status(), 403);
    console.log(engine, "staff navigation, accessible status, disclosure and authorization passed");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
