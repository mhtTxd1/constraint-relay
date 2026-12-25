"use strict";
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[ch]);
const icon = (name, size=17) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]}</svg>`;
const brand = `<svg viewBox="0 0 32 32" width="30" height="30" aria-hidden="true"><g fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 8h6c7 0 7 16 14 16h6M3 24h6c3 0 4-2 5.2-4.2M17.8 12.2C19 10 20 8 23 8h6"/><path d="M3 16h6m14 0h6"/></g></svg>`;
const hostName=()=>({codex:"Codex",claude:"Claude Code",gemini:"Gemini CLI"})[data.agent];
const types = {goal:["任务目标","Target"], rule:["约束条件","ShieldCheck"], change:["要求变更","ArrowRightLeft"],note:["对话备注","TextQuote"]};
const pages = {overview:["会话总览","LayoutDashboard"], list:["记忆清单","Layers"], review:["上下文体检","ScanLine"], history:["交接记录","History"]};
const kinds = /* event names */ {compact:"压缩交接", resume:"恢复会话", SessionStart:"历史交接"};
let data, page="overview", filter="all", query="", raw=false, busy=false, toastId, shown=80;
const key = location.hash.slice(1) || sessionStorage.getItem("relayKey") || "";
if (location.hash) {
  sessionStorage.setItem("relayKey",key);
  history.replaceState(null,"","/");
}
document.documentElement.dataset.theme=localStorage.getItem("relayTheme") || "light";
const button = (action, name, symbol, css="", attrs="") => `<button type="button" class="${css}" data-do="${action}" ${attrs}>${symbol?icon(symbol):""}${esc(name)}</button>`;
const tool = (action, name, symbol, extra="") => button(action,"",symbol,"tool "+extra,`title="${name}" aria-label="${name}" ${extra==="off"?"disabled":""}`);
const current = () => data.sessions.find(s=>s.id===data.current);
const active = () => data.rows.filter(r=>r.state==="active");
const formatTime = t => new Date(t*1000).toLocaleString("zh-CN",{hour12:false,month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit"});
const label = r => r.closed_by_user ? `第 ${r.closed_by_user} 轮用户确认完成` : r.reported_done ? `用户确认第 ${r.reported_done} 轮任务已完成` : r.repeated ? `第 ${r.replaced_by} 轮重申` : r.replaced_by ? `已被第 ${r.replaced_by} 轮替代` : r.state==="expired" ? "临时要求已过期" : r.paused_by ? "暂缓" : r.included ? "预览已包含" : "超出预算";
function toast(text) {
  $("toast").textContent=text;
  $("toast").classList.add("on");
  clearTimeout(toastId);
  toastId=setTimeout(()=>$("toast").classList.remove("on"),2800);
}
async function load(action="view", session="", prompt="", budget=null, silent=false) {
  if(busy) return;
  busy=true;
  try {
    const same=action==="view" && session && session===data?.current;
    const revision=same && (budget===null||budget===data.budget) ? data.revision : null;
    if(same && budget===null) budget=data.budget;
    const response = await fetch("/api",{method:"POST",headers:{"Content-Type":"application/json","X-Relay":key},body:JSON.stringify({action,session,prompt,revision,budget})});
    if(response.status===400 && session && action==="view"){
      busy=false;return load();
    }
    if(!response.ok) throw Error(response.status===403 ? "请从终端重新打开带有访问密钥的本地链接。" : "无法读取会话，请刷新后重试。");
    const result=await response.json();
    const switching=result.current!==data?.current;
    if(result.unchanged){if(!silent)toast("已是最新记录");return;}
    if(result.stopped){
      $("dialog").close();
      document.body.innerHTML='<div class="empty big"><h1>演示服务已关闭</h1><p>重新运行 Launch-Demo.cmd 或 dashboard --demo 即可再次体验。</p></div>';
      return;
    }
    if(silent && ($("dialog").open||document.activeElement=== $("query")))return;
    data=result;
    data.rows?.forEach((r,index)=>r.index=index);
    render();
    if(switching&&!silent)animatePage();
    if(action!=="view") toast(action==="compact" ? (data.pending?"已标记，模拟下一条输入后交接":"已模拟压缩，交接记录已更新") : action==="input" ? "已加入一轮用户输入" : "已恢复初始示例");
  } catch(error) {
    if(!data) $("main").innerHTML=`<h1>无法连接到本地面板</h1><p>${esc(error.message)}</p>`;
    else if(!silent) toast(error.message);
  } finally { busy=false; }
}

function frame(){
  $("rail").innerHTML=`
    <div class="brand">${brand}<b>Constraint Relay</b></div>
    <button class="project" data-do="sessionMenu">
      <span class="projectLogo">${icon("Folder",18)}</span>
      <span class="truncate"><strong>${esc(data.project)}</strong><small>${hostName()} · ${data.demo?"示例项目":"本地项目"}</small></span>${icon("ChevronsUpDown",15)}
    </button>
    <button class="projectSearch" data-do="findAll">${icon("Search",16)}搜索项目原话 <kbd>${/Mac/.test(navigator.platform)?"⌘ K":"Ctrl K"}</kbd></button>
    <nav>${Object.entries(pages).map(([id,[name,s]])=>button("page:"+id,name,s,id===page?"selected":"")).join("")}${button("audit","核对摘要","TextQuote")}</nav>
    <section class="recent"><div class="caps">最近会话${tool("sessionMenu","搜索会话","Search")}</div>
      <div class="sessions">${data.sessions.map((s,i)=>`<button data-do="session:${i}" class="${s===current()?"chosen":""}"><span class="truncate">${esc(s.name)}</span></button>`).join("") || '<span class="muted">暂时没有会话</span>'}</div>
    </section>
    <footer>${data.demo?button("setup","接入我的项目","PlugZap","connect"):""}
      ${button("help","使用指南","BookOpen")}${button("settings","面板设置","Settings")}
      <div class="local">${icon("HardDrive",14)} 本地存储<span>v0.5.1</span></div>
    </footer>`;
  $("bar").innerHTML=`${tool("menu","切换侧栏","PanelLeft")}<i></i>${icon("Folder",16)}<span class="truncate">${esc(data.project)}</span>${icon("ChevronRight",14)}<b>${pages[page][0]}</b><div class="spacer"></div>
    <span class="status"><em></em>${data.demo?"演示模式":"本地只读"}</span><i></i>
    ${tool("refresh","刷新会话","RefreshCw")}${tool("theme","切换主题",document.documentElement.dataset.theme==="dark"?"Sun":"Moon")}`;
}
function render() {
  frame();
  document.title=pages[page][0]+" · Constraint Relay";
  if(!current()){
    $("main").innerHTML=`<div class="empty big">${brand}<h1>还没有会话记录</h1>
    <p>在这个项目启用钩子后，新提交的用户消息会出现在这里。</p>
    ${button("setup","查看接入步骤","PlugZap","primary")}</div>`;
    return;
  }
  const overview=page==="overview";
  const title=overview?current().name:pages[page][0];
  $("main").innerHTML=`<div class="heading"><div class="headingText">
    <h1${overview?' class="sessionLabel"':""}>${esc(title)}</h1>
    <div class="meta">${overview?"":`<span class="sessionLabel">${esc(current().name)}</span><s></s>`}${hostName()}<s></s>${data.turns} 轮对话<s></s>${data.history.filter(e=>e.event==="compact").length} 次压缩<s></s>${data.coverage.selected} 条将带入</div></div>
    <div class="actions">${data.demo?button("input","模拟输入","Plus","border")+button("compact","模拟压缩","ChevronsDownUp","border"):""}${button("compose","导出交接","ArrowUpRight","primary")}</div></div>`+
    (data.pending?'<p class="pending">Gemini CLI 已请求压缩。下一次用户输入时将尝试交接。</p>':"")+
    (page==="review"?reviewPage():page==="overview"?chart()+`<div class="columns">${memory()}${preview()}</div>`:page==="list"?memory():historyPage());
}

// Each line is a specific source span. Historical membership comes from receipts.
function chart(){
  const frames=data.history.slice(-3).map((h,i)=>({...h,i:i+Math.max(0,data.history.length-3)}));
  frames.push({turn:data.turns, selected:data.coverage.selected,indexes:nowSet(), live:true});
  const keys=[...new Set(frames.flatMap(p=>p.indexes||[]))];
  const top=keys.slice(0,14);
  if(frames.length===1||!top.length)return "";
  const x=i=>frames.length===1?50:9+82*i/(frames.length-1);
  const coords=frames.map(p=>{
    const members=new Set(p.indexes||[]);
    const ids=top.filter(id=>members.has(id));
    const step=Math.min(10,90/Math.max(1,ids.length-1));
    return new Map(ids.map((v,i)=>[v,50+(i-(ids.length-1)/2)*step]));
  });
  const paths=[],pins=[];
  coords.forEach((members,i)=>{
    const a=x(i)*10,b=x(i+1)*10;
    for(const [id,y] of members){
      const row=data.rows[id],next=coords[i+1]?.get(id),prev=coords[i-1]?.has(id);
      const color=row.category;
      if(!prev){
        const start=i===0?0:a-(b-a)*.48;
        paths.push(`<path data-source="${id}" d="M${start} ${y} H${a}" class="${color} inlet"/>`);
      }
      if(next!==undefined){
        const m=(a+b)/2;
        paths.push(`<path data-source="${id}" class="${color}" d="M${a} ${y} C${m} ${y} ${m} ${next} ${b} ${next}"/>`);
      }else if(i===frames.length-1){
        paths.push(`<path data-source="${id}" class="${color}" d="M${a} ${y} H1000"/>`);
      }else{
        paths.push(`<path data-source="${id}" class="${color} outlet" d="M${a} ${y} h${(b-a)*.43}"/>`);
      }
      pins.push(`<i data-source="${id}" class="pin ${color}" style="left:${x(i)}%;top:${y}%"></i>`);
    }
  });
  const seen=Object.keys(types).filter(k=>top.some(i=>data.rows[i].category===k));
  return `<section class="card chart">
    <div class="cardhead"><h2>交接轨迹</h2>${tool("chartHelp","轨迹图说明","CircleHelp","tiny")}
    <div class="spacer"></div><div class="legend">${seen.map(k=>`<button data-do="type:${k}" class="${k}"><i></i>${types[k][0]}</button>`).join("")}</div></div>
    <div class="plot">
      <div class="wires"><svg aria-hidden="true" viewBox="0 0 1000 100" preserveAspectRatio="none" fill="none">${paths.join("")}</svg>${pins.join("")}</div>
      ${frames.map((p,i)=>`<button class="checkpoint ${p.live?"now":""}" style="left:${x(i)}%" data-do="${p.live?(frames.length>1?"compare:"+data.history.length:"page:list"):"record:"+p.i}" title="${p.selected} 个片段">
      <span>${p.live?"当前预览":kinds[p.event].replace("交接","") + " · #" + p.turn}</span>
      <small>${p.selected} 条${!p.indexes?" · 仅统计":""}</small></button>`).join("")}
    </div>
        ${keys.length>top.length?`<small class="plotLimit">仅显示前 ${top.length} 段原话</small>`:""}
  </section>`;
}
function changeButton(){
  const previous=data.history.at(-1);
  if(!previous)return button("page:list","查看记忆清单","ArrowRight","link");
  const delta=compare(previous.indexes,nowSet());
  return `<button class="compare" data-do="compare:${data.history.length}">与上次交接相比 ${deltaLabels(delta)}${icon("ChevronRight",14)}</button>`;
}
const nowSet=()=>data.rows.flatMap((r,i)=>r.included?[i]:[]);
function compare(a,b){
  if(!Array.isArray(a)||!Array.isArray(b))return null;
  const prev=new Set(a),next=new Set(b);
  return {added:b.filter(i=>!prev.has(i)),removed:a.filter(i=>!next.has(i)),same:b.filter(i=>prev.has(i))};
}
function deltaLabels(delta){
  if(!delta)return "仅有统计";
  return `<b class="plus">+${delta.added.length}</b><b class="minus">−${delta.removed.length}</b>`;
}
function diffList(title,ids,kind=""){
  if(!ids.length)return "";
  return `<div class="diffGroup ${kind}"><h3>${title}<span>${ids.length}</span></h3>${ids.map(i=>{
    const r=data.rows[i];
    return `<button class="diffRow" data-do="row:${i}">${icon(kind==="plus"?"Plus":kind==="minus"?"Minus":"Check",15)}<span>${esc(r.body)}</span><small>#${r.seq}</small></button>`;
  }).join("")}</div>`;
}
function compareRecord(n){
  const h=data.history, live=n===h.length;
  const before=h[n-1], after=live?{turn:data.turns, size:data.size, selected:nowSet().length, omitted:data.coverage.omitted,indexes:nowSet()}:h[n];
  const delta=compare(before?.indexes,after.indexes);
  const pieces=delta?diffList("新带入",delta.added,"plus")+diffList("本次未带入",delta.removed,"minus")+diffList("两次均带入",delta.same):
    diffList("本次带入",after.indexes||[]);
  const missing=!after.indexes||(!delta&&before);
  modal(live?"当前预览与上次交接":`第 ${after.turn} 轮 · ${kinds[after.event]}`,`
    <div class="diffNav">${tool("compare:"+Math.max(0,n-1),"上一次","ChevronLeft",n===0?"off":"")}
    <strong>${before?`第 ${before.turn} 轮`:"首次交接"} ${icon("ArrowRight",15)} ${live?"当前预览":"第 "+after.turn+" 轮"}</strong>
    ${tool("compare:"+Math.min(n+1,h.length),"下一次","ChevronRight",live?"off":"")}</div>
    <p>${after.selected} 个片段 · ${after.size} 字节 · 预算省略 ${after.omitted} 个</p>
    ${missing?'<p class="warning">此记录仅有统计或原片段已不可查，无法还原完整变化。</p>':""}
    ${pieces||(!missing?"<p>这一轮未带入可见片段。</p>":"")}
    <p>按来源轮次和片段比较。未带入可能源于更正、到期或预算限制，不表示任务已完成。${live?"预览不改变历史。":"这是插件生成的内容，无法判断模型是否采纳。"}</p>`);
}
function openBudget(){
  const full=data.coverage.full_bytes, target=Math.max(900,full);
  const maximum=Math.min(32768,Math.max(7200,data.defaultBudget,data.budget,target));
  modal("试算交接预算",`<form id="budgetForm">
  <p>只改变面板预览。实际钩子仍按安装时的预算工作。</p>
  <div class="budgetline"><b id="val">${data.budget}</b> UTF-8 字节</div>
  <input type="range" id="range" min="900" max="${maximum}" step="1" value="${data.budget}" aria-label="预览预算">
  <div class="preset">${[...new Set([900,1600,data.defaultBudget,maximum])].map(v=>button("budget:"+v,v===data.defaultBudget?"面板默认":v+" B",null,"border")).join("")}</div>
  <p>容纳当前所有有效原话需要 ${full} B。${full>32768?"超出安装上限，可手动导出交接。":button("budget:"+target,"试算全部带入","ArrowUpRight","link")}</p>
  <div class="actions">${button("close","取消",null,"border")}<button type="submit" class="primary">应用预览</button></div></form>`);
}
function memory(){
  const list=page==="list";
  const filters={all:"全部",goal:"目标",rule:"约束",change:"变更"};
  if(data.rows.some(r=>r.category==="note"))filters.note="备注";
  if(list)filters.retired="已失效";
  if(filter==="source")filters.source="来源轮次";
  if(list && data.coverage.omitted)filters.missing="未带入";
  return `<section class="card memories">
    <div class="cardhead"><h2>${list?"全部原话":"当前要求"}</h2><div class="spacer"></div>${list?"":button("page:list","查看全部", "ArrowUpRight","link")}</div>
    <div class="filters">${Object.entries(filters).map(([k,v])=>button("filter:"+k,v,null,k===filter?"picked":"")).join("")}
    <div class="spacer"></div>${list?"":tool("search","搜索记忆","Search")}</div>
    ${list?`<label class="search">${icon("Search")}<input id="query" type="search" placeholder="搜索内容或来源轮次" value="${esc(query)}"></label>`:""}
    <div id="results">${results()}</div>
  </section>`;
}
function results(){
  let rows=data.rows.filter(r=>filter==="source"?String(r.seq)===query:(filter==="retired"?r.state!=="active":filter==="missing"?r.state==="active"&&!r.included:r.state==="active"&&(filter==="all"||r.category===filter))
    &&(!query||r.body.toLowerCase().includes(query.toLowerCase())||String(r.seq)===query));
  if(!rows.length)return `<div class="empty">${icon("Inbox",26)}没有匹配的记忆</div>`;
  const all=page==="list";
  const origins=new Map();
  for(const r of data.rows){
    if(r.replaced_by&&!r.repeated&&!r.closed_by_user&&!origins.has(r.replaced_by))origins.set(r.replaced_by,r.seq);
  }
  const cap=all?shown:9;
  return rows.slice(0,cap).map(r=>{
    const annotation=r.paused_by||r.reported_done||!r.included?label(r):
      origins.has(r.seq)?"更新了第 "+origins.get(r.seq)+" 轮":"";
    return `<button class="row excerpt" data-do="row:${r.index}" title="查看第 ${r.seq} 轮原话">
      <small class="turnNo" aria-label="第 ${r.seq} 轮">${String(r.seq).padStart(2,"0")}</small>
      <span class="bodyText"><span class="${all?"":"shortQuote"}">${esc(r.body)}</span>
      ${annotation?`<small class="annotation">${annotation}</small>`:""}</span>${icon("ArrowUpRight",15)}</button>`;
  }).join("")
    +(all&&rows.length>shown?button("more","再显示 80 条","ChevronDown","link more"):"")
    +(rows.length>cap&&!all?button("page:list",`另有 ${rows.length-cap} 段原话`,"ArrowRight","link more"):"");
}
function changes(){
  const before=data.history.at(-1);
  const delta=compare(before?.indexes,nowSet());
  const checks=data.coverage.host_review_turns||[];
  const review=checks.length?`<button class="scopeLink" data-do="scope">${icon("ArrowRightLeft",15)}助手核对范围 · 第 ${checks.join("、")} 轮${icon("ChevronRight",13)}</button>`:"";
  if(!delta)return review+`<p class="subtle">${before?"上次交接没有保留来源位置。":"首次压缩后，这里会列出与上次交接的差异。"}</p>`;
  const oldByTurn=new Map(),linked=new Set();
  for(const i of delta.removed){
    const row=data.rows[i];
    if(!row.replaced_by)continue;
    if(!oldByTurn.has(row.replaced_by))oldByTurn.set(row.replaced_by,[]);
    oldByTurn.get(row.replaced_by).push(i);
  }
  const line=(id,kind)=>{
    const r=data.rows[id];
    const text=kind==="old"?"已替换":kind==="new"?"新带入":"未带入";
    return `<button data-do="row:${id}" class="revisionLine ${kind}" aria-label="${text}，第 ${r.seq} 轮，${esc(r.body)}"><span>${kind==="new"?"+":"−"}</span><span>${esc(r.body)}</span><small>#${r.seq}</small></button>`;
  };
  let lines="";
  for(const i of delta.added){
    const seq=data.rows[i].seq;
    if(oldByTurn.has(seq)){
      for(const j of oldByTurn.get(seq)){
        linked.add(j);lines+=line(j,"old");
      }
      oldByTurn.delete(seq);
    }
    lines+=line(i,"new");
  }
  for(const i of delta.removed)if(!linked.has(i))lines+=line(i,"missing");
  return review+`<div class="diffTitle">自第 ${before.turn} 轮交接以来</div>`+(lines||'<p class="subtle">这次带入的原话没有变化。</p>');
}
function preview(){
  return `<section class="card preview">
    <div class="cardhead"><h2>${raw?"交接原文":"交接变化"}</h2>${tool("previewHelp","预览说明","CircleHelp","tiny")}
      <div class="spacer"></div>${tool("raw",raw?"查看变化":"查看交接原文",raw?"AlignLeft":"Code2",raw?"pressed":"")}${tool("copy","复制交接原文","Copy")}</div>
    <div class="readout">${raw?`<pre>${esc(data.brief)}</pre>`:changes()}</div>
    ${!raw&&data.history.length?`<div class="detailLink">${changeButton()}</div>`:""}
    <div class="capacity"><button data-do="openBudget" title="试算交接预算">${icon("SlidersHorizontal",14)} ${data.budget===data.defaultBudget?"交接预算":"试算预算"}</button><b>${data.size.toLocaleString("en-US")} <small>/ ${data.budget.toLocaleString("en-US")} B</small></b>
      <div><span style="width:${100*data.size/data.budget}%"></span></div></div>
    ${data.coverage.omitted?`<button class="warning" data-do="type:missing">${icon("ListFilter",14)}${data.coverage.omitted} 条未带入，查看原话 ${icon("ChevronRight",13)}</button>`:""}
    <div class="trail">${quietReview()}</div>
  </section>`;
}
function showScope(){
  const turns=data.coverage.host_review_turns||[];
  const sections=turns.map(seq=>{
    const msg=data.rows.find(r=>r.seq===seq&&r.included&&r.review_turns);
    if(!msg)return "";
    const older=data.rows.filter(r=>r.included&&msg.review_turns.includes(r.seq));
    return `<h3>第 ${seq} 轮的改动</h3><blockquote>${esc(msg.body)}</blockquote>
      <p>相关原话</p>${older.map(r=>`<button class="hit" data-do="row:${r.index}"><small>第 ${r.seq} 轮</small>${esc(r.body)}</button>`).join("")}`;
  });
  modal("交给当前助手核对",`<p>交接时会请助手判断改动适用于哪一项。无法确认时先保留原要求，并继续其他工作。插件不会另起模型，也不记录助手的判断。</p>${sections.join("")}`);
}
function historyPage(){
  return `<section class="card"><div class="cardhead"><h2>${icon("History",18)}已生成的交接</h2><span class="counter">${data.history.length}</span></div>
  <p class="caption">点击记录对比原话。记录仅表示插件已生成内容，无法确认模型是否采纳。</p>${data.history.map((r,i)=>`<button class="row historyRow" data-do="record:${i}">
    ${icon("FileText")}<strong>${kinds[r.event]}</strong><span>第 ${r.turn} 轮</span><span>${r.selected} 个片段</span><div class="spacer"></div><small>${formatTime(r.time)}</small><b>${r.size} B</b>${icon("ChevronRight")}</button>`).reverse().join("")||'<div class="empty">暂时没有交接记录</div>'}</section>`;
}

function modal(title,body){
  $("dialog").innerHTML=`<div class="cardhead"><h2 id="dialogTitle">${esc(title)}</h2><div class="spacer"></div>${tool("close","关闭","X")}</div><div class="dialogBody">${body}</div>`;
  $("dialog").setAttribute("aria-labelledby","dialogTitle");
  if(!$("dialog").open)$("dialog").showModal();
  $("dialog").scrollTop=0;
  $("dialog").querySelector("input,textarea")?.focus();
}
function navigate(target){
  page=target;shown=80; filter="all";query="";
  $("dialog").close(); document.body.classList.remove("opened");
  render(); window.scrollTo(0,0);
}
function menuList(term=""){
  $("sessionOptions").innerHTML=data.sessions.map((s,i)=>s.name.toLowerCase().includes(term.toLowerCase())?`<button class="row" data-do="session:${i}">${icon("MessageSquare")}<span class="truncate">${esc(s.name)}</span><div class="spacer"></div>${icon(s===current()?"Check":"ChevronRight")}</button>`:"").join("")||'<div class="empty">没有匹配的会话</div>';
}
async function copy(text) {
  if(!text)return toast("没有可复制的内容");
  try {await navigator.clipboard.writeText(text);toast("已复制到剪贴板");}
  catch{modal("手动复制",`<textarea readonly>${esc(text)}</textarea>`);$("dialog").querySelector("textarea").select();}
}
function describe(item) {
  modal("记忆详情",`<div class="detail ${item.category}"><span class="badge">${icon(types[item.category][1],16)}${types[item.category][0]}</span>
    <span>第 ${item.seq} 轮 · ${label(item)}</span></div><blockquote>${esc(item.body)}</blockquote>
    <p>摘自脱敏后的用户输入。${item.scope&&item.scope!=="project"?"范围为 "+esc(item.scope):""}${item.turn_only?"只在指定轮次有效。":""}</p>
    ${item.subject?`<p>原目标摘自第 ${item.subject.turn} 轮 · ${esc(item.subject.quote)}</p>`:""}
    ${data.rows.filter(r=>r.replaced_by===item.seq&&!r.repeated).map(r=>`<h3>${item.reported_done?"原任务":"更新前"} · 第 ${r.seq} 轮</h3><button class="hit predecessor" data-do="row:${r.index}">${esc(r.body)} ${icon("ArrowUpRight",14)}</button>`).join("")}
    ${item.replaced_by?`<h3>第 ${item.replaced_by} 轮的更新</h3>${data.rows.filter(r=>r.seq===item.replaced_by).map(r=>`<blockquote>${esc(r.body)}</blockquote>`).join("")}`:""}
    ${button("copyRow:"+data.rows.indexOf(item),"复制原句","Copy","border")}`);
}
let findTimer, findSeq=0, hits=[];
function projectSearch(){
  modal("搜索项目原话",`<label class="search">${icon("Search")}<input id="findAll" type="search" placeholder="搜索当前助手的全部会话" maxlength="128" autocomplete="off"></label>
    <div id="matches"><p>只查找当前项目的用户原话。历史要求可能已经失效。</p></div>`);
}
async function findAll(term){
  const ticket=++findSeq;
  const box=$("matches");
  if(!box)return;
  if(!term){box.innerHTML="<p>请输入关键词。</p>";return;}
  try{
    const resp=await fetch("/api",{method:"POST",headers:{"Content-Type":"application/json","X-Relay":key},body:JSON.stringify({action:"find",query:term})});
    if(!resp.ok)throw Error();
    const json=await resp.json();
    if(ticket!==findSeq||$("findAll")?.value.trim()!==term)return;
    hits=json.matches;
    box.innerHTML=hits.length?`<p>最近 ${hits.length} 条，包含已失效的原话</p>`+hits.map((h,i)=>{
      const s=data.sessions.find(s=>s.id===h.session);
      return `<button class="hit" data-do="hit:${i}"><small>${esc(s?.name||h.session.slice(0,12))} · #${h.seq}</small><span>${esc(h.body)}</span></button>`;
    }).join(""):"<p>没找到匹配的原话。</p>";
  }catch{box.textContent="搜索失败，请稍后再试。";}
}
async function visitHit(i){
  const h=hits[i];
  $("dialog").close();
  if(h.session!==data.current)await load("view",h.session);
  if(h.session!==data.current)return toast("会话已变化，请重新搜索");
  navigate("list");filter="source";query=String(h.seq);render();
}
function guides(action){
  const setup=`python -m pip install .\nconstraint-relay install --agent ${data.agent} --project .`;
  if(action==="setup") modal("接入我的项目",`
    <h3>打开配置助手</h3><p>Windows 解压后打开 ConstraintRelay.exe，源码版可运行 Launch.cmd。macOS 或 Linux 在项目包中运行 bash Launch.command。</p>
    <p>选择项目文件夹和使用的助手，核对配置文件路径，再启用项目钩子。已启用 Codex 原生插件时请勿重复接入。</p>
    <h3>喜欢命令行？</h3><p>在插件源码目录安装后，切换到目标项目执行第二行。</p><pre>${setup}</pre>
    <p>在宿主中审阅钩子。启用后会在本机保存新输入，脱敏可能不完整。交接片段将发给宿主所用的模型。</p>`);
  if(action==="settings") modal("面板设置",`
    <h3>外观</h3>${button("theme","切换浅色 / 深色","Sun","border")}
    <h3>工作区</h3><p>${esc(data.project)} · ${data.demo?"隔离演示，关闭服务后清除":"真实项目，仅查看"} · 面板默认预算 ${data.defaultBudget} B</p>
    ${current()?`<h3>会话 ID</h3><pre>${esc(data.current)}</pre>${button("copyId","复制会话 ID","Copy","border")}`:""}<p>面板仅读取本机数据，不向外部请求资源。${data.demo?"重置只会清除当前示例会话里新加入的消息。":"可通过命令行的 forget 操作移除指定会话。"}</p>
    ${data.demo?button("confirmReset","重置当前示例","RotateCcw","border")+" "+button("confirmStop","关闭演示服务","X","border"):""}`);
  if(action==="help") modal("使用指南",`<h3>压缩后仍能接着做</h3>
    <p>插件在本地记录用户提出的目标、限制与修订。当宿主压缩或恢复会话时，它会自动交回经过筛选的原话。普通对话无需额外操作。</p>
    <h3>哪些内容会被带回？</h3><p>点击记忆查看来源，在记忆清单中查看失效项。按 / 搜索当前会话，按 Ctrl K 或 ⌘ K 搜索同一项目与助手的其他会话。交接预览使用当前会话重建，不包含未知轮次的临时指令。插件无法确认代码是否完成或测试是否通过。</p>
    ${data.agent==="gemini"?"<p>Gemini CLI 压缩后会在下一次用户输入时尝试交接。</p>":""}
    ${data.demo?`<h3>试一试</h3><p>点击「模拟输入」，添加一条新约束，再点击「模拟压缩」。此处只模拟钩子，不会调用模型或改动你的项目。</p>`:""}
    ${button("setup","查看接入步骤","PlugZap","primary")}`);
  if(action==="previewHelp") modal("交接预览",`<p>将下一次交接预览与上次记录对比。减号表示没有带入，点击原话查看原因。点击代码图标可查看实际生成的文本。复制按钮始终复制原文。</p>
    <p>用量按 UTF-8 字节计算。预览没有活动轮次信息，会排除仅限单轮的规则。打开面板不会触发交接。</p>`);
  if(action==="chartHelp") modal("如何读这张图",`<p>每一列是一份交接，最右侧是预览。一个点对应一段用户原话，实线连接两次均带入的片段。将指针悬停在下方原话或交接变化上，即可查看它经过了哪几次压缩。虚线表示带入或撤下，颜色按现在的类别区分。</p>
    <p>最多展示最近三次交接和前 14 段来源。仅有统计的旧记录没有连线。图中间距不代表时间，用量和历史请点开各列核对。</p>`);
}
document.addEventListener("click", async e=>{
  if(e.target===$("dialog")){
    const b=e.target.getBoundingClientRect();
    if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)$("dialog").close();
  }
  const node=e.target.closest("[data-do]");
  if(!node||node.classList.contains("off")||busy||!data)return;
  const [a,v]=node.dataset.do.split(":");
  switch(a){
    case "page":navigate(v);animatePage();break;
    case "audit":openAudit();break;
    case "sampleAudit":
      $("summary").value="帮我把这个项目的 README 写一下。中文英文各一版吧。交付格式使用 PDF。所有示例必须可以离线运行。不要在示例中暴露真实密钥。";
      auditNow();break;
    case "auditNow":auditNow();break;
    case "copyRepair":
      try{await navigator.clipboard.writeText($("repair").value);node.textContent="已复制";}
      catch{$("repair").select();node.textContent="请手动复制";}break;
    case "compose":openComposer();break;
    case "findAll":projectSearch();break;
    case "hit":await visitHit(Number(v));break;
    case "session":
      $("dialog").close();document.body.classList.remove("opened");
      if(data.sessions[v].id===data.current){navigate("overview");break;}
      filter="all";query="";page="overview";raw=false;
      await load("view",data.sessions[v].id); window.scrollTo(0,0); break;
    case "sessionMenu":
      modal("切换会话",`<label class="search">${icon("Search")}<input id="sessionSearch" placeholder="搜索会话" type="search"></label><div id="sessionOptions"></div>`);
      menuList();break;
    case "menu": document.body.classList.toggle(matchMedia("(max-width: 900px)").matches?"opened":"collapsed"); break;
    case "refresh": await load("view",data.current);break;
    case "filter":if(filter==="source"&&v!=="source"){query="";filter=v;render();break;}filter=v;node.parentElement.querySelectorAll("button").forEach(b=>b.classList.toggle("picked",b===node));$("results").innerHTML=results();break;
    case "search":navigate("list"); $("query").focus();break;
    case "row":describe(data.rows[v]);break;
    case "record":case "compare":compareRecord(Number(v));break;
    case "type":navigate("list");filter=v;render();break;
    case "scope":showScope();break;
    case "openBudget":openBudget();break;
    case "budget":$("range").value=v;$("val").textContent=v;break;
    case "more":shown+=80;$("results").innerHTML=results();break;
    case "raw":raw=!raw;document.querySelector(".preview").outerHTML=preview();break;
    case "copyId":await copy(data.current);break;
    case "copy":await copy(data.brief);break;
    case "copyRow":await copy(data.rows[v].body);break;
    case "theme":
      document.documentElement.dataset.theme=document.documentElement.dataset.theme==="dark"?"light":"dark";
      localStorage.setItem("relayTheme",document.documentElement.dataset.theme);frame();break;
    case "close":$("dialog").close();break;
    case "suggest":$("dialog").querySelector("textarea").value=node.textContent;$("dialog").querySelector("textarea").focus();break;
    case "input":
      modal("模拟用户输入",`<form id="write"><textarea name="prompt" maxlength="4096" required aria-label="新的用户消息" placeholder="例如：全程不要修改测试文件。"></textarea><div class="suggest">${["算了，还是用 HTML 吧。","把 Markdown 改成 HTML。","不要引入第三方库。","继续"].map(s=>button("suggest",s,null,"border")).join("")}</div>
      <p>只加入当前示例会话，不会发送给模型。请勿输入敏感内容。</p><div class="actions">${button("close","取消",null,"border")}<button class="primary" type="submit">${icon("Send",16)}加入对话</button></div></form>`);break;
    case "compact":await load("compact",data.current);break;
    case "confirmStop":modal("关闭演示服务",'<p>将停止本机演示服务并清除临时示例，真实会话不受影响。</p><div class="actions">'+button("close","取消",null,"border")+button("stop","关闭服务","X","primary")+'</div>');break;
    case "stop":await load("stop",data.current);break;
    case "confirmReset":modal("重置示例",`<p>将移除你在当前示例中新增的消息和交接记录。其他会话不受影响。</p><div class="actions">${button("close","取消",null,"border")}${button("reset","确认重置","RotateCcw","primary")}</div>`);break;
    case "reset":$("dialog").close();filter="all";query="";await load("reset",data.current);break;
    default:guides(a);
  }
});
document.addEventListener("input",e=>{
  if(e.target.id==="summary")$("auditResult").replaceChildren();
  if(e.target.id==="findAll"){const term=e.target.value.trim();findSeq++;$("matches").replaceChildren();clearTimeout(findTimer);findTimer=setTimeout(()=>findAll(term),150);}
  if(e.target.id==="range")$("val").textContent=e.target.value;
  if(e.target.id==="query"){if(filter==="source"&&!/^\d+$/.test(e.target.value)){
    filter="all";document.querySelector('[data-do="filter:source"]')?.remove();
    document.querySelector('[data-do="filter:all"]')?.classList.add("picked");
  }query=e.target.value.trim();$("results").innerHTML=results();}
  if(e.target.id==="sessionSearch")menuList(e.target.value);
});
document.addEventListener("submit",e=>{
  e.preventDefault();
  if(e.target.id==="budgetForm"){
    const n=Number($("range").value);$("dialog").close();filter="all";query="";
    load("view",data.current,"",n);return;
  }
  if(e.target.id!=="write")return;
  const text=e.target.elements.prompt.value.trim();if(!text||busy)return;
  $("dialog").close();query="";filter="all";page="overview"; load("input",data.current,text);
});
document.addEventListener("keydown",e=>{
  if($("dialog").open && $("findAll") && !e.isComposing && ["ArrowDown","ArrowUp","Enter"].includes(e.key)){
    const choices=[...$("matches").querySelectorAll(".hit")];
    if(!choices.length)return;
    if(e.key==="Enter"){
      if(e.target===$("findAll")){e.preventDefault();choices[0].click();}
      return;
    }
    e.preventDefault();
    const i=choices.indexOf(document.activeElement);
    if(i===0&&e.key==="ArrowUp")$("findAll").focus();
    else choices[e.key==="ArrowDown"?(i+1)%choices.length:i<0?choices.length-1:i-1].focus();
    return;
  }
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"&&data&&!$("dialog").open){e.preventDefault();projectSearch();}
  if(e.key==="/" && !$("dialog").open && data?.current && !e.target.matches("input,textarea")){
    e.preventDefault();navigate("list");$("query").focus();
  }
  if(e.key==="Escape")document.body.classList.remove("opened");
});
setInterval(()=>{
  if(data && !data.demo && !busy && !document.hidden && !$("dialog").open && document.activeElement!==$("query"))
    load("view",data.current||"","",null,true);
},10000);
// Deliberately manual. Summary text stays in this dialog and never goes to /api.
function openAudit(){
  modal("核对压缩摘要",`<section class="audit">
    <p>粘贴助手生成的摘要，和本会话的约束、变更及暂停项逐句核对。只在浏览器内处理，关闭即清空。</p>
    <textarea id="summary" placeholder="在此粘贴摘要，支持分行和项目符号" aria-label="待核对摘要" maxlength="200000" autocomplete="off" spellcheck="false"></textarea>
    <div class="actions">${data.demo&&data.current==="example-1"?button("sampleAudit","填入有遗漏的示例","FileText","border"):""}${button("auditNow","核对原话","ScanLine","primary")}</div>
    <div id="auditResult" aria-live="polite"></div>
  </section>`);
}
function auditNow(){
  const text=$("summary").value.trim();
  const output=$("auditResult");
  if(!text){output.textContent="请先粘贴一段摘要。";return;}
  const {missing,stale,matched,repair}=auditSummary(data.rows,text);
  const group=(label,rows,style)=>rows.length?`<section class="auditGroup ${style}"><h3>${label} · ${rows.length}</h3>${rows.slice(0,12).map(r=>
     `<div><small>#${r.seq}</small><span>${esc(r.body)}${r.replaced_by?` <small>→ 第 ${r.replaced_by} 轮更新</small>`:""}</span></div>`).join("")}
     ${rows.length>12?"<small>只展示前 12 条</small>":""}</section>`:"";
  output.innerHTML=`<p>匹配 ${matched.length} 条关键原话。未匹配可能只是改写，命中旧句也可能是在解释变更。</p>
    ${group("仍出现在摘要中的旧句",stale,"older")}${group("未找到原句",missing,"absent")}
    ${repair?`<div class="patchHead"><h3>给助手的核对提示</h3>${button("copyRepair","复制提示","Copy","border")}</div>
    <textarea id="repair" autocomplete="off" aria-label="核对提示"></textarea>`:"<p>检查范围内未发现需要补充的原话。</p>"}
    ${matched.length?`<details><summary>查看已匹配的原句</summary>${group("已匹配",matched,"matched")}</details>`:""}`;
  if(repair)$("repair").value=repair;
}
function animatePage(){
  if(matchMedia("(prefers-reduced-motion: reduce)").matches)return;
  const blocks=[...$("main").children];
  blocks.forEach((block,i)=>block.animate([{opacity:.3,transform:"translateY(5px)"},{opacity:1,transform:"translateY(0)"}],
      {duration:165,delay:i*12,easing:"cubic-bezier(.2,.7,.2,1)",fill:"backwards"}));
}
function quietReview(){
  const high=data.rows.filter(r=>r.state==="active"&&(
    r.conflict_with_turn||(r.hard_stop&&!r.included&&data.budget===data.defaultBudget)));
  if(high.length)return `<button class="auditLink notice" data-do="page:review">${icon("AlertCircle",15)}${high.some(r=>r.conflict_with_turn)?"操作要求有冲突":"禁令未带入"}${icon("ChevronRight",13)}</button>`;
  return `<button class="auditLink" data-do="audit">${icon("ScanLine",16)}核对一份摘要${icon("ChevronRight",13)}</button>`;
}
document.addEventListener("close",e=>{
  if(e.target===$("dialog")&&!e.target.open&&$("summary"))e.target.replaceChildren();
},true);
// Draw attention to the provenance of a single quote. No pointer tracking
// or layout reads are needed while the cursor moves inside a row.
function traceSource(event){
  const button=event.target.closest(".excerpt,.revisionLine");
  if(!button||button.contains(event.relatedTarget))return;
  const wires=document.querySelector(".wires");
  if(!wires)return;
  const entering=event.type==="pointerover"||event.type==="focusin";
  const id=button.dataset.do.split(":")[1];
  const sources=wires.querySelectorAll('[data-source="'+id+'"]');
  if(!sources.length)return;
  wires.classList.toggle("tracing",entering);
  for(const node of sources)node.classList.toggle("traced",entering);
}
for(const name of ["pointerover","pointerout","focusin","focusout"])
  document.addEventListener(name,traceSource);
document.addEventListener("DOMContentLoaded",()=>load());
