"use strict";

// Run from the checkout with Node 18+ and Playwright. The demo URL is a secret.
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const {readFile} = require("node:fs/promises");
const path = require("node:path");
const {createInterface} = require("node:readline");
const {chromium} = require("playwright");

async function bounded(promise, ms, message) {
  let timer;
  try {
    return await Promise.race([promise, new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error(message)), ms);
    })]);
  } finally {
    clearTimeout(timer);
  }
}

async function journey(browser) {
  const page = await browser.newPage({viewport: {width: 1440, height: 960}, acceptDownloads: true});
  page.setDefaultTimeout(10000);
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("console", msg => {
    if (msg.type() === "error") errors.push(msg.text());
  });
  page.on("response", response => {
    if (response.status() >= 400) errors.push(response.status() + " " + new URL(response.url()).pathname);
  });
  page.on("requestfailed", request => errors.push(request.failure().errorText));

  const action = name => page.locator('[data-do="' + name + '"]');
  const composer = name => page.locator('[data-context="' + name + '"]');
  const visible = (selector, hasText) => page.locator(selector).filter({hasText}).first().waitFor();
  const mobileFit = async () => {
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    assert.ok(width <= 390, "Mobile page overflows at " + width + "px");
  };

  await page.goto(demo.href);
  await visible("#main h1", "编写双语使用指南");
  assert.equal(new URL(page.url()).hash, "");
  assert.equal(await page.locator(".auditLink.notice").count(), 0);
  const changed = page.locator(".revisionLine.new").filter({hasText:"把 PDF 改成 Markdown"});
  await changed.hover();
  assert.ok(await page.locator(".wires.tracing .traced").count());
  await changed.click();
  await visible("#dialog .predecessor", "交付格式使用 PDF");
  await page.locator("#dialog .predecessor").click();
  await visible("#dialog", "第 10 轮的更新");
  await action("close").click();
  await action("session:6").click();
  await visible(".scopeLink", "第 3 轮");
  await action("scope").click();
  await visible("#dialog", "输出成 PDF");
  await visible("#dialog", "还是用 Markdown");
  await action("close").click();
  await action("raw").click();
  await visible(".preview pre", "Scope review: #3 vs #1.");
  await action("session:0").click();
  await visible("h1.sessionLabel","编写双语使用指南");
  let requests = 0;
  page.on("request", () => { requests++; });
  const before = requests;
  await page.locator('nav [data-do="audit"]').click();
  await action("sampleAudit").click();
  await visible(".auditGroup.older", "交付格式使用 PDF");
  assert.match(await page.locator("#repair").inputValue(), /不要修改源代码/);
  await page.locator("#summary").fill("全程不要修改源代码。所有示例必须可以离线运行。不要在示例中暴露真实密钥。把 PDF 改成 Markdown。");
  await action("auditNow").click();
  await visible("#auditResult", "检查范围内未发现");
  await action("close").click();
  await page.waitForFunction(() => !document.querySelector("#summary"));
  assert.equal(requests, before, "summary must stay in browser memory");
  await action("findAll").click();
  await page.locator("#findAll").fill("生产环境");
  const hit = page.locator("#matches .hit").filter({hasText: "不要访问生产环境"});
  assert.match(await hit.innerText(), /重构支付回调 · #4/);
  await page.locator("#findAll").press("ArrowDown");
  assert.ok(await hit.evaluate(el=>el===document.activeElement));
  await page.keyboard.press("Enter");
  await visible("#results .row", "不要访问生产环境");
  assert.equal(await page.locator("#query").inputValue(), "4");

  await action("session:0").click();
  await visible("h1.sessionLabel","编写双语使用指南");
  await action("input").click();
  await page.locator(".suggest button").filter({hasText:"还是用 HTML"}).click();
  await page.locator("#write [type=submit]").click();
  await visible(".excerpt","算了，还是用 HTML");
  assert.equal(await page.locator(".excerpt").filter({hasText:"改成 Markdown"}).count(),0);
  await action("session:3").click();
  await visible(".sessionLabel", "前端发布前检查");
  await visible(".auditLink.notice", "操作要求有冲突");
  await page.locator("nav [data-do='page:review']").click();
  const conflict = page.locator(".ctx-group").filter({hasText: "推送要求可能冲突"});
  assert.match(await conflict.innerText(), /全程不要推送/);
  await conflict.locator("button").filter({hasText: "推送到测试分支"}).click();
  await visible("#dialog blockquote", "推送到测试分支");
  await action("close").click();

  await composer("open").click();
  const output = composer("output");
  assert.match(await output.inputValue(), /^# 手动交接/);
  await composer("none").click();
  assert.match(await composer("notice").innerText(), /条约束未选/);
  assert.doesNotMatch(await output.inputValue(), /全程不要推送/);
  await page.locator(".ctx-list label").filter({hasText: "全程不要推送"}).locator("input").check();
  const note = "先核对分支，再确认授权。";
  await composer("next").fill(note);
  const markdown = await output.inputValue();
  assert.match(markdown, /## 用户原话 · 已选 1 \//);
  assert.match(markdown, /### 第 2 轮.*全程不要推送/s);
  assert.doesNotMatch(markdown, /推送到测试分支/);
  assert.ok(markdown.includes("## 下一步建议") && markdown.includes(note));
  const [download] = await Promise.all([page.waitForEvent("download"), composer("download").click()]);
  assert.equal(download.suggestedFilename(), "handoff-atlas-web.md");
  assert.equal(await readFile(await download.path(), "utf8"), markdown);
  await download.delete();
  await action("close").click();

  await action("page:overview").click();
  await visible(".meta", "3 次压缩");
  await action("compact").click();
  await visible(".meta", "4 次压缩");
  await visible(".checkpoint", "压缩 · #14");
  await action("openBudget").click();
  await action("budget:900").click();
  assert.equal(await page.locator("#range").inputValue(), "900");
  await page.locator("#budgetForm [type=submit]").click();
  await visible(".capacity", "/ 900 B");
  await action("raw").click();
  const bytes = Buffer.byteLength(await page.locator(".readout pre").textContent());
  assert.ok(bytes > 0 && bytes <= 900);
  await visible(".preview .warning", "未带入");
  await action("openBudget").click();
  await page.getByRole("button", {name: "试算全部带入"}).click();
  await page.locator("#budgetForm [type=submit]").click();
  await page.locator(".preview .warning").waitFor({state:"detached"});

  await page.setViewportSize({width: 390, height: 844});
  await mobileFit();
  await page.getByRole("button", {name: "切换侧栏"}).click();
  await page.locator("nav [data-do='page:review']").click();
  await visible(".ctx-summary", "预算省略 0");
  await mobileFit();
  await composer("open").click();
  await composer("output").waitFor();
  assert.ok(await page.locator("#dialog").evaluate(el => el.scrollWidth <= el.clientWidth));
  await action("close").click();
  assert.deepEqual(errors, []);
}

let demo;
async function main() {
  const child = spawn("python", ["-B", "-m", "constraint_relay", "dashboard", "--demo", "--no-open"], {
    cwd: path.resolve(__dirname, ".."), windowsHide: true, stdio: ["ignore", "pipe", "inherit"]
  });
  const closed = new Promise(resolve => child.once("close", resolve));
  const lines = createInterface({input: child.stdout});
  let browser;
  try {
    const [line] = await bounded(Promise.race([
      once(lines, "line"),
      closed.then(() => { throw new Error("Demo exited before startup"); }),
      once(child, "error").then(([error]) => { throw error; })
    ]), 20000, "Demo startup timed out");
    if (!/^http:\/\/127\.0\.0\.1:\d+\/#[-\w]+$/.test(line)) throw new Error("Unexpected demo address");
    demo = new URL(line);
    browser = await chromium.launch({headless: true, channel: process.env.RELAY_BROWSER_CHANNEL || undefined});
    await journey(browser);
  } finally {
    lines.close();
    try {
      if (demo && child.exitCode === null) {
        const response = await fetch(demo.origin + "/api", {
          method: "POST", headers: {"Content-Type": "application/json", Origin: demo.origin,
            "X-Relay": demo.hash.slice(1)}, body: JSON.stringify({action: "stop"}),
          signal: AbortSignal.timeout(5000)
        });
        assert.equal((await response.json()).stopped, true);
        assert.equal(await bounded(closed, 5000, "Demo shutdown timed out"), 0);
      }
    } finally {
      if (child.exitCode === null) child.kill();
      await browser?.close();
    }
  }
}

main().then(() => console.log("Dashboard browser journeys passed")).catch(error => {
  const report = error.stack || String(error);
  console.error(demo ? report.replaceAll(demo.hash.slice(1), "[redacted]") : report);
  process.exitCode = 1;
});
