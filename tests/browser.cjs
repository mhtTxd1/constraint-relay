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

async function hostJourney(browser, agent) {
  const page=await browser.newPage({viewport:{width:1280,height:840}});
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{ if(new URL(r.url()).origin!==demo.origin)errors.push("external request"); });
  await page.addInitScript(()=>{
    Object.defineProperty(navigator,"clipboard",{value:{writeText:async value=>{window.copied=value;}}});
  });
  await page.goto(demo.href);
  page.setDefaultTimeout(5000);
  const action=key=>page.locator('[data-do="'+key+'"]');
  const manual=agent==="doubao";
  const label={doubao:"豆包 PC",deepseek:"DeepSeek Harness",workbuddy:"WorkBuddy Code"}[agent];
  await page.locator(".meta").filter({hasText:label}).waitFor();
  assert.equal(await page.locator(".foldSwitch").count(),manual?2:3);
  assert.equal(await page.locator(".excerpt,.plot,.preview").count(),0);
  await action("setup").click();
  assert.ok((await page.locator("dialog").innerText()).includes("prepare --agent "+agent));
  await action("close").click();
  if(manual){
    assert.equal(await action("compact").count(),0);
    assert.equal(await action("page:history").count(),0);
    await page.locator('nav [data-do="audit"]').click();
    assert.equal(await page.locator("#auditScope").count(),0);
    await action("sampleAudit").click();
    assert.match(await page.locator("#repair").inputValue(),/把 PDF 改成 Markdown/);
    await action("close").click();
    await action("preferences").click();
    assert.match(await page.locator("dialog").innerText(),/额外核对\s*不支持[\s\S]*仅记录输入/);
    assert.equal(await action("memoryAssist:host").count(),0);
    await action("close").click();
    await action("quickCopy").click();
    const copied=await page.evaluate(()=>window.copied);
    assert.match(copied,/全程不要修改源代码/);
    assert.doesNotMatch(copied,/交付格式使用 PDF|example-1/);
    await action("fold:changes").click();
    assert.equal(await page.locator(".readout pre").textContent(),copied);
    await action("fold:memory").click();
    assert.equal(await action("fold:all").textContent(),"收起全部");
  }else{
    await action("compact").click();
    await page.locator(".meta").filter({hasText:"4 次压缩"}).waitFor();
    assert.equal(await page.locator(".excerpt,.plot,.preview").count(),0);
    await action("fold:all").click();
    assert.equal(await page.locator(".chart").count(),1);
  }
  await action("fold:all").click();
  await action("compose").click();
  const markdown=await page.locator('[data-context="output"]').inputValue();
  assert.match(markdown,/全程不要修改源代码/);
  assert.doesNotMatch(markdown,/example-1|atlas-web|交付格式|助手　/);
  await action("close").click();
  for(const width of [320,390,1024]){
    await page.setViewportSize({width,height:750});
    for(let i=0;i<2;i++){
      await action("fold:all").click();
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),agent+" overflows at "+width);
      if(manual)assert.equal(await page.locator(".plot,.revisionLine,[data-do='raw']").count(),0);
    }
  }
  assert.deepEqual(errors,[]);
}

async function readmeJourney(browser) {
  // Follow the same three actions as the bilingual quick start. Only sample data is used.
  const page = await browser.newPage({viewport: {width: 1280, height: 760}});
  page.setDefaultTimeout(8000);
  const action = key => page.locator('[data-do="' + key + '"]');
  await page.goto(demo.href);
  await action("fold:changes").click();
  await action("compare:3").last().click();
  const diff = await page.locator("dialog[open]").innerText();
  assert.match(diff, /新带入\s*2[\s\S]*把 PDF 改成 Markdown/);
  assert.match(diff, /本次未带入\s*1[\s\S]*交付格式使用 PDF/);
  await action("close").click();
  await action("input").click();
  await page.locator(".suggest button").filter({hasText: "把 Markdown 改成 HTML。"}).click();
  await page.locator("#write [type=submit]").click();
  await page.locator(".meta").filter({hasText: "13 轮对话"}).waitFor();
  await action("compact").click();
  await page.locator(".meta").filter({hasText: "4 次压缩"}).waitFor();
  await action("page:history").click();
  await action("record:3").click();
  await page.locator(".retrospective").filter({hasText: "第 13 轮"}).waitFor();
  const receipt = await page.locator("#results").innerText();
  assert.match(receipt, /全程不要修改源代码/);
  assert.match(receipt, /把 Markdown 改成 HTML/);
  assert.doesNotMatch(receipt, /交付格式使用 PDF/);
  await page.keyboard.press("Escape");
  await action("settings").click();
  await action("confirmReset").click();
  await action("reset").click();
  await page.locator(".meta").filter({hasText: "12 轮对话"}).waitFor();
  await page.close();
}

// Exercise actual server-side learning on the disposable demo. Restore the
// initial mode and feedback before running the unrelated dashboard checks.
async function memoryJourney(browser) {
  const page=await browser.newPage({viewport:{width:1220,height:800}});
  page.setDefaultTimeout(8000);
  const errors=[], writes=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",request=>{
    if(new URL(request.url()).origin!==demo.origin)errors.push("external request");
    if(request.url()===demo.origin+"/api"&&request.postDataJSON().action==="memory")writes.push(request.postDataJSON());
  });
  const action=(name,scope="")=>page.locator(scope+' [data-do="'+name+'"]');
  const dialog=page.locator("dialog[open]");
  const edit=async (button,op,status=200)=>{
    const {current,memory,budget}=await page.evaluate(()=>data);
    const [result]=await Promise.all([
      page.waitForResponse(r=>r.url()===demo.origin+"/api"&&r.request().postDataJSON().action==="memory"),
      button.press("Enter")
    ]);
    assert.equal(result.status(),status);
    assert.deepEqual(writes.at(-1),{action:"memory",session:current,stamp:memory.stamp,budget,...op});
    await page.waitForFunction(()=>!busy);
  };
  await page.goto(demo.href);
  await action("settings").click();
  assert.equal(await action("connection").count(),0);
  await action("close").click();
  await page.getByRole("button",{name:"整理读书笔记",exact:true}).click();
  await page.locator(".overviewTop .recallLink").filter({hasText:"4 轮按需回查"}).waitFor();
  assert.equal(await page.locator("dialog[open],.excerpt,.plot").count(),0);
  const initial=await page.evaluate(()=>data.memory);
  await action("preferences",".overviewTop").press("Space");
  assert.ok((await dialog.innerText()).includes(initial.saved_bytes+" 字节"));
  assert.equal(await action("memoryMode:adaptive").getAttribute("aria-pressed"),"true");
  await action("compareMemory").click();
  await dialog.locator(".trialQuote").first().waitFor();
  assert.equal(await dialog.locator(".trialQuote").count(),4);
  assert.ok((await dialog.innerText()).includes("少用 "+initial.saved_bytes+" 字节"));
  assert.match(await dialog.innerText(),/只有经典带入/);
  await dialog.locator(".trialQuote").first().click();
  assert.match(await dialog.innerText(),/茶还温着/);
  await action("preferences","dialog").click();
  await action("seeType:deferred","dialog").click();
  assert.deepEqual(await page.locator("#results .turnNo").allTextContents(),["03","04","05","07"]);
  assert.match(await page.locator("#reader").innerText(),/重复出现的背景信息/);
  assert.equal(writes.length,0);
  const rate=(turn,value)=>edit(action("rate:"+value,"#reader"),{op:"rate",turn,value});
  await rate(3,"less");
  assert.equal(await action("rate:less","#reader").getAttribute("aria-pressed"),"true");
  await rate(3,"undo");
  assert.equal(await page.evaluate(()=>data.memory.deferred),4);
  await rate(3,"more");
  assert.ok(await action("rate:more","#reader").evaluate(b=>b===document.activeElement));
  assert.equal(await page.evaluate(()=>data.memory.patterns),0);
  await page.locator("#results .excerpt").filter({hasText:"纸质目录"}).click();
  await rate(4,"more");
  assert.deepEqual(await page.evaluate(()=>[data.memory.votes,data.memory.patterns,data.memory.learned,data.memory.deferred]),[2,1,2,0]);
  await page.locator("#results .excerpt").filter({hasText:"靠窗"}).click();
  assert.match(await page.locator("#reader").innerText(),/匹配「优先带入」模板/);
  // A learned preference must be reversible on a fresh, neutral example.
  await rate(5,"less");
  assert.deepEqual(await page.evaluate(()=>[data.memory.votes,data.memory.patterns]),[3,0]);
  await rate(5,"undo");
  assert.deepEqual(await page.evaluate(()=>[data.memory.votes,data.memory.patterns]),[2,1]);
  await page.locator("#results .excerpt").filter({hasText:"不要上传"}).click();
  assert.equal(await page.locator("#reader .ratings").count(),0);

  // Replay a real stale stamp. A conflict must never silently repeat a write.
  await page.evaluate(stamp=>{data.memory.stamp=stamp;},initial.stamp);
  await action("preferences",".memories").click();
  await edit(action("memoryMode:classic"),{op:"mode",value:"classic"},409);
  assert.match(await dialog.innerText(),/本次未保存/);
  assert.ok(await action("memoryMode:classic").isDisabled());
  assert.ok(await action("memoryAssist:host").isDisabled());
  assert.ok(await action("memoryQuotes:compact").isDisabled());
  await action("refreshMemory","dialog").click();
  await page.waitForFunction(stamp=>data.memory.stamp!==stamp,initial.stamp);
  assert.equal(await page.evaluate(()=>data.memory.mode),"adaptive");
  assert.equal(writes.length,7);
  await action("theme","#bar").click();
  await page.setViewportSize({width:320,height:680});
  await page.locator("#results .excerpt").filter({hasText:"纸质目录"}).click();
  assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth));
  await action("preferences","dialog").click();
  assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth));
  await action("compareMemory").click();
  await dialog.locator(".trial").waitFor();
  assert.equal(await dialog.locator(".trialQuote").count(),0);
  assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth));
  await action("preferences","dialog").click();
  await edit(action("memoryMode:classic"),{op:"mode",value:"classic"});
  assert.deepEqual(await page.evaluate(()=>[data.memory.mode,data.memory.votes,data.memory.learned]),["classic",2,0]);
  await action("confirmMemoryReset").click();
  assert.match(await dialog.innerText(),/无法撤销/);
  await dialog.getByRole("button",{name:"取消"}).click();
  assert.equal(writes.length,8);
  await action("feedback").click();
  assert.equal(await dialog.locator(".ratingRow").count(),2);
  assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth));
  assert.match(await dialog.innerText(),/经典模式已暂停/);
  await edit(action("withdrawVote:3"),{op:"rate",value:"undo",turn:3});
  assert.equal(await dialog.locator(".ratingRow").count(),1);
  assert.match(await dialog.innerText(),/已撤销第 3 轮的反馈/);
  assert.deepEqual(await page.evaluate(()=>[data.memory.votes,data.memory.patterns]),[1,0]);
  await page.keyboard.press("Escape");
  await page.setViewportSize({width:1220,height:800});
  await page.getByRole("button",{name:"前端发布前检查",exact:true}).click();
  await page.locator("h1.sessionLabel").filter({hasText:"前端发布前检查"}).waitFor();
  await action("preferences",".overviewTop").click();
  await action("feedback").click();
  assert.equal(await dialog.locator(".ratingRow").count(),0);
  assert.ok(!(await dialog.innerText()).includes("纸质目录"));
  await dialog.locator('[data-do^="ratedSession:"]').filter({hasText:"整理读书笔记"}).click();
  await dialog.locator(".ratingRow").filter({hasText:"纸质目录"}).waitFor();
  assert.equal(writes.length,9);
  await action("preferences","dialog").click();
  await page.setViewportSize({width:320,height:680});
  await action("confirmMemoryReset").click();
  await edit(action("resetMemory"),{op:"reset"});
  assert.deepEqual(await page.evaluate(()=>[data.memory.mode,data.memory.votes,data.memory.patterns]),["classic",0,0]);

  // Extra review is independent of selection mode. A quiet preview adds nothing.
  const assist=dialog.getByRole("group",{name:"额外核对"});
  const offline=assist.getByRole("button",{name:"关闭",exact:true});
  const host=assist.getByRole("button",{name:"当前助手"});
  assert.equal(await offline.getAttribute("aria-pressed"),"true");
  assert.match(await dialog.innerText(),/仍可能发给模型/);
  assert.equal(await dialog.locator(".assistUsage details").evaluate(d=>d.open),false);
  const rules=dialog.locator(".assistUsage summary");
  await rules.press("Enter");
  assert.match(await dialog.innerText(),/512 个 UTF-8 字节[\s\S]*32768 字节[\s\S]*900 字节[\s\S]*费用/);
  assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth));
  await rules.press("Enter");
  await offline.press("Space");
  await edit(host,{op:"assist",value:"host"});
  assert.deepEqual(await page.evaluate(()=>[data.memory.mode,data.memory.assist,data.coverage.assist.added_bytes]),["classic","host",0]);
  assert.equal(await dialog.locator(".assistUsage strong").innerText(),"0 字节");
  assert.ok(await host.evaluate(b=>b===document.activeElement));
  assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth));
  assert.equal(await page.locator("#toast.on").count(),0);
  await edit(action("memoryMode:adaptive"),{op:"mode",value:"adaptive"});
  assert.equal(await page.evaluate(()=>data.memory.deferred),4);
  assert.equal(await host.getAttribute("aria-pressed"),"true");
  assert.ok(await page.evaluate(()=>![...Object.values(localStorage),...Object.values(sessionStorage)]
    .some(v=>v.includes("随记")||v.includes(data.memory.stamp)||v.includes(data.current))));

  // Reload into a conflicting demo session with a tight preview budget.
  await page.setViewportSize({width:1220,height:800});
  await page.reload();
  await page.getByRole("button",{name:"前端发布前检查",exact:true}).click();
  await page.locator("h1.sessionLabel").filter({hasText:"前端发布前检查"}).waitFor();
  await action("fold:changes").click();
  await action("openBudget").click();
  await action("budget:900").click();
  await dialog.locator("#budgetForm [type=submit]").click();
  await page.waitForFunction(()=>!busy&&data.budget===900);
  const {size,coverage}=await page.evaluate(()=>({size:data.size,coverage:data.coverage}));
  assert.ok(coverage.assist.added_bytes>0&&coverage.assist.added_bytes<=512);
  assert.equal(await page.locator(".capacity small").innerText(),"/ "+coverage.budget.toLocaleString("en-US")+" B");
  assert.ok(await page.locator(".capacity div span").evaluate(el=>el.offsetWidth<=el.parentElement.clientWidth));
  const parts=await page.locator(".capacity .budgetParts span").allTextContents();
  assert.deepEqual(parts,["基础 "+(size-coverage.assist.added_bytes)+" / 900 B",
    "额外核对 "+coverage.assist.added_bytes+" / "+coverage.assist.limit+" B"]);
  await action("openBudget").click();
  assert.equal(await page.locator("#range").inputValue(),"900");
  await page.keyboard.press("Escape");
  await action("preferences",".overviewTop").click();
  assert.equal(await host.getAttribute("aria-pressed"),"true");
  assert.equal(await dialog.locator(".assistUsage strong").innerText(),coverage.assist.added_bytes+" 字节");
  const note=await dialog.locator(".assistDetail").innerText();
  for(const n of coverage.assist.check)assert.ok(note.includes("#"+n));
  // Shorter transport, same quotes, scope checks and allowance. Do not
  // represent the pre-format charge as a slice of the transmitted bytes.
  const format=dialog.getByRole("group",{name:"原话格式"});
  const compact=format.getByRole("button",{name:"紧凑",exact:true});
  const standard=format.getByRole("button",{name:"标准",exact:true});
  assert.equal(await standard.getAttribute("aria-pressed"),"true");
  const before=await page.evaluate(()=>data.brief);
  await standard.press("Space");
  await edit(compact,{op:"quotes",value:"compact"});
  const after=await page.evaluate(()=>data);
  const saved=size-after.size;
  assert.ok(saved>0);
  assert.deepEqual(after.coverage.projection,{before_bytes:size,saved_bytes:saved,format:"compact"});
  assert.deepEqual(after.coverage.assist,coverage.assist);
  assert.equal(after.coverage.selected,coverage.selected);
  assert.equal(after.memory.quotes,"compact");
  assert.match(after.brief,/^\{"sources":/m);
  assert.ok(await compact.evaluate(b=>b===document.activeElement));
  assert.ok((await dialog.locator("#quotesHelp").innerText()).includes("节省 "+saved+" 字节"));
  assert.ok((await page.locator(".capacity strong").innerText()).includes("节省 "+saved+" B"));
  assert.equal(await page.locator(".capacity div i").count(),0);
  assert.match(await page.locator(".capacity .budgetParts").innerText(),/额外核对.*精简前/);
  assert.ok((await dialog.locator(".assistUsage").innerText()).includes("精简前"));
  await edit(standard,{op:"quotes",value:"standard"});
  assert.equal(await page.evaluate(()=>data.brief),before);
  assert.deepEqual(writes.filter(w=>w.op==="quotes").map(w=>w.value),["compact","standard"]);
  await edit(offline,{op:"assist",value:"off"});
  assert.equal(await dialog.locator(".assistDetail").count(),0);
  assert.equal(await page.evaluate(()=>data.size),size-coverage.assist.added_bytes);
  assert.equal(await page.locator(".capacity .budgetParts").count(),0);
  assert.equal(await page.evaluate(()=>data.memory.mode),"adaptive");
  assert.equal(await dialog.locator(".assistUsage strong").innerText(),"0 字节");
  await page.reload();
  await action("preferences",".overviewTop").click();
  assert.equal(await offline.getAttribute("aria-pressed"),"true");
  assert.deepEqual(writes.filter(w=>w.op==="assist").map(w=>w.value),["host","off"]);
  assert.deepEqual(errors,[]);
  await page.close();
}

async function topicJourney(browser) {
  const page=await browser.newPage({viewport:{width:1120,height:760}});
  page.setDefaultTimeout(8000);
  const errors=[],topics=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{
    if(new URL(r.url()).origin!==demo.origin)errors.push("external request");
    if(r.url()===demo.origin+"/api"&&r.postDataJSON().action==="related")topics.push(r.postDataJSON());
  });
  await page.goto(demo.href);
  await page.locator("h1.sessionLabel").filter({hasText:"编写双语使用指南"}).waitFor();
  await page.keyboard.press("Control+k");
  const text="我们之前定的交付格式是什么？";
  await page.locator("#findAll").fill(text);
  await page.locator('[data-do="findTopic"]').waitFor();
  assert.equal(topics.length,0);
  await page.locator("#findAll").press("Enter");
  const hit=page.locator("#matches .hit").filter({hasText:"交付格式使用 PDF"});
  await hit.waitFor();
  assert.match(await hit.innerText(),/已被第 10 轮替代/);
  assert.equal(topics.length,1);
  assert.equal(topics[0].session,await page.evaluate(()=>data.current));
  await page.setViewportSize({width:320,height:660});
  assert.ok(await page.locator("dialog[open]").evaluate(el=>el.scrollWidth<=el.clientWidth));
  await page.locator('[data-do="findLiteral"]').click();
  await page.locator('[data-do="findTopic"]').click();
  await hit.click();
  await page.locator("#results .row").filter({hasText:"交付格式使用 PDF"}).waitFor();
  assert.equal(await page.locator("#query").inputValue(),"4");
  assert.ok(await page.evaluate(q=>![...Object.values(localStorage),...Object.values(sessionStorage)]
    .some(v=>v.includes(q)),text));
  assert.deepEqual(errors,[]);
  await page.close();
}

async function reassertionJourney(browser) {
  const page=await browser.newPage({viewport:{width:1200,height:790}});
  page.setDefaultTimeout(8000);
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  const action=name=>page.locator('[data-do="'+name+'"]');
  await page.goto(demo.href);
  await page.getByRole("button",{name:"整理读书笔记",exact:true}).click();
  await page.locator(".meta").filter({hasText:"8 轮对话"}).waitFor();
  let n=8;
  for (const line of ["我说过，随记｜桌上的茶还温着。","随记｜午饭刚吃完。","最后再给我一页目录。"]){
    await action("input").click();
    await page.locator("#write textarea").fill(line);
    await page.locator("#write [type=submit]").click();
    await page.locator(".meta").filter({hasText:(++n)+" 轮对话"}).waitFor();
  }
  await page.locator('.overviewTop [data-do="preferences"]').click();
  const dialog=page.locator("dialog[open]");
  assert.match(await dialog.innerText(),/后续 1 轮相似内容已恢复常规筛选/);
  await action("compareMemory").click();
  const row=dialog.locator(".trialQuote").filter({hasText:"第 7 轮交接未带入，第 9 轮重提"});
  await row.waitFor();
  await page.setViewportSize({width:320,height:680});
  assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth));
  await row.click();
  assert.match(await dialog.innerText(),/第 3 轮曾被省略/);
  await page.keyboard.press("Escape");
  await page.setViewportSize({width:1200,height:790});
  await action("settings").click();
  await action("confirmReset").click();
  await action("reset").click();
  await page.locator(".meta").filter({hasText:"8 轮对话"}).waitFor();
  assert.deepEqual(errors,[]);
  await page.close();
}

// Emulate a read-only session without opening a real project or clipboard.
async function connectionJourney(browser) {
  const page=await browser.newPage({viewport:{width:1024,height:740}});
  page.setDefaultTimeout(8000);
  const requests=[], errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.addInitScript(()=>Object.defineProperty(navigator,"clipboard",{value:{writeText:async text=>{window.copied=text;}}}));
  await page.route("**/api",async route=>{
    const body=route.request().postDataJSON();
    if(body.action==="view"){
      const snapshot=await (await route.fetch()).json();
      snapshot.demo=false;
      snapshot.memory.editable=false;
      snapshot.memory.assist="host";
      snapshot.coverage.assist={added_bytes:0,turns:[],check:[],base_budget:snapshot.budget,limit:512};
      return route.fulfill({json:snapshot});
    }
    requests.push(body);
    if(body.action!=="connection")return route.fulfill({status:403});
    const args=body.checkpoints?["--allow-checkpoints"]:[];
    return route.fulfill({json:{config:{mcpServers:{relay:{command:"sample",args}}},
      toml:'[mcp_servers.constraint-relay]\ncommand = "sample"\nargs = '+JSON.stringify(args)}});
  });
  const action=name=>page.locator('[data-do="'+name+'"]');
  await page.goto(demo.href);
  await action("preferences").click();
  assert.match(await page.locator("dialog").innerText(),/管理交接偏好[\s\S]*--manage-memory/);
  assert.match(await page.locator("dialog").innerText(),/额外核对\s*当前助手/);
  assert.equal(await page.locator("dialog .memoryEdit").count(),0);
  await action("close").click();
  await action("fold:memory").click();
  await page.locator(".excerpt").first().click();
  assert.equal(await page.locator("dialog .ratings").count(),0);
  await action("close").click();
  await action("settings").click();
  await action("connection").click();
  const check=page.locator("#checkpoints"),session=await page.evaluate(()=>data.current);
  assert.equal(await check.isChecked(),false);
  assert.match(await page.locator("dialog").innerText(),/请勿上传或分享/);
  const format=page.locator("#connectionFormat");
  assert.equal(await format.inputValue(),"toml");
  assert.match(await page.locator("#formatHelp").innerText(),/\.codex\/config\.toml/);
  await action("copyConnection").click();
  await page.locator(".connection [role=status]").filter({hasText:"已复制"}).waitFor();
  assert.match(await page.evaluate(()=>window.copied),/^\[mcp_servers\.constraint-relay\]/);
  await format.selectOption("json");
  assert.match(await page.locator("#formatHelp").innerText(),/mcpServers/);
  for(const checkpoints of [false,true]){
    await check.setChecked(checkpoints);
    assert.equal(requests.length,1+Number(checkpoints));
    await action("copyConnection").click();
    await page.locator(".connection [role=status]").filter({hasText:"已复制"}).waitFor();
    assert.deepEqual(requests.at(-1),{action:"connection",session,checkpoints});
    assert.deepEqual(await page.evaluate(()=>JSON.parse(window.copied)),{mcpServers:{relay:{command:"sample",args:checkpoints?["--allow-checkpoints"]:[]}}});
  }
  await action("close").click();
  await action("settings").click();
  await action("connection").click();
  assert.equal(await check.isChecked(),false);
  assert.equal(requests.length,3);
  assert.deepEqual(errors,[]);
  await page.close();
}

// Drive the normal read-only polling path using only disposable demo responses.
async function navigationJourney(browser) {
  const page=await browser.newPage({viewport:{width:1180,height:420},reducedMotion:"reduce"});
  page.setDefaultTimeout(6000);
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  const action=name=>page.locator('[data-do="'+name+'"]').first();
  const focused=selector=>page.evaluate(s=>document.activeElement.matches(s),selector);
  let snapshot,forgotten=false,views=0;
  await page.clock.install();
  await page.route("**/api",async route=>{
    const request=route.request().postDataJSON();
    if(request.action!=="view")return route.abort();
    if(forgotten&&request.session)return route.fulfill({status:400});
    if(!snapshot||forgotten){
      const response=await route.fetch({data:{action:"view",session:forgotten?"example-2":""}});
      snapshot=await response.json();
      snapshot.demo=false;
      snapshot.memory.editable=false;
      if(forgotten)snapshot.sessions=snapshot.sessions.filter(s=>s.id!=="example-1");
      else snapshot.rows.find(r=>r.seq===10).body+="长原话。".repeat(100);
      forgotten=false;
    }
    await route.fulfill({json:{...snapshot,revision:String(++views)}});
  });
  const tick=async()=>{
    const last=views;
    await page.clock.fastForward(10001);
    await page.waitForFunction(()=>!busy);
    assert.ok(views>last);
  };
  await page.goto(demo.href);
  await action("page:list").press("Enter");
  assert.ok(await focused("#main h1"));
  const query=page.locator("#query"),turns=page.locator("#results .turnNo");
  for(const term of ["交付格式使用 PDF","4"]){
    await query.fill(term);
    assert.deepEqual(await turns.allTextContents(),["04"]);
    assert.match(await page.locator("#results .annotation").innerText(),/已失效.*第 10 轮替代/);
  }
  await query.fill("pdf");
  assert.deepEqual(await turns.allTextContents(),["04","10"]);
  await action("filter:change").click();
  assert.deepEqual(await turns.allTextContents(),["10"]);
  await action("filter:all").click();
  await query.fill("");
  assert.equal(await turns.count(),9);
  assert.equal(views,1);

  await page.locator('#results [title="查看第 10 轮原话"]').press("Enter");
  const position=()=>page.evaluate(()=>[window.scrollY,document.querySelector("#reader").scrollTop]);
  await page.evaluate(()=>{window.scrollTo(0,300);document.querySelector("#reader").scrollTop=55;});
  const before=await position();
  assert.ok(before.every(value=>value>0));
  snapshot.sessions[1].turns++;
  await tick();
  assert.deepEqual(await position(),before);
  assert.ok(await focused("#results .currentRow"));
  assert.match(await page.locator("#reader blockquote").innerText(),/Markdown/);
  assert.equal(await page.locator("dialog[open],#toast.on").count(),0);

  // Neither a stable turn count nor a reused row index proves the text is unchanged.
  snapshot.rows.find(r=>r.seq===10).body="<b>新原话</b>";
  await tick();
  assert.match(await page.locator("#results").innerText(),/<b>新原话<\/b>/);
  assert.equal(await page.locator("#results b").count(),0);
  assert.doesNotMatch(await page.locator("#main").innerText(),/长原话/);
  await action("page:review").click();
  await page.locator(".checkCategory summary").nth(1).press("Enter");
  await tick();
  assert.ok(await focused(".checkCategory[open] summary"));
  assert.equal(await page.locator(".checkCategory[open]").count(),2);
  await action("page:history").click();
  await page.locator("#baseRecord").selectOption("0");
  await page.locator("#endRecord").selectOption("1");
  await tick();
  assert.ok(await focused("#endRecord"));
  assert.deepEqual(await page.locator("#pair select").evaluateAll(els=>els.map(el=>el.value)),["0","1"]);

  await page.setViewportSize({width:390,height:620});
  await page.locator('#bar [data-do="menu"]').press("Enter");
  await page.locator('.sessions [data-do="session:1"]').focus();
  const session=snapshot.sessions[1].id;
  snapshot.sessions.reverse();
  await tick();
  assert.ok(await page.evaluate(id=>{
    const el=document.activeElement,rect=el.getBoundingClientRect();
    return el.matches(".sessions button")&&data.sessions[el.dataset.do.split(":")[1]].id===id&&
      el.contains(document.elementFromPoint(rect.x+rect.width/2,rect.y+rect.height/2));
  },session));
  await page.keyboard.press("Escape");
  forgotten=true;
  await tick();
  assert.equal(await page.evaluate(()=>data.current),"example-2");
  assert.doesNotMatch(await page.locator("body").innerText(),/新原话|README/);
  snapshot={version:snapshot.version,project:snapshot.project,agent:snapshot.agent,sessions:[],budget:3600,defaultBudget:3600};
  await tick();
  assert.equal(await page.locator("#main h1").innerText(),"等待第一段会话");
  assert.equal(await page.locator("#results,#reader,.chosen").count(),0);
  await page.locator('#bar [data-do="menu"]').press("Enter");
  await page.locator('#rail [data-do="settings"]').focus();
  await tick();
  assert.ok(await focused('#rail [data-do="settings"]'));
  assert.deepEqual(errors,[]);
  await page.close();
}

async function drawerJourney(browser){
  const page=await browser.newPage({viewport:{width:390,height:700},reducedMotion:"reduce"});
  page.setDefaultTimeout(6000);
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  const menu=page.locator('#bar [data-do="menu"]');
  const press=key=>page.keyboard.press(key);
  const focused=selector=>page.evaluate(s=>document.activeElement.matches(s),selector);
  await page.goto(demo.href);
  for(const width of [390,768,900]){
    await page.setViewportSize({width,height:700});
    await menu.press("Enter");
    assert.equal(await menu.getAttribute("aria-controls"),"rail");
    assert.equal(await menu.getAttribute("aria-expanded"),"true");
    assert.ok(await page.locator("#workspace").evaluate(el=>el.inert));
    assert.ok(await focused("#rail .projectSearch"));
    await press("Shift+Tab");
    assert.ok(await focused('#rail [data-do="settings"]'));
    await press("Tab");
    assert.ok(await focused("#rail .projectSearch"));
    await press("Tab");
    assert.ok(await focused("#rail nav button"));
    await press("Escape");
    assert.ok(await focused('#bar [data-do="menu"]'));
    assert.equal(await menu.getAttribute("aria-expanded"),"false");
    assert.equal(await page.locator("#workspace[inert],#rail:visible").count(),0);
  }
  await menu.press("Enter");
  await press("Enter");
  assert.ok(await focused("#findAll"));
  assert.equal(await page.locator("#workspace[inert],#rail:visible").count(),0);
  await press("Escape");
  assert.ok(await focused('#bar [data-do="menu"]'));
  await menu.press("Enter");
  await page.locator('#rail [data-do="page:list"]').press("Enter");
  assert.ok(await focused("#main h1"));
  await menu.press("Enter");
  await page.setViewportSize({width:1024,height:700});
  await page.waitForFunction(()=>!document.querySelector("#workspace").inert);
  assert.equal(await menu.getAttribute("aria-expanded"),"true");
  await menu.press("Enter");
  assert.equal(await menu.getAttribute("aria-expanded"),"false");
  assert.equal(await page.locator("#rail:visible").count(),0);
  assert.deepEqual(errors,[]);
  await page.close();
}

async function auditJourney(browser) {
  const page=await browser.newPage({viewport:{width:1200,height:800}});
  page.setDefaultTimeout(8000);
  const errors=[];
  let requests=0;
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",()=>requests++);
  await page.addInitScript(()=>{
    window.auditWrites=0;
    Object.defineProperty(navigator,"clipboard",{value:{writeText:async()=>window.auditWrites++}});
    const save=Storage.prototype.setItem;
    Storage.prototype.setItem=function(...args){
      if(document.querySelector("dialog[open] .audit"))window.auditWrites++;
      return save.apply(this,args);
    };
  });
  const action=name=>page.locator('[data-do="'+name+'"]');
  const open=page.locator('nav [data-do="audit"]');
  const dialog=page.locator("dialog[open]");
  const scope=dialog.getByRole("combobox",{name:"核对范围"});
  const input=dialog.getByRole("textbox",{name:"待核对摘要"});
  const result=dialog.locator("#auditResult");
  const closed=()=>page.locator("#summary").waitFor({state:"detached"});
  await page.goto(demo.href);
  await action("fold:trace").click();
  await page.locator(".checkpoint").nth(2).press("Enter");
  const before=requests;
  await open.press("Enter");
  assert.equal(await scope.inputValue(),"2");
  assert.match(await dialog.innerText(),/当时带入的 8 条原话/);
  assert.ok(await input.evaluate(el=>el===document.activeElement));
  await input.press("Shift+Tab");
  assert.ok(await scope.evaluate(el=>el===document.activeElement));
  await action("sampleAudit").click();
  await result.locator("summary").click();
  assert.match(await result.locator(".matched").innerText(),/交付格式使用 PDF/);
  assert.match(await result.locator(".absent").innerText(),/Windows 和 Mac/);
  assert.doesNotMatch(await dialog.textContent(),/Markdown|第 10 轮|#10|旧句|怎么卸载|给助手/);
  assert.equal(await dialog.locator('#repair,[data-do="copyRepair"],.older').count(),0);
  await scope.press("End");
  assert.equal(await scope.inputValue(),"0");
  assert.equal(await result.textContent(),"");
  assert.doesNotMatch(await input.inputValue(),/PDF|离线运行|密钥/);
  await action("sampleAudit").click();
  assert.match(await result.textContent(),/当时带入 3 条，匹配 2 条/);
  assert.doesNotMatch(await result.textContent(),/PDF|离线运行|密钥/);
  const paste="交付格式使用 PDF。\nLOCAL_ONLY";
  await input.fill(paste);
  assert.equal(await result.textContent(),"");
  await scope.selectOption("latest");
  await action("auditNow").press("Enter");
  assert.match(await result.locator(".older").innerText(),/交付格式使用 PDF/);
  assert.match(await dialog.locator("#repair").inputValue(),/把 PDF 改成 Markdown/);
  await scope.selectOption("1");
  assert.equal(await result.textContent(),"");
  assert.equal(await input.inputValue(),paste);
  await action("auditNow").click();
  assert.doesNotMatch(await result.textContent(),/Markdown|第 10 轮|Windows 和 Mac|密钥|LOCAL_ONLY/);
  assert.equal(await dialog.locator("#repair").count(),0);
  await page.setViewportSize({width:320,height:660});
  assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth));
  await page.keyboard.press("Escape");
  await closed();
  await page.setViewportSize({width:1200,height:800});
  // Two handoffs can be generated at the same turn with different selections.
  // Keep the second one in this disposable tab only.
  await page.evaluate(()=>data.history.push({...data.history[2],selected:1,indexes:[3]}));
  await open.click();
  assert.equal(await scope.inputValue(),"2","dialog changes must leave the selected handoff intact");
  assert.equal(await input.inputValue(),"");
  const labels=await scope.locator("option").filter({hasText:"第 9 轮"}).allTextContents();
  assert.equal(new Set(labels).size,2);
  await scope.selectOption("3");
  await input.fill("交付格式使用 PDF。");
  await action("auditNow").click();
  assert.match(await result.textContent(),/当时带入 1 条，匹配 1 条/);
  assert.equal(await result.locator(".absent,.older,#repair").count(),0);
  await action("close").click();
  await closed();
  assert.equal(requests,before,"auditing and changing the reference must stay offline");

  // The seventh-turn receipt skipped three earlier notes. A turn cutoff alone
  // would treat these as missing, even though they weren't sent in the handoff.
  await action("session:8").click();
  await page.locator(".sessionLabel").filter({hasText:"整理读书笔记"}).waitFor();
  await action("page:history").click();
  await page.locator("#baseRecord").selectOption("0");
  await page.locator("#endRecord").selectOption("1");
  await open.click();
  assert.equal(await scope.inputValue(),"1");
  await input.fill("每章只选两句摘录。");
  await action("auditNow").click();
  assert.match(await result.textContent(),/当时带入 4 条，匹配 1 条/);
  assert.doesNotMatch(await result.textContent(),/桌上的茶|纸质目录|靠窗|术语索引/);
  assert.equal(await page.evaluate(()=>window.auditWrites),0);
  assert.deepEqual(errors,[]);
  await page.close();
}

async function exportJourney(browser) {
  const page=await browser.newPage({viewport:{width:1280,height:800},acceptDownloads:true,reducedMotion:"reduce"});
  page.setDefaultTimeout(8000);
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.addInitScript(()=>Object.defineProperty(navigator,"clipboard",{value:{writeText:async text=>{window.copied=text;}}}));
  await page.goto(demo.href);
  const open=page.locator('[data-do="compose"]');
  const dialog=page.locator("dialog[open]");
  const field=name=>dialog.locator('[data-context="'+name+'"]');
  const source=text=>dialog.locator(".ctx-list label").filter({hasText:text}).locator("input");
  const metadata=dialog.getByRole("checkbox",{name:"附上项目名和助手"});
  const output=field("output");
  await open.waitFor();
  const original=await page.evaluate(()=>data.brief);
  assert.match(original,/交付格式/,"the preview must actually contain the prior subject");
  page.on("request",r=>{if(new URL(r.url()).pathname==="/api")errors.push("export contacted the API");});
  await open.click();
  const initial=await output.inputValue();
  assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth));
  assert.equal(await metadata.isChecked(),false);
  assert.match(initial,/把 PDF 改成 Markdown。/);
  assert.doesNotMatch(initial,/atlas-web|codex|example-1|交付格式|轮次　/);
  await field("none").click();
  await source("把 PDF 改成 Markdown。").check();
  const one=await output.inputValue();
  assert.match(one,/### 第 10 轮[\s\S]*把 PDF 改成 Markdown。[\s\S]*第 4 轮/);
  assert.match(one,/条约束未选/);
  assert.doesNotMatch(one,/交付格式|修改源代码|atlas-web|codex|example-1/);
  await field("copy").click();
  assert.equal(await page.evaluate(()=>window.copied),one);
  await metadata.press("Space");
  const withMeta=await output.inputValue();
  assert.match(withMeta,/项目　atlas-web\n助手　codex/);
  assert.doesNotMatch(withMeta,/交付格式|修改源代码|example-1|轮次　/);
  const [download]=await Promise.all([page.waitForEvent("download"),field("download").click()]);
  assert.equal(download.suggestedFilename(),"handoff.md");
  assert.equal(await readFile(await download.path(),"utf8"),withMeta);
  await download.delete();
  await metadata.uncheck();
  assert.equal(await output.inputValue(),one);
  await field("next").fill("仅本次编辑。\n```\n# 人工补充");
  assert.ok((await output.inputValue()).endsWith("````text\n仅本次编辑。\n```\n# 人工补充\n````\n"));
  assert.equal(await dialog.locator(".ctx-compose details pre").textContent(),original);
  await page.keyboard.press("Escape");
  await page.locator(".ctx-compose").waitFor({state:"detached"});
  assert.equal(await page.evaluate(()=>data.brief),original);

  await page.setViewportSize({width:320,height:680});
  await open.click();
  assert.equal(await output.inputValue(),initial);
  assert.equal(await field("next").inputValue(),"");
  await metadata.check();
  assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth));
  await dialog.getByRole("button",{name:"关闭",exact:true}).click();
  await open.click();
  assert.equal(await metadata.isChecked(),false);
  assert.equal(await output.inputValue(),initial);
  await page.keyboard.press("Escape");
  await page.locator(".ctx-compose").waitFor({state:"detached"});

  // Separate excerpts from the same turn must not authorize each other's details.
  await page.evaluate(()=>relayContext.open({...data,rows:[
    {seq:20,state:"active",category:"rule",included:false,body:"全程不要删除草稿。"},
    {seq:20,state:"active",category:"goal",included:true,body:"删除测试副本。"},
    {seq:21,state:"active",category:"goal",included:false,body:"整理附录。",paused_by:22}
  ]}));
  const partial=await output.inputValue();
  assert.match(partial,/1 条约束未选/);
  assert.match(partial,/确认适用范围和授权前不要执行/);
  assert.match(partial,/删除测试副本/);
  assert.doesNotMatch(partial,/草稿|删除要求可能冲突|附录|目标仍在暂缓|第 2[12] 轮/);
  await metadata.check();
  const annotated=await output.inputValue();
  assert.match(annotated,/项目　atlas-web\n助手　codex/);
  assert.equal(annotated.slice(annotated.indexOf("## 交接边界")),partial.slice(partial.indexOf("## 交接边界")));
  assert.doesNotMatch(annotated,/草稿|删除要求可能冲突|附录|目标仍在暂缓|第 2[12] 轮/);
  await metadata.uncheck();
  await field("all").click();
  const all=await output.inputValue();
  assert.match(all,/删除要求可能冲突（第 20 轮）/);
  assert.match(all,/目标仍在暂缓（第 21 轮）/);
  assert.match(all,/第 22 轮暂缓/);
  await field("preview").click();
  assert.equal(await output.inputValue(),partial);
  assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth));
  assert.deepEqual(errors,[]);
  await page.close();
}

async function adjacentJourney(browser){
  const page=await browser.newPage({viewport:{width:1240,height:820},reducedMotion:"reduce"});
  const errors=[],calls=[];
  page.on("pageerror",error=>errors.push(error.message));
  page.on("request",request=>{
    const url=new URL(request.url());
    if(url.origin!==demo.origin)errors.push("external request");
    if(url.pathname==="/api")calls.push(request.method());
  });
  page.setDefaultTimeout(6000);
  await page.clock.install();
  await page.goto(demo.href);
  await page.locator('nav [data-do="page:list"]').click();
  await page.locator(".excerpt").filter({hasText:"全程不要修改源代码"}).click();
  const panel=page.locator("#reader .nearbyQuotes");
  const before=await page.evaluate(()=>[data.brief,JSON.stringify(data.history)]);
  const start=calls.length;
  assert.equal(await panel.getAttribute("open"),null);
  await panel.locator("summary").press("Enter");
  assert.equal(await panel.locator(".nearbyTurn:visible").count(),2);
  assert.deepEqual(await panel.locator("small").allTextContents(),["第 1 轮 · 预览已包含","第 3 轮 · 预览已包含"]);
  await panel.locator("summary").press("Space");
  assert.equal(await panel.locator(".nearbyBody").isVisible(),false);
  assert.deepEqual(await page.evaluate(()=>[data.brief,JSON.stringify(data.history)]),before);
  assert.equal(calls.length,start);
  await page.locator("#reader .taken").first().click();
  await page.locator(".excerpt").filter({hasText:"各一版"}).click();
  const dialog=page.locator("dialog[open]");
  await dialog.locator(".nearbyQuotes summary").click();
  const past=dialog.locator(".nearbyBody");
  assert.match(await past.innerText(),/第 2 轮 · 当时已带入/);
  assert.doesNotMatch(await past.innerText(),/第 4 轮|PDF/);
  await page.keyboard.press("Escape");
  await page.keyboard.press("Escape");
  await page.setViewportSize({width:320,height:700});
  await page.evaluate(()=>{
    const row=(seq,body,extra={})=>({seq,body,state:"active",included:false,category:"goal",...extra});
    data.rows=[row(3,"EARLIER"),row(4,"HIDDEN",{state:"filtered"}),row(4,"TEMP",{turn_only:true}),
      row(4,"WITHHELD",{withheld:true}),row(5,"备选词也一样。"),row(6,"<b>原样</b>"+"x".repeat(140)),
      row(6,"第二句",{included:true}),row(7,"LATER")];
    data.rows.forEach((r,index)=>r.index=index);
    describe(data.rows[4]);
  });
  await dialog.locator(".nearbyQuotes summary").click();
  assert.equal(await past.locator(".nearbyLine").count(),2);
  assert.equal(await past.locator("b").count(),0);
  assert.match(await past.innerText(),/<b>原样<\/b>/);
  assert.match(await past.innerText(),/第 6 轮 · 未带入预览/);
  assert.doesNotMatch(await past.innerText(),/EARLIER|LATER|HIDDEN|TEMP|WITHHELD/);
  assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth));
  assert.deepEqual(errors,[]);
  await page.close();
}

async function journey(browser) {
  if(process.argv[2])return hostJourney(browser, process.argv[2]);
  await require("./first_run.cjs")(browser);
  await exportJourney(browser);
  await auditJourney(browser);
  await navigationJourney(browser);
  await drawerJourney(browser);
  await readmeJourney(browser);
  await memoryJourney(browser);
  await reassertionJourney(browser);
  await topicJourney(browser);
  await connectionJourney(browser);
  await adjacentJourney(browser);
  const page = await browser.newPage({viewport: {width: 1440, height: 960}, acceptDownloads: true});
  page.setDefaultTimeout(10000);
  const errors = [];
  const localRequests=[];
  page.on("request", request=>{
    const target=new URL(request.url());
    if(target.protocol==="blob:"||target.protocol==="data:")return;
    if(target.origin!==new URL(demo.href).origin) errors.push("unexpected external resource");
    if(target.pathname==="/api")localRequests.push(target.pathname);
  });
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
  // Details are mounted on demand. Toggling a panel never loads more data,
  // delivers a handoff, or persists the session ID or quotes in web storage.
  const details = page.locator("#results,.plot,.revisionLine,.readout,.capacity");
  assert.equal(await details.count(),0);
  assert.equal(await page.locator('.foldSwitch[aria-expanded="false"]').count(),3);
  await visible("[data-do='fold:memory']","9 条");
  await visible("[data-do='fold:changes']","新增 2");
  await visible("[data-do='fold:changes']","移出 1");
  const startRequests=localRequests.length;
  await action("fold:memory").press("Space");
  assert.equal(await page.locator(".excerpt").count(),9);
  assert.equal(await page.locator(".plot,.readout").count(),0);
  assert.equal(await action("fold:memory").getAttribute("aria-expanded"),"true");
  await action("filter:rule").click();
  await action("fold:changes").press("Enter");
  await visible(".revisionLine.new","改成 Markdown");
  assert.equal(await page.locator(".excerpt").count(),3);
  await action("raw").click();
  await visible(".preview pre","Markdown");
  await action("fold:changes").click();
  await action("fold:memory").click();
  assert.equal(await details.count(),0);
  await action("fold:trace").click();
  assert.equal(await page.locator(".plot").count(),1);
  assert.equal(await page.locator("#results,.preview").count(),0);
  assert.equal(localRequests.length,startRequests);
  assert.ok(await page.evaluate(()=>{
    const stored=Object.keys(sessionStorage).filter(k=>k.startsWith("relayOverview:"));
    return stored.length===1&&stored[0]==="relayOverview:"+data.viewKey&&
      /^[0-9a-f]{24}$/.test(data.viewKey)&&sessionStorage.getItem(stored[0])==="trace";
  }));
  await page.reload();
  await visible("h1.sessionLabel","编写双语使用指南");
  assert.equal(await action("fold:trace").getAttribute("aria-expanded"),"true");
  assert.equal(await page.locator("#results,.preview").count(),0);
  await page.locator(".checkpoint").nth(1).press("Enter");
  await visible(".chartHead","第 6 轮交接");
  await page.keyboard.press("Escape");
  assert.equal(await page.locator("#results,.preview").count(),0);
  await action("type:rule").click();
  assert.equal(await page.locator(".excerpt").count(),3);
  assert.equal(await action("fold:memory").getAttribute("aria-expanded"),"true");
  await action("fold:changes").click();
  assert.equal(await action("fold:all").textContent(),"收起全部");
  await action("fold:all").click();
  assert.equal(await details.count(),0);
  assert.equal(await page.evaluate(()=>Object.keys(sessionStorage).some(k=>k.startsWith("relayOverview:"))),false);
  await action("fold:all").click();
  assert.equal(await page.locator(".excerpt").count(),9);
  assert.equal(await page.locator(".preview pre").count(),0);
  // Empty command palette uses only already-loaded metadata. It never
  // triggers a project-wide search or a new delivery in the background.
  const requestsBeforeCommands=localRequests.length;
  await page.keyboard.press("Control+k");
  await visible("#matches .quick","检查哪些要求会带入");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await visible(".ctx-summary","已带入");
  assert.equal(localRequests.length,requestsBeforeCommands);
  await page.locator("nav [data-do='page:overview']").click();
  await action("settings").click();
  await action("cover").click();
  assert.equal(await page.locator("html").getAttribute("data-cover"),"off");
  await page.keyboard.press("Escape");
  await page.reload();
  await visible("h1.sessionLabel","编写双语使用指南");
  assert.equal(await page.locator("html").getAttribute("data-cover"),"off");
  await action("settings").click();
  await action("cover").click();
  await action("close").click();
  await page.locator("#bar [data-do=theme]").click();
  await page.waitForFunction(()=>getComputedStyle(document.querySelector("#workspace"),"::before").backgroundImage.includes("coast-night.webp"));
  await page.locator("#bar [data-do=theme]").click();
  assert.equal(await page.locator("html").getAttribute("data-cover"),"on");
  await action("filter:rule").click();
  assert.equal(await action("type:rule").getAttribute("aria-pressed"),"true");
  assert.equal(await page.locator(".memories .counter").textContent(),"3");
  await action("type:rule").click();
  assert.equal(await page.locator(".memories .counter").textContent(),"9");
  await page.emulateMedia({reducedMotion:"reduce"});
  await page.keyboard.press("/");
  await page.locator("#query").fill("Markdown");
  assert.equal(await page.locator(".memories .counter").textContent(),"1");
  assert.equal(await page.locator("#main").evaluate(el=>el.getAnimations({subtree:true}).length),0);
  await page.locator("nav [data-do='page:overview']").click();
  await page.emulateMedia({reducedMotion:"no-preference"});
  await page.waitForFunction(()=>document.getAnimations().length===0);
  // Follow one strand back to its source. The checkpoint wins the
  // hit-test when a line and a time marker share the same coordinates.
  const linePosition=await page.locator(".fiber .hitPath").first().evaluate(el=>{
    const box=el.ownerSVGElement.getBoundingClientRect();
    for(let i=1;i<80;i++){
      const p=el.getPointAtLength(el.getTotalLength()*i/80);
      const x=box.left+box.width*p.x/1000, y=box.top+box.height*p.y/120;
      if(document.elementFromPoint(x,y)===el)return {x,y};
    }
  });
  assert.ok(linePosition, "no clickable segment of an actual source");
  await page.mouse.move(linePosition.x,linePosition.y);
  await visible(".traceHint","第 1 轮");
  await page.mouse.click(linePosition.x,linePosition.y);
  await visible("#dialog blockquote","README");
  await action("close").click();
  await page.locator(".checkpoint").nth(1).click();
  await visible(".chartHead","第 6 轮交接");
  await visible(".retrospective","第 6 轮");
  assert.equal(await page.locator(".excerpt").count(),6);
  assert.equal(await page.locator(".excerpt").filter({hasText:"Markdown"}).count(),0);
  await visible(".excerpt","交付格式使用 PDF");
  assert.equal(await action("compact").count(),0);
  await action("type:rule").click();
  assert.equal(await page.locator(".excerpt").count(),2);
  await page.locator(".checkpoint.chosen").press("ArrowLeft");
  await visible(".chartHead","第 3 轮交接");
  await page.keyboard.press("ArrowRight");
  await visible(".chartHead","第 6 轮交接");
  await page.keyboard.press("Escape");
  await visible(".chartHead","交接轨迹");
  await action("expand").click();
  assert.ok(await page.locator(".overview.expanded .chart").count());
  await action("expand").click();
  await action("page:history").click();
  await visible(".pairDiff .minus","交付格式使用 PDF");
  await page.locator("#baseRecord").selectOption("0");
  await page.locator("#endRecord").selectOption("2");
  assert.equal(await page.locator(".pairDiff .diffGroup.plus .diffRow").count(),5);
  assert.equal(await page.locator(".pairDiff .diffGroup.minus").count(),0);
  await action("record:1").click();
  await visible(".retrospective","第 6 轮");
  await page.keyboard.press("Escape");
  await page.locator("nav [data-do='page:list']").click();
  await page.locator(".excerpt").filter({hasText:"全程不要修改源代码"}).click();
  await visible("#reader blockquote","全程不要修改源代码");
  assert.equal(await page.locator("#reader .taken").count(),3);
  await page.locator("#reader .taken").first().click();
  await visible(".chartHead","第 3 轮交接");
  await page.keyboard.press("Escape");

  // Test a count-only legacy receipt and a five-digit turn number without
  // creating fictitious persistent history or making a request to a model.
  await page.evaluate(()=>{
    delete data.history[1].indexes;
    data.history[1].turn=10023;
    render();
  });
  await page.locator(".checkpoint").nth(1).click();
  await visible("#results","只有统计");
  assert.equal(await page.locator(".excerpt").count(),0);
  await page.locator('nav [data-do="audit"]').click();
  await visible("#auditHint","缺少完整的原话索引");
  assert.equal(await page.locator("#auditScope").inputValue(),"1");
  assert.ok(await action("auditNow").isDisabled()&&await action("sampleAudit").isDisabled());
  assert.equal(await page.locator("#auditResult").textContent(),"");
  await page.locator("#auditScope").selectOption("latest");
  assert.ok(await action("auditNow").isEnabled());
  await action("close").click();
  await page.keyboard.press("Escape");
  await page.reload();
  await visible("h1.sessionLabel","编写双语使用指南");

  await action("session:7").click();
  await visible("h1.sessionLabel","搜索建议的去留");
  assert.equal(await details.count(),0);
  await action("fold:all").click();
  await visible("#results .annotation","第 6 轮恢复");
  await page.locator(".excerpt").filter({hasText:"开发搜索建议"}).click();
  await visible("#dialog .eventQuote","取消搜索建议");
  await visible("#dialog .eventQuote","恢复原来的搜索建议");
  await action("close").click();
  await page.locator(".checkpoint").nth(1).click();
  await visible(".chartHead","第 5 轮交接");
  await visible("#results","取消搜索建议");
  assert.equal(await page.locator(".excerpt").filter({hasText:"开发搜索建议"}).count(),0);
  await page.keyboard.press("Escape");
  await action("session:0").click();
  await visible("h1.sessionLabel","编写双语使用指南");

  const changed = page.locator(".revisionLine.new").filter({hasText:"把 PDF 改成 Markdown"});
  await changed.hover();
  assert.ok(await page.locator(".wires.tracing .traced").count());
  await changed.click();
  await visible("#dialog .predecessor", "交付格式使用 PDF");
  await page.locator("#dialog .predecessor").click();
  await visible("#dialog", "第 10 轮的更新");
  await action("close").click();
  await action("session:6").click();
  await visible("h1.sessionLabel","报告交付格式");
  assert.equal(await details.count(),0);
  await action("fold:changes").click();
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
  assert.equal(await page.locator("#auditScope").inputValue(),"latest");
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
  assert.equal(await hit.locator("mark").innerText(),"生产环境");
  await page.locator("#findAll").press("ArrowDown");
  assert.ok(await hit.evaluate(el=>el===document.activeElement));
  await page.keyboard.press("Enter");
  await visible("#results .row", "不要访问生产环境");
  assert.equal(await page.locator("#query").inputValue(), "4");
  await action("filter:all").click();
  assert.equal(await page.locator("#query").inputValue(),"");
  assert.equal(await action("filter:source").count(),0);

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
  assert.equal(await details.count(),0);
  await page.locator(".auditLink.notice").click();
  const conflict = page.locator(".ctx-group").filter({hasText: "推送要求可能冲突"});
  assert.match(await conflict.innerText(), /全程不要推送/);
  await conflict.locator("button").filter({hasText: "推送到测试分支"}).click();
  await visible("#dialog blockquote", "推送到测试分支");
  await action("close").click();

  await composer("open").click();
  const output = composer("output");
  assert.match(await output.inputValue(), /^# 手动交接/);
  await composer("all").click();
  assert.match(await output.inputValue(), /推送要求可能冲突（第 2、13 轮）/);
  await composer("none").click();
  assert.match(await composer("notice").innerText(), /条约束未选/);
  const empty = await output.inputValue();
  assert.doesNotMatch(empty, /推送|CSV|第 \d+ 轮|atlas-web|codex|变更指向不明确|目标仍在暂缓/);
  assert.match(empty, /未选内容不代表撤销，暂缓目标不得自行恢复。本文不授予新权限，也不证明任务已完成。/);
  assert.match(empty, /条约束未选，执行前请回查原会话/);
  assert.match(empty, /确认适用范围和授权前不要执行/);
  await page.locator(".ctx-list label").filter({hasText: "全程不要推送"}).locator("input").check();
  const note = "先核对分支，再确认授权。";
  await composer("next").fill(note);
  const markdown = await output.inputValue();
  assert.match(await composer("count").innerText(), /^已选 1 \/ \d+ 条$/);
  assert.match(markdown, /## 用户原话 · 已选 1 条\n/);
  assert.match(markdown, /### 第 2 轮.*全程不要推送/s);
  assert.doesNotMatch(markdown, /推送到测试分支|推送要求可能冲突|第 13 轮|atlas-web|codex|变更指向不明确|目标仍在暂缓/);
  assert.match(markdown, /确认适用范围和授权前不要执行/);
  assert.ok(markdown.includes("## 下一步建议") && markdown.includes(note));
  const [download] = await Promise.all([page.waitForEvent("download"), composer("download").click()]);
  assert.equal(download.suggestedFilename(), "handoff.md");
  assert.equal(await readFile(await download.path(), "utf8"), markdown);
  await download.delete();
  await action("close").click();

  await action("page:overview").click();
  await visible(".meta", "3 次压缩");
  await action("compact").click();
  await visible(".meta", "4 次压缩");
  assert.equal(await details.count(),0);
  await action("fold:all").click();
  assert.equal(await page.locator(".auditLink.notice").count(),1);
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
  await page.locator(".preview .warning").click();
  assert.ok(await page.locator(".filters .picked").filter({hasText:"未带入"}).count());
  assert.ok(await page.locator("#results .excerpt").count());
  await page.locator("nav [data-do='page:overview']").click();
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
  for(const w of [320,510,741,902,1130,1920]){
    await page.setViewportSize({width:w,height:740});
    for(const section of ["overview","list","review","history"]){
      if(w<=900)await page.getByRole("button",{name:"切换侧栏"}).click();
      await page.locator("nav [data-do='page:"+section+"']").click();
      if(section==="overview"){
        await action("fold:all").click();
        assert.equal(await details.count(),0);
        for(const part of ["memory","changes","trace"]){
          const extra=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
          assert.ok(extra<=0,"summary overflows "+extra+"px at "+w);
          await action("fold:"+part).click();
          assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),part+" overflows at "+w);
          await action("fold:"+part).click();
        }
        await action("fold:all").click();
      }
      const extra=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
      assert.ok(extra<=0,section+" overflows "+extra+"px at "+w);
    }
  }
  assert.deepEqual(errors, []);
}

let demo;
const screenshots = process.argv[2] === "--screenshots";
async function main() {
  const child = spawn("python", ["-B", "-X", "utf8", "-m", "constraint_relay", "dashboard", "--demo", "--no-open", "--agent", screenshots ? "codex" : process.argv[2]||"codex"], {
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
    if (screenshots) await require("./screenshots.cjs")(browser, demo);
    else await journey(browser);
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

main().then(() => console.log(screenshots ? "Demo screenshots updated" : "Dashboard browser journeys passed")).catch(error => {
  const report = error.stack || String(error);
  console.error(demo ? report.replaceAll(demo.hash.slice(1), "[redacted]") : report);
  process.exitCode = 1;
});
