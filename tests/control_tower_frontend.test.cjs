const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../static/core/js/control_tower.js"), "utf8");

function element(text) {
  return {
    childNodes: [text],
    isEqualNode(other) { return this.childNodes[0] === other.childNodes[0]; },
    replaceChildren(...nodes) { this.childNodes = nodes; },
  };
}

function row(open, summary, evidence) {
  const parts = {
    ".tower-summary": element(summary),
    ".tower-evidence": element(evidence),
  };
  return {
    id: "internal-buy",
    open,
    querySelector(selector) { return parts[selector]; },
  };
}

function controlTower() {
  const current = row(true, "Internal BUY Full Slots", "Last cycle #4 · Last BUY 12:00 UTC");
  const fresh = row(false, "Internal BUY BUY Executed", "Last cycle #5 · Last BUY 12:01 UTC");
  const label = { textContent: "" };
  const tower = {
    dataset: { refreshSeconds: "30" },
    querySelector() { return label; },
    querySelectorAll() { return [current]; },
  };

  const browser = {
    location: {
      href: "https://fixture.example/bot/control-tower/",
      reload() { browser.reloads++; },
    },
    reloads: 0,
    setInterval(callback, delay) {
      browser.refresh = callback;
      browser.delay = delay;
    },
    setTimeout() { return 1; },
    clearTimeout() {},
  };
  const server = {
    response: { ok: true, status: 200, text: async () => "<html></html>" },
    async fetch(url, options) {
      server.url = url;
      server.options = options;
      return server.response;
    },
  };

  vm.runInNewContext(source, {
    window: browser,
    document: { querySelector: () => tower },
    DOMParser: class {
      parseFromString() { return { getElementById: () => fresh }; }
    },
    AbortController,
    fetch: server.fetch,
  });

  return { current, label, browser, server };
}

test("30-second refresh updates mounted rows and keeps the disclosure open", async () => {
  const { current, browser, server } = controlTower();
  const summary = current.querySelector(".tower-summary");
  const evidence = current.querySelector(".tower-evidence");

  assert.equal(browser.delay, 30000);
  await browser.refresh();

  assert.equal(server.url, browser.location.href);
  assert.equal(server.options.cache, "no-store");
  assert.equal(server.options.redirect, "manual");
  assert.equal(browser.reloads, 0);
  assert.equal(current.open, true);
  assert.equal(current.querySelector(".tower-summary"), summary);
  assert.equal(current.querySelector(".tower-evidence"), evidence);
  assert.match(summary.childNodes[0], /BUY Executed/);
  assert.match(evidence.childNodes[0], /Last cycle #5 · Last BUY 12:01 UTC/);
});

test("an unavailable refresh keeps evidence visible and the next successful refresh recovers", async () => {
  const { current, browser, server, label } = controlTower();
  const healthy = server.response;
  server.response = { ok: false, status: 503 };
  await browser.refresh();

  assert.equal(browser.reloads, 0);
  assert.equal(current.open, true);
  assert.match(current.querySelector(".tower-evidence").childNodes[0], /Last cycle #4/);
  assert.match(label.textContent, /retrying/);

  server.response = healthy;
  await browser.refresh();

  assert.equal(label.textContent, "Refreshes every 30 s");
  assert.match(current.querySelector(".tower-evidence").childNodes[0], /Last cycle #5/);
});

test("an expired or unauthorized session returns to the existing Django navigation guard", async () => {
  const { browser, server } = controlTower();
  for (const response of [{ type: "opaqueredirect", status: 0 }, { ok: false, status: 403 }]) {
    server.response = response;
    await browser.refresh();
  }

  assert.equal(browser.reloads, 2);
});
