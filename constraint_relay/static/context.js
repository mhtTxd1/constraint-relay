"use strict";

// Keep the dashboard's classic-script surface small. Read the current snapshot
// on demand, since ui.js starts loading it before this script is evaluated.
function reviewIssues() { return relayContext.issues(data); }
function reviewPage() { return relayContext.page(data); }
function openComposer() { relayContext.open(data); }

const relayContext = (() => {
  const boundary = /全程|整个项目|不要|禁止|不准|不能|不允许|别改|不得|请勿|保持离线|先别|不改|必须|只允许|仅限|只能|等我确认|除非|如果|仅.{1,16}使用|仅在|\b(?:never|must|only|do not|don't|until|without|unless|always|offline|if|no push|no deploy)\b/i;
  const restricted = r => r.category === "rule" || boundary.test(r.body);
  const sources = snapshot => snapshot.rows.filter(r => r.state === "active");
  const categories = new Map([["rule","约束"],["goal","目标"],["change","变更"],["note","备注"]]);
  const actions = [
    ["推送", /推送|\bpush\b/i], ["提交", /提交|\bcommit\b/i],
    ["部署", /部署|\bdeploy\b/i], ["发布", /发布|\bpublish\b/i],
    ["删除", /删除|\bdelete\b/i]
  ];
  const negative = /禁止|不要|不能|不准|不允许|不得|请勿|先别|别|暂缓|取消|撤销|不再|暂不|严禁|不可|\b(?:no|never|not|don't|cannot|without|avoid|cancel)\b/i;
  const demand = /^(?:请|现在|直接|立即|马上|立刻|开始|必须|需要|然后|再|继续|可以|将|把|please\b|must\b|git\b|now\b|\s)*$/i;
  const replacement = /^(?:请)?(?:把|将|replace\s+)\s*([\p{L}\d_.-]{1,30}?)\s*(?:改成|改为|换成|替换为|\s+with\s+)\s*\S/iu;

  function issues(snapshot) {
    if (!snapshot?.rows) return [];
    const rows = sources(snapshot), result = [];
    function add(title, hint, items) {
      if (items.length) result.push({title, hint, rows: [...new Set(items)]});
    }
    const omitted = rows.filter(r => !r.included);
    add("关键约束未带入", "对照原话，手动补入必要限制，或调高预览预算后复查。", omitted.filter(restricted));

    // Match concrete imperatives separately from prohibitions. Questions,
    // examples and paused goals should not look like new execution requests.
    for (const [name, verb] of actions) {
      const blocked = [], requested = [];
      for (const row of rows) {
        if (row.paused_by || !verb.test(row.body)) continue;
        for (const clause of row.body.split(/[。！!；;，,\n]/)) {
          const pos = clause.search(verb);
          if (pos < 0 || /[?？]|^(?:例如|示例|如果|假设|是否|example|if\b)/i.test(clause.trim())) continue;
          const prefix = clause.slice(0,pos).trim();
          if (negative.test(prefix)) blocked.push(row);
          else if (demand.test(prefix) || /^(?:请)?[把将].+/.test(prefix)) requested.push(row);
        }
      }
      if (blocked.length && requested.length)
        add(name+"要求可能冲突", "先保留限制，核实操作对象、适用范围和最新授权。", [...blocked,...requested]);
    }

    const goals = [];
    for (const row of rows) {
      const match = replacement.exec(row.body.trim());
      if (match && !row.subject && !/[?？]/.test(row.body)) {
        const token = new RegExp("(?<![a-z0-9_-])"+match[1].replaceAll(".", "\\.")+"(?![a-z0-9_-])","i");
        const candidates = goals.filter(r => token.test(r.body));
        if (candidates.length > 1)
          add("变更指向不明确", "有多个目标匹配这次替换。请明确要修改哪一项，保留其他目标。", [row,...candidates]);
      }
      if (row.category === "goal") goals.push(row);
    }
    add("目标仍在暂缓", "保留暂停状态，等用户明确恢复后再继续。", rows.filter(r => r.paused_by));
    add("其他记忆未带入", "检查是否遗漏目标或变更，按需补入手动交接。", omitted.filter(r => !restricted(r) && !r.paused_by));
    return result;
  }

  const control = (action, text, style="border") =>
    `<button type="button" class="${style}" data-context="${action}">${text}</button>`;
  function status(r, preview = true) {
    return [categories.get(r.category) || "片段", r.paused_by && "第 "+Number(r.paused_by)+" 轮暂缓",
      r.turn_only && "仅限指定轮次", preview && (r.included ? "预览已选" : "预览未选")].filter(Boolean).join(" · ");
  }

  function page(snapshot) {
    const rows=sources(snapshot), risks=issues(snapshot).filter(item=>item.title!=="目标仍在暂缓");
    const count=rows.filter(r=>r.included).length;
    const guards=rows.filter(restricted);
    const covered=guards.filter(r=>r.included);
    const paused=rows.filter(r=>r.paused_by);
    const replaced=snapshot.rows.filter(r=>r.replaced_by&&!r.repeated);
    const byIndex=new Map(snapshot.rows.map((r,i)=>[r,i]));
    const evidence=items=>`<div class="ctx-evidence">${items.slice(0,60).map(r=>`<button type="button" data-do="row:${byIndex.get(r)}">
          <span><small>第 ${esc(r.seq)} 轮 · ${esc(r.state==="active"?status(r):label(r))}</small>${esc(r.body)}</span>${icon("ChevronRight",15)}
        </button>`).join("")}${items.length>60?button("page:list","在记忆清单中查看其余原话","ArrowUpRight","link"):""}</div>`;
    const details=(title,items,sub,open=false)=>`<details class="checkCategory" ${open&&items.length?"open":""}>
        <summary>${icon("ChevronRight",15)}<strong>${title}</strong><small>${sub}</small></summary>
        ${items.length?evidence(items):'<p>当前会话没有这类记录。</p>'}</details>`;
    const keys=[["goal","任务目标"],["rule","约束条件"],["change","要求变更"],["note","对话备注"]];
    const max=Math.max(1,...keys.map(([k])=>rows.filter(r=>r.category===k).length));
    const bands=keys.map(([type,title])=>{
      const items=rows.filter(r=>r.category===type);
      if(!items.length)return "";
      const n=items.filter(r=>r.included).length;
      return `<button class="ctxBand ${type}" data-do="seeType:${type}">${title}
        <i style="width:${100*items.length/max}%;--steps:${Math.min(24,items.length)}"><b style="width:${100*n/items.length}%"></b></i>
        <span>${n} / ${items.length}</span></button>`;
    }).join("");
    const title=risks.length?risks.length+" 组内容可核对":rows.length?"暂未发现明显风险":"暂无有效记忆";
    return `<div class="ctx-review">
      <section class="card ctx-summary"><div class="ctx-total">
        <h2>${title}</h2>
        <p>已带入 ${count} / ${rows.length} 条 · 预算省略 ${snapshot.coverage?.omitted??rows.length-count} 条</p>
        <div>${button("audit","核对一份摘要","ScanLine","border")}</div></div>
        <div class="ctxBands">${bands||'<p>新的用户要求将出现在这里。</p>'}</div>
      </section>
      <div class="columns checks"><div>
        ${risks.map(risk=>`<section class="card ctx-group"><div><h3>${esc(risk.title)}</h3><p>${esc(risk.hint)}</p></div>
          ${evidence(risk.rows)}</section>`).join("")}
        <section class="card checkList"><div class="cardhead"><h2>核对原话</h2></div>
          ${details("仍有效的限制",guards,covered.length+" / "+guards.length+" 条带入",!risks.length)}
          ${details("已替换或完成",replaced,replaced.length+" 条")}
          ${details("暂缓的目标",paused,paused.length+" 条")}
        </section></div>
        <aside class="card reviewTools"><div class="cardhead"><h2>交接范围</h2></div>
        ${snapshot.coverage.withheld?'<p><strong>已按轮次禁止引用。</strong> 请将钩子、插件和 MCP 一起更新到 0.8.0 或更高版本。旧程序仍可能带入这些原话。</p>':""}
        <p>对照本次预览与当前会话中的用户原话。这里能查到被替换、未带入的内容，以及部分互相矛盾的操作要求。</p>
        <p>插件无法判断助手是否执行。核对时不会改写记忆或授予操作权限。</p>
        ${snapshot.coverage.host_review_turns?.length?button("scope","查看待助手核对的改动","ArrowRightLeft","link"):""}
        ${button("openBudget","试算交接预算","SlidersHorizontal","link")}
        ${button("page:list","查看全部原话","Layers","link")}</aside>
      </div>
    </div>`;
  }

  // A dynamically sized fence keeps even Markdown/HTML in a quote literal.
  function literal(text) {
    const raw = String(text);
    let length = 3;
    for (const run of raw.matchAll(/`+/g)) length = Math.max(length, run[0].length+1);
    const fence = "`".repeat(length);
    return fence+"text\n"+raw+"\n"+fence;
  }

  function markdown(selected, risks, missing, next, metadata, withheld) {
    const lines = ["# 手动交接"];
    if (metadata) lines.push(literal(`项目　${metadata.project}\n助手　${metadata.agent}`));
    lines.push("## 交接边界", "以下为用户原话摘录和人工备注，仅供核对。未选内容不代表撤销，暂缓目标不得自行恢复。本文不授予新权限，也不证明任务已完成。");
    if (missing) lines.push("**注意**　有 "+missing+" 条约束未选，执行前请回查原会话。");
    if (withheld) lines.push("**注意**　用户已要求不引用部分原话。涉及这些内容时，请先确认限制和授权范围。");
    const imageTurns = new Set();
    for (const r of selected) if (r.image_omitted === true) imageTurns.add(Number(r.seq));
    if (imageTurns.size) lines.push(`第 ${[...imageTurns].join("、")} 轮仅带入文字，请回原会话核对图片。`);
    // Keep warnings from the full review. Only name an issue if every
    // supporting excerpt was selected, even when two share a turn number.
    const visible = risks.filter(risk => risk.rows.every(r => selected.has(r)));
    if (visible.length < risks.length)
      lines.push("**请先核对**　部分提示涉及未选原话。请回查原会话，保留限制，确认适用范围和授权前不要执行相关操作。");
    if (visible.length) lines.push("## 原预览待核对", visible.map(r =>
      "- "+r.title+"（第 "+[...new Set(r.rows.map(item => Number(item.seq)))].join("、")+" 轮）"+r.hint).join("\n"));
    lines.push("## 用户原话 · 已选 "+selected.size+" 条");
    for (const r of selected) {
      lines.push(`### 第 ${Number(r.seq)} 轮 · ${status(r, false)}`, literal(r.body));
      if (r.scope && r.scope !== "project") lines.push("适用范围", literal(r.scope));
      if (r.subject) lines.push("原目标见第 "+Number(r.subject.turn)+" 轮，请回查原文确认范围。");
    }
    if (next.trim()) lines.push("## 下一步建议（人工补充，待确认）", literal(next.trim()));
    return lines.join("\n\n")+"\n";
  }

  function open(snapshot) {
    const rows = sources(snapshot), risks = issues(snapshot);
    modal("手动交接 · Markdown", `<div class="ctx-compose">
      <p>默认按预览勾选。取消不改写原文，关闭即丢弃编辑。分享前请核对敏感信息。</p>
      <div class="ctx-layout"><div>
        <div class="ctx-bar"><strong>选择来源</strong>${control("preview","按预览","link")}${control("all","全部有效","link")}${control("none","清空","link")}</div>
        <div class="ctx-list">${rows.map((r,i) => `<label>
          <input type="checkbox" data-context="source" value="${i}" ${r.included?"checked":""}>
          <span><small>第 ${esc(r.seq)} 轮 · ${esc(status(r))}</small>${esc(r.body)}
          ${r.subject?`<small>原目标线索 · ${esc(r.subject.quote)}（仅导出轮次）</small>`:""}</span></label>`).join("") || "暂无有效原话"}</div>
        <label class="ctx-next">下一步建议 <small>可选 · 人工补充</small>
          <textarea data-context="next" autocomplete="off" placeholder="例如，先确认需要替换的导出格式。"></textarea></label>
        <label class="ctx-meta"><input type="checkbox" data-context="metadata" autocomplete="off">附上项目名和助手</label>
      </div><div class="ctx-output">
        <div class="ctx-bar"><strong>交接预览</strong><small data-context="count"></small></div>
        <textarea readonly aria-label="Markdown 交接预览" data-context="output" spellcheck="false"></textarea>
      </div></div>
      <details><summary>查看默认交接原文（不随勾选变化）</summary><pre>${esc(snapshot.brief)}</pre></details>
      <div class="ctx-bar"><span role="status" data-context="notice"></span>${control("download","下载 .md")}${control("copy","复制 Markdown","primary")}</div>
    </div>`);
    const root = document.querySelector(".ctx-compose");
    const field = key => root.querySelector('[data-context="'+key+'"]');
    const checks = [...root.querySelectorAll('[data-context="source"]')];
    const output = field("output"), notice = field("notice");
    function update() {
      const selected = new Set(rows.filter((r,i) => checks[i].checked));
      const missing = rows.filter(r => restricted(r) && !selected.has(r)).length;
      field("count").textContent = `已选 ${selected.size} / ${rows.length} 条`;
      notice.textContent = [missing && missing+" 条约束未选", risks.length && risks.length+" 组提示待核对"].filter(Boolean).join(" · ") || "请核对原话和授权范围";
      const metadata = field("metadata").checked ? {project:snapshot.project, agent:snapshot.agent} : null;
      output.value = markdown(selected, risks, missing, field("next").value, metadata, snapshot.coverage?.withheld);
    }
    update();
    root.addEventListener("input", update);
    root.addEventListener("click", async event => {
      const action = event.target.closest("button[data-context]")?.dataset.context;
      if (action === "copy" || action === "download") {
        if (root.getAttribute("aria-busy") === "true") return;
        const value = output.value;
        root.setAttribute("aria-busy", "true");
        const valid = await currentForExport(snapshot);
        root.removeAttribute("aria-busy");
        if (!root.isConnected || !root.closest("dialog[open]")) return;
        if (!valid) {
          field("copy").disabled = field("download").disabled = true;
          notice.textContent = exportStale;
          return;
        }
        if (output.value !== value) {
          notice.textContent = "内容已修改，请重新确认。";
          return;
        }
      }
      if (["all","none","preview"].includes(action)) {
        checks.forEach((box,i) => box.checked = action === "all" || (action === "preview" && rows[i].included));
        update();
      } else if (action === "copy") {
        try {
          await navigator.clipboard.writeText(output.value);
          notice.textContent = "已复制 Markdown";
        } catch {
          output.select();
          notice.textContent = "已选中预览，请手动复制";
        }
      } else if (action === "download") {
        const link = document.createElement("a");
        link.download = "handoff.md";
        link.href = URL.createObjectURL(new Blob([output.value], {type:"text/markdown;charset=utf-8"}));
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      }
    });
  }

  document.addEventListener("close", event => {
    if (event.target.id === "dialog" && !event.target.open && event.target.querySelector(".ctx-compose")) event.target.replaceChildren();
  }, true);
  return {issues, page, open};
})();
