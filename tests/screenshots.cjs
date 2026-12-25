"use strict";

// node tests/browser.cjs --screenshots. The runner only opens a fresh, disposable demo.
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const {createHash} = require("node:crypto");
const {writeFile} = require("node:fs/promises");
const path = require("node:path");

module.exports = async (browser, demo) => {
  const page = await browser.newPage({
    colorScheme: "light", locale: "zh-CN", reducedMotion: "reduce",
    viewport: {width: 1280, height: 756}, deviceScaleFactor: 1.5,
  });
  const shots = new Map();
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("response", r => { if (!r.ok()) errors.push(r.status()); });
  page.setDefaultTimeout(8000);
  const action = name => page.locator('[data-do="' + name + '"]');
  async function capture(name, night = false) {
    await page.mouse.move(0, 0);
    await page.waitForFunction(file => getComputedStyle(document.querySelector("#workspace"), "::before")
      .backgroundImage.includes(file), night ? "coast-night.webp" : "coast.webp");
    await page.evaluate(async () => {
      await document.fonts.ready;
      await Promise.all(Array.from(document.images, img => img.decode()));
      window.scrollTo(0, 0);
    });
    await page.waitForLoadState("networkidle");
    assert.equal(new URL(page.url()).hash, "");
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    const subject = ["changes", "handoff", "preferences", "assist"].includes(name) ? page.locator("dialog[open]") : page;
    const image = await subject.screenshot({animations: "disabled"});
    shots.set(name, image);
  }
  await page.goto(demo.href);
  await page.locator("h1.sessionLabel").filter({hasText: "编写双语使用指南"}).waitFor();
  assert.equal(await page.locator('.foldSwitch[aria-expanded="false"]').count(), 3);
  assert.equal(await page.locator(".excerpt,.preview,.plot").count(), 0);
  const version = (await page.locator(".local span").innerText()).replace(/^v/, "");
  assert.match(version, /^\d+\.\d+\.\d+$/);
  await capture("overview-light");
  const theme = page.locator("#bar [data-do=theme]");
  await theme.click();
  await capture("overview-dark", true);
  await theme.click();
  await action("fold:all").click();
  await page.locator(".revisionLine.new").filter({hasText: "改成 Markdown"}).waitFor();
  await page.setViewportSize({width: 1360, height: 1080});
  const height = await page.evaluate(() => document.documentElement.scrollHeight);
  await page.setViewportSize({width: 1360, height});
  await capture("dashboard");
  await page.setViewportSize({width: 1280, height: 1024});
  await action("compare:3").last().click();
  await page.locator("dialog[open]").waitFor();
  await capture("changes");
  await action("close").click();
  await action("compose").click();
  await page.locator('[data-context="output"]').waitFor();
  await capture("handoff");
  await action("close").click();
  await action("session:3").click();
  await page.locator("h1.sessionLabel").filter({hasText: "前端发布前检查"}).waitFor();
  await page.locator("nav [data-do='page:review']").click();
  await page.locator(".ctx-summary").waitFor();
  await page.setViewportSize({width: 1280, height: await page.evaluate(() => document.documentElement.scrollHeight)});
  await capture("checks");
  await page.setViewportSize({width: 1280, height: 920});
  await page.getByRole("button", {name:"整理读书笔记",exact:true}).click();
  await page.locator(".overviewTop .recallLink").filter({hasText:"4 轮按需回查"}).waitFor();
  await page.locator('.overviewTop [data-do="preferences"]').click();
  await action("compareMemory").click();
  await page.locator("dialog .trialQuote").first().waitFor();
  assert.equal(await page.locator("dialog .trialQuote").count(), 4);
  await capture("preferences");
  await page.keyboard.press("Escape");
  await page.getByRole("button", {name:"前端发布前检查",exact:true}).click();
  await page.locator("h1.sessionLabel").filter({hasText: "前端发布前检查"}).waitFor();
  if (!await action("openBudget").isVisible()) await action("fold:changes").click();
  await action("openBudget").click();
  await action("budget:900").click();
  await page.locator("dialog #budgetForm [type=submit]").click();
  await page.waitForFunction(() => !busy && data.budget === 900);
  await page.locator('.overviewTop [data-do="preferences"]').click();
  await action("memoryAssist:host").click();
  await page.locator("dialog .assistDetail").waitFor();
  await action("memoryQuotes:compact").click();
  await page.locator("dialog #quotesHelp").filter({hasText:"节省"}).waitFor();
  await capture("assist");
  assert.deepEqual(errors, []);
  const docs = path.resolve(__dirname, "../docs");
  const files = {};
  for (const [name, image] of shots) {
    const file = name + ".png";
    await writeFile(path.join(docs, file), image);
    files[file] = createHash("sha256").update(image).digest("hex");
  }
  const dashboard = execFileSync("python", ["-B", path.join(__dirname, "test_docs.py"), "--fingerprint"],
    {encoding: "utf8", windowsHide: true}).trim();
  await writeFile(path.join(docs, "screenshots.json"), JSON.stringify({version, dashboard, files}, null, 2) + "\n");
};
