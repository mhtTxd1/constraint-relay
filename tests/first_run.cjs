"use strict";
// A non-demo manager in a disposable workspace. It never opens a user project.
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const path = require("node:path");
const {createInterface} = require("node:readline");

const fixture = String.raw`
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import sys, threading
from constraint_relay.engine import Ledger
from constraint_relay.dashboard import Workspace, server
with TemporaryDirectory() as tmp:
    root, home = Path(tmp)/"field-notes", Path(tmp)/"store"
    root.mkdir()
    ws = Workspace(root, home, "codex", 900, manage_memory=True)
    with server(ws, 0) as app:
        worker = threading.Thread(target=app.serve_forever, daemon=True)
        worker.start()
        try:
            print(f"http://{app.authority}/#{app.key}")
            for message in sys.stdin:
                if message.strip() == "check":
                    assert not home.exists()
                else:
                    with closing(Ledger(home)) as db:
                        db.record(root, "codex", "scratch", message.strip())
                print("ok")
        finally:
            app.shutdown()
            worker.join()
`;

module.exports = async (browser, inspect) => {
  const child=spawn("python",["-B","-X","utf8","-u","-c",fixture],{
    cwd:path.resolve(__dirname,".."), windowsHide:true, stdio:["pipe","pipe","inherit"]
  });
  const closed=once(child,"close"), lines=createInterface({input:child.stdout});
  const next=async()=>{
    const signal=AbortSignal.timeout(15000);
    const [message]=await Promise.race([once(lines,"line",{signal}),
      closed.then(()=>{throw Error("Test server ended early");})]);
    return message;
  };
  const send=async text=>{
    const reply=next();
    child.stdin.write(text+"\n");
    assert.equal(await reply,"ok");
  };
  const page=await browser.newPage({viewport:{width:1280,height:820},acceptDownloads:true});
  const errors=[], writes=[], checks=[];
  page.setDefaultTimeout(7000);
  try{
    const local=new URL(await next());
    assert.equal(local.hostname,"127.0.0.1");
    page.on("pageerror",e=>errors.push(e.message));
    page.on("request",r=>{
      const url=new URL(r.url());
      if(url.origin!==local.origin)errors.push("external request");
      if(url.pathname!=="/api")return;
      const body=r.postDataJSON();
      if(body.action==="defaults")writes.push(body);
      else if(body.action==="validate")checks.push(body);
      else if(body.action!=="view")errors.push("unexpected request");
    });
    page.on("download",()=>errors.push("stale download"));
    await page.addInitScript(()=>{
      Object.defineProperty(navigator,"clipboard",{value:{writeText:async value=>{window.copied=value;}}});
    });
    await page.goto(local.href);
    const action=name=>page.locator('[data-do="'+name+'"]').first();
    const control=name=>page.locator('[data-context="'+name+'"]');
    const form=page.locator(".initialPrefs");
    await form.getByRole("group",{name:"交接模式"}).waitFor();
    const edit=async(name,op,value,status=200)=>{
      const stamp=await page.evaluate(()=>data.memory.stamp);
      const [reply]=await Promise.all([page.waitForResponse(r=>r.url()===local.origin+"/api"&&
        r.request().postDataJSON().action==="defaults"),action(name).press("Enter")]);
      assert.equal(reply.status(),status);
      await page.waitForFunction(()=>!busy);
      assert.deepEqual(writes.at(-1),{action:"defaults",op,value,stamp,budget:900});
      if(status===200){
        assert.equal(await action(name).getAttribute("aria-pressed"),"true");
        assert.ok(await action(name).evaluate(b=>document.activeElement===b));
      }
    };
    assert.equal(await page.locator(".initialPrefs .previewLine, .initialPrefs [data-do=feedback]").count(),0);
    assert.equal(await action("memoryQuotes:standard").getAttribute("aria-pressed"),"true");
    assert.equal(await action("memoryAssist:off").getAttribute("aria-pressed"),"true");
    await send("check");
    if(inspect)await inspect(page,"first");
    await edit("memoryAssist:host","assist","host");
    await page.setViewportSize({width:355,height:700});
    await edit("memoryQuotes:compact","quotes","compact");
    await edit("memoryMode:classic","mode","classic");
    assert.ok(await form.evaluate(el=>el.scrollWidth<=el.clientWidth));
    await page.reload();
    await form.waitFor();
    if(inspect)await inspect(page,"narrow");
    assert.equal(await action("memoryQuotes:compact").getAttribute("aria-pressed"),"true");
    assert.equal(await action("memoryAssist:host").getAttribute("aria-pressed"),"true");
    assert.equal(await action("memoryMode:classic").getAttribute("aria-pressed"),"true");
    // The first prompt wins against a stale edit. Keep the saved preferences.
    await page.clock.install();
    await page.clock.pauseAt(new Date(Date.now()+1000));
    await send("The gallery accent is lavender.");
    await send("Write the museum guide.");
    await edit("memoryAssist:off","assist","off",409);
    assert.equal(await action("memoryMode:adaptive").isDisabled(),true);
    await action("refreshMemory").press("Enter");
    await page.waitForFunction(()=>!busy&&data.current==="scratch");
    assert.equal(await form.count(),0);
    assert.deepEqual(await page.evaluate(()=>[data.memory.assist,data.memory.mode,data.memory.quotes]),
      ["host","classic","compact"]);
    await page.setViewportSize({width:1180,height:770});
    // Copy a current export, then veto a source while the composer is open.
    await action("compose").click();
    await control("next").fill("This edit must stay in the browser");
    await control("copy").click();
    await page.waitForFunction(()=>window.copied?.includes("lavender"));
    await page.evaluate(()=>window.copied="");
    await send("Never quote turn 1.");
    await control("download").click();
    await control("notice").filter({hasText:"请刷新"}).waitFor();
    assert.ok(await control("copy").isDisabled());
    assert.ok(await control("download").isDisabled());
    await page.keyboard.press("Escape");
    await action("compose").click();
    await control("copy").click();
    await control("notice").filter({hasText:"请刷新"}).waitFor();
    assert.equal(await page.evaluate(()=>window.copied),"");
    await page.keyboard.press("Escape");
    await action("refresh").click();
    await page.waitForFunction(()=>!busy&&data.turns===3);
    await action("compose").click();
    await control("copy").click();
    await page.waitForFunction(()=>window.copied?.includes("museum"));
    const fresh=await page.evaluate(()=>window.copied);
    assert.doesNotMatch(fresh,/lavender|This edit/);
    assert.match(fresh,/用户已要求不引用/);
    assert.equal(checks.length,4);
    for(const check of checks){
      assert.deepEqual(Object.keys(check).sort(),["action","session","stamp"]);
      assert.equal(check.session,"scratch");
      assert.match(check.stamp,/^[0-9a-f]{32}$/);
    }
    assert.deepEqual(errors,[]);
  }finally{
    lines.close();
    child.stdin.end();
    await page.close();
    const watchdog=setTimeout(()=>child.kill(),6000);
    try{assert.equal((await closed)[0],0);}finally{clearTimeout(watchdog);}
  }
};
