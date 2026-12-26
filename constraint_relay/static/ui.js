"use strict";
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[ch]);
const icon = (name, size=17) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]}</svg>`;
const brand = '<img src="/icon.svg" width="30" height="30" alt="">';
const hostName=()=>({codex:"Codex",claude:"Claude Code",gemini:"Gemini CLI",
  deepseek:"DeepSeek Harness",doubao:"豆包 PC",workbuddy:"WorkBuddy Code"})[data.agent];
const manualResume=()=>data.agent==="doubao";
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
document.documentElement.dataset.cover=localStorage.getItem("relayCover")==="off"?"off":"on";
const button = (action, name, symbol, css="", attrs="") => `<button type="button" class="${css}" data-do="${action}" ${attrs}>${symbol?icon(symbol):""}${esc(name)}</button>`;
const tool = (action, name, symbol, extra="") => button(action,"",symbol,"tool "+extra,`title="${name}" aria-label="${name}" ${extra==="off"?"disabled":""}`);
const current = () => data.sessions.find(s=>s.id===data.current);
const formatTime = t => new Date(t*1000).toLocaleString("zh-CN",{hour12:false,month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit"});
function label(r){
  if(r.closed_by_user)return `第 ${r.closed_by_user} 轮用户确认完成`;
  if(r.reported_done)return `用户确认第 ${r.reported_done} 轮任务已完成`;
  if(r.cancelled_by)return `第 ${r.cancelled_by} 轮取消`;
  if(r.reversed_by)return `第 ${r.reversed_by} 轮撤回`;
  if(r.replaced_by)return r.repeated?`第 ${r.replaced_by} 轮重申`:`已被第 ${r.replaced_by} 轮替代`;
  if(r.state==="expired")return "临时要求已过期";
  if(r.paused_by)return "暂缓";
  if(r.deferred)return "未带入，按需回查";
  if(!r.included)return "未带入预览";
  if(r.restored_by)return `第 ${r.restored_by} 轮恢复`;
  return "预览已包含";
}
function toast(text) {
  $("toast").textContent=text;
  $("toast").classList.add("on");
  clearTimeout(toastId);
  toastId=setTimeout(()=>$("toast").classList.remove("on"),2800);
}
const post = payload => fetch("/api",{method:"POST",headers:{"Content-Type":"application/json","X-Relay":key},body:JSON.stringify(payload)});
let memoryStale=false;
function useSnapshot(result,reset=false,readerIndex){
  const switching=result.current!==data?.current;
  if(switching||reset)shown=80;
  if(switching||reset||selectedReceipt()?.time!==result.history?.[atReceipt]?.time)atReceipt=null;
  data=result;
  memoryStale=false;
  if(switching){filter="all";query="";raw=false;restoreOverview();}
  data.rows?.forEach((r,index)=>r.index=index);
  if((filter==="deferred"&&!data.memory?.deferred)||(filter==="missing"&&!data.coverage?.omitted))filter="all";
  sessionLabels();
  render(readerIndex);
  if(switching&&drawerOpen())$("rail").querySelector(".projectSearch").focus();
  return switching;
}
// Rebuild from the complete new snapshot even when turn counts haven't changed.
// Resolve references before replacing data. Only positions and controls survive.
function refreshView(result){
  function rowIndex(index){
    const row=data.rows?.[index];
    return row?result.rows.findIndex(r=>r.seq===row.seq&&r.body===row.body):-1;
  }
  const selected=rowIndex(document.querySelector("#results .currentRow")?.dataset.do.split(":")[1]);
  const active=document.activeElement;
  const id=active.id;
  const scope=["#rail","#bar","#results","#reader",".preview","#main"].find(s=>active.closest(s));
  let action=active.dataset.do;
  const [kind,index]=(action||"").split(":");
  if(kind==="row"||kind==="copyRow")action=kind+":"+rowIndex(index);
  if(kind==="session")action="session:"+result.sessions.findIndex(s=>s.id===data.sessions[index].id);
  const details=[...document.querySelectorAll("#main details")];
  const expanded=details.map(d=>d.open);
  const summary=details.findIndex(d=>d.querySelector("summary")===active);
  const start=Number($("baseRecord")?.value),end=Number($("endRecord")?.value);
  const live=end===data.history?.length;
  const scrolls=["#rail",".sessions","#reader",".comparison",".readout",".filters",".ctx-evidence"].map(selector=>
    [selector,Array.from(document.querySelectorAll(selector),el=>[el.scrollLeft,el.scrollTop])]);
  const left=window.scrollX,top=window.scrollY;
  useSnapshot(result,false,selected);
  // Keep a chosen comparison, but let the default pair follow the latest receipt.
  if($("pair")&&start<end&&end<=data.history.length&&(!live||start!==end-1))
    $("pair").innerHTML=pairBody(start,live?data.history.length:end);
  const reading=document.querySelector("#results .currentRow");
  const sameRow=reading?.dataset.do==="row:"+selected;
  const sections=document.querySelectorAll("#main details");
  sections.forEach((d,i)=>{if(i<expanded.length)d.open=expanded[i];});
  for(const [selector,positions] of scrolls){
    if(selector==="#reader"&&!sameRow)continue;
    document.querySelectorAll(selector).forEach((el,i)=>{if(positions[i])el.scrollTo(...positions[i]);});
  }
  let target=sections[summary]?.querySelector("summary")||(id?$(id):null);
  if(scope&&action)target=document.querySelector(scope+' [data-do="'+CSS.escape(action)+'"]');
  if(kind==="session"&&!target)target=document.querySelector(".sessions .chosen");
  if(scope==="#reader"&&!sameRow)target=reading;
  if(!target&&(scope==="#results"||scope==="#reader"))target=reading||document.querySelector(".filters .picked");
  if(drawerOpen()&&!target)target=$("rail").querySelector(".projectSearch");
  target?.focus({preventScroll:true});
  window.scrollTo(left,top);
  if(kind==="session")target?.scrollIntoView({block:"nearest"});
}
async function load(action="view", session="", prompt="", budget=null, silent=false) {
  if(busy) return;
  busy=true;
  try {
    const same=action==="view" && session && session===data?.current;
    const revision=same && !memoryStale && (budget===null||budget===data.budget) ? data.revision : null;
    if(same && budget===null) budget=data.budget;
    let response = await post({action,session,prompt,revision,budget});
    if(same&&response.status===400){
      // A forgotten session is unknown when others remain. Drop its content
      // before requesting the default view, even if that second request fails.
      const {version,project,agent,demo,defaultBudget}=data;
      useSnapshot({version,project,agent,demo,defaultBudget,budget:defaultBudget,sessions:[]});
      response=await post({action:"view"});
    }
    if(!response.ok) throw Error(response.status===403 ? "请从终端重新打开带有访问密钥的本地链接。" : "无法读取会话，请刷新后重试。");
    const result=await response.json();
    if(result.unchanged){if(!silent)toast("已是最新记录");return;}
    if(result.stopped){
      $("dialog").close();
      document.body.innerHTML='<div class="empty big"><h1>演示服务已关闭</h1><p>重新运行 Launch-Demo.cmd 或 dashboard --demo 即可再次体验。</p></div>';
      return;
    }
    if(silent && ($("dialog").open||document.activeElement=== $("query")))return;
    if(action==="view"&&data&&result.current===data.current)return refreshView(result);
    const switching=useSnapshot(result,action!=="view");
    if(switching&&!silent)animatePage();
    if(action!=="view") toast(action==="compact" ? (data.pending?"已标记，模拟下一条输入后交接":"已模拟压缩，交接记录已更新") : action==="input" ? "已加入一轮用户输入" : "已恢复初始示例");
  } catch(error) {
    if(!data) $("main").innerHTML=`<h1>无法连接到本地面板</h1><p>${esc(error.message)}</p>`;
    else if(!silent) toast(error.message);
  } finally { busy=false; }
}

function sessionLabels(){
  if(data.demo)return;
  for(const s of data.sessions){
    const date=new Date(s.updated*1000);
    const pad=n=>String(n).padStart(2,"0");
    s.name=pad(date.getMonth()+1)+"/"+pad(date.getDate())+" "+pad(date.getHours())+":"+pad(date.getMinutes())+" · "+s.turns+" 轮";
  }
  // Stay inside the opened session. Never prefetch or store the content of
  // other sessions to make labels. Exclude commands, addresses and logs.
  const first=data.rows?.find(r=>r.state==="active"&&!r.paused_by&&!r.turn_only&&r.category==="goal"&&
    r.body.length>=5&&r.body.length<=180&&!/[<>{}\[\]@\\/\n\x60]|(?:token|password|secret|密钥|密码)|[\da-f]{18,}/i.test(r.body));
  if(first&&current()){
    const title=Array.from(first.body.trim().replace(/[.!?。？！]+$/g,""));
    current().name=title.slice(0,28).join("")+(title.length>28?"…":"");
  }
}
const narrowScreen=matchMedia("(max-width: 900px)");
const drawerOpen=()=>document.body.classList.contains("opened");
function syncMenu(){
  const toggle=$("bar")?.querySelector('[data-do="menu"]');
  if(!toggle)return;
  toggle.setAttribute("aria-controls","rail");
  toggle.setAttribute("aria-expanded",String(narrowScreen.matches?drawerOpen():!document.body.classList.contains("collapsed")));
  return toggle;
}
function setDrawer(open){
  if(open===drawerOpen())return;
  document.body.classList.toggle("opened",open);
  $("workspace").inert=open;
  const toggle=syncMenu();
  if(open)$("rail").querySelector(".projectSearch").focus();
  else toggle.focus({preventScroll:true});
}
narrowScreen.addEventListener("change",()=>{
  if(drawerOpen())setDrawer(false);
  else syncMenu();
});

function frame(){
  const recent=data.sessions.slice(0,16);
  // Always leave a path back to a selected older session, without
  // rendering every historical session on each silent refresh.
  if(current()&&!recent.includes(current()))recent.unshift(current());
  const scroll=$("rail").querySelector(".sessions")?.scrollTop||0;
  $("rail").innerHTML=`
    <div class="brand">${brand}<b>Constraint Relay</b></div>
    <button class="projectSearch" data-do="findAll">${icon("Search",16)}搜索项目原话 <kbd>${/Mac/.test(navigator.platform)?"⌘ K":"Ctrl K"}</kbd></button>
    <nav aria-label="工作区">${Object.entries(pages).filter(([id])=>id!=="history"||!manualResume()).map(([id,[name,s]])=>button("page:"+id,name,s,id===page?"selected":"",id===page?'aria-current="page"':"")).join("")}${button("audit","核对摘要","TextQuote")}</nav>
    <section class="recent"><div class="caps">最近会话${data.sessions.length>16?button("sessionMenu",`全部 ${data.sessions.length}`,"ChevronRight","link"):tool("sessionMenu","搜索会话","Search")}</div>
      <div class="sessions">${recent.map(s=>`<button data-do="session:${data.sessions.indexOf(s)}" class="${s===current()?"chosen":""}" title="${esc(s.name)}" ${s===current()?'aria-current="true"':""}><span class="truncate">${esc(s.name)}</span></button>`).join("") || '<span class="muted">暂时没有会话</span>'}</div>
    </section>
    <footer>${data.demo?button("setup","接入我的项目","Plug","connect"):""}
      ${button("help","使用指南","BookOpen")}${button("settings","面板设置","Settings")}
      <div class="local">${icon("HardDrive",15)} 本地存储<span>v${esc(data.version)}</span></div>
    </footer>`;
  const list=$("rail").querySelector(".sessions");
  list.scrollTop=scroll;
  const selected=list.querySelector(".chosen");
  if(selected&&list.clientHeight){
    const top=selected.offsetTop-list.offsetTop;
    if(top<scroll||top+selected.offsetHeight>scroll+list.clientHeight)
      list.scrollTop=Math.max(0,top-list.clientHeight/2);
  }
  $("bar").innerHTML=`${tool("menu","切换侧栏","PanelLeft")}<i></i><button class="switch" data-do="sessionMenu" aria-label="切换会话" title="切换会话">${icon("Folder",16)}<span class="truncate">${esc(data.project)}</span></button>
    ${icon("ChevronRight",13)}<b>${pages[page][0]}</b><div class="spacer"></div>
    <div class="utilities"><span class="status"><em></em>${data.demo?"演示模式":data.memory?.editable?"偏好可编辑":"本地只读"}</span><i></i>
    ${tool("refresh","刷新会话","RefreshCw")}${tool("theme","切换主题",document.documentElement.dataset.theme==="dark"?"Sun":"Moon")}</div>`;
  syncMenu();
}
// Small, self-contained chapter illustrations. No text or data is encoded in them.
function chapterMark(name){
  const motifs={
    list:`<g stroke-linejoin="round">
      <path fill="#6357b7" d="m6 39 26 13 26-13v4L32 57 6 43z"/>
      <path fill="#957ce1" d="M32 26 58 39 32 52 6 39z"/>
      <path fill="#b6a4ff" d="M6 29h52v4L32 46 6 33z"/>
      <path fill="#ede8ff" d="M32 16 58 29 32 42 6 29z"/>
      <path fill="#7965da" d="m6 19 26 13 26-13v4L32 36 6 23z"/>
      <path fill="url(#sheets)" d="M32 6 58 19 32 32 6 19z"/>
      <path fill="none" stroke="#fff" opacity=".95" stroke-width="2.2" stroke-linecap="round" d="m24 16 12 6m-17-3 8 4"/>
      <path fill="#ffbc73" d="m43 11 7 3-13 7v-5l-6 1z"/>
    </g>`,
    review:`<circle cx="32" cy="32" r="26" fill="#148c80"/>
      <circle cx="32" cy="30.5" r="25.8" fill="url(#radar)"/>
      <g stroke="#d5fff7" fill="none" opacity=".62">
        <circle cx="32" cy="30.5" r="20"/><circle cx="32" cy="30.5" r="13"/><circle cx="32" cy="30.5" r="6"/>
        <path d="M12 30.5h40M32 10.5v40"/>
      </g>
      <path d="M32 31V9a22 22 0 0 1 19 11z" fill="#e4fff3" opacity=".52"/>
      <path stroke="#ecfff9" stroke-linecap="round" stroke-width="2.5" d="m32 31 18-11"/>
      <circle cx="32" cy="31" r="2.8" fill="white"/><circle cx="22" cy="39" r="3.5" fill="#fded94"/>
    `,
    changes:`<g stroke-linejoin="round">
      <rect x="22" y="8" width="34" height="37" rx="8" fill="#4e9bdc" transform="rotate(9 39 26)"/>
      <path d="m36 20 15 2" stroke="#f8fdff" stroke-width="3.3" stroke-linecap="round"/>
      <rect x="8" y="19" width="36" height="37" rx="8" fill="#209e89" transform="rotate(-8 26 38)"/>
      <rect x="8" y="17" width="36" height="37" rx="8" fill="url(#slip)" transform="rotate(-8 26 36)"/>
      <path d="m18 37 16-2m-9-7 2 16" stroke="white" stroke-width="3.4" stroke-linecap="round"/>
    </g>`,
    history:`<circle cx="32" cy="33.5" r="25.5" fill="#cd692d"/>
      <circle cx="32" cy="31.5" r="25.5" fill="url(#clockFace)"/>
      <circle cx="32" cy="31.5" r="20.5" fill="#fff9ee" stroke="#e99b5b" stroke-width="1"/>
      <g stroke-linecap="round" fill="none">
      <path stroke="#c39769" stroke-width="2" d="M32 14v2m0 31v2M15 31h2m30 0h2"/>
      <path d="M32 20v12l8 5" stroke="#503e38" stroke-width="3.4"/>
      <path stroke="#e26b42" stroke-width="1.6" d="m22 41 12-11"/></g>
      <circle cx="32" cy="32" r="2.8" fill="#ef723e"/>`
  };
  const inks={
    list:["sheets","#c6afff","#8f78eb"],review:["radar","#7ee1bc","#129a8e"],
    changes:["slip","#78e2ba","#15ae99"],history:["clockFace","#ffd499","#f18b43"]
  };
  const [id,top,bottom]=inks[name];
  return `<svg class="chapterMark" aria-hidden="true" width="54" height="54" viewBox="0 0 64 64">
    <defs><linearGradient id="${id}" x2=".6" y2="1"><stop stop-color="${top}"/><stop offset="1" stop-color="${bottom}"/></linearGradient></defs>
    ${motifs[name]}</svg>`;
}

function render(readerIndex) {
  if(!current())page="overview";
  $("workspace").dataset.page=page;
  $("workspace").classList.toggle("onboard",!current());
  frame();
  document.title=pages[page][0]+" · Constraint Relay";
  if(!current()){
    $("main").innerHTML=`<div class="heading"><div class="headingText"><h1>等待第一段会话</h1>
    <p class="meta">${esc(data.project)} · ${hostName()}</p></div>
    <div class="actions">${button("setup","查看接入步骤","PlugZap","primary")}</div></div>
    <div class="firstRun"><section class="gettingStarted"><h2>如何确认接入成功</h2>
    <p>在这个项目${["deepseek","doubao"].includes(data.agent)?"启用插件":"启用钩子"}后，给 ${hostName()} 发一条不含敏感信息的消息。新记录会自动出现在这里，已有会话不会导入。</p>
    <p>${manualResume()?"需要接续时，请把交接文本复制给豆包。":"下次压缩或恢复时，就能回看交接带入了哪些原话。"}</p>
    ${button("refresh","检查新记录","RefreshCw","border")}</section>
    ${canEditMemory()?`<section class="initialPrefs card" aria-label="交接偏好">
      <div class="cardhead"><h2>交接偏好</h2><span>仅此项目 · ${hostName()}</span></div>
      <div class="memoryBox preferences">${preferenceFields()}${memoryStatus()}</div>
    </section>`:""}</div>`;
    return;
  }
  const overview=page==="overview";
  const title=overview?current().name:pages[page][0];
  $("main").innerHTML=`<div class="heading"><div class="headingText">
    ${overview?"":chapterMark(page)}<h1 id="pageTitle" tabindex="-1"${overview?' class="sessionLabel"':""}>${esc(title)}</h1>
    <div class="meta">${overview?"":`<span class="sessionLabel">${esc(current().name)}</span><s></s>`}${icon("SquareTerminal",15)}${hostName()}<s></s>${data.turns} 轮对话<s></s>${manualResume()?"手动接续":data.history.filter(e=>e.event==="compact").length+" 次压缩"}</div></div>
    <div class="actions">${past()?button("time:"+data.history.length,"返回当前预览","ArrowLeft","primary"):
      (data.demo?button("input","模拟输入","Plus","border"):"")+
      (manualResume()?button("quickCopy","复制交接","Copy","border",data.brief?"":"disabled"):data.demo?button("compact","模拟压缩","ChevronsDownUp","border"):"")+
      button("compose","导出交接","ArrowUpRight","primary",page==="review"?'data-context="open"':"")}</div></div>`+
    (data.pending&&!past()?'<p class="pending">Gemini CLI 已请求压缩，等待下一条用户消息。</p>':"")+
    (page==="review"?reviewPage():overview?overviewPage():page==="list"?listPage():historyPage());
  if(page==="list")updateReader(readerIndex);
}
function changeButton(){
  const previous=data.history.at(-1);
  if(!previous)return button("page:list","查看记忆清单","ArrowRight","link");
  return `<button class="compare" data-do="compare:${data.history.length}">与上次交接相比 ${icon("ArrowRight",14)}</button>`;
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
  <p>${assistMode()==="host"?"这里只试算基础预算。实际交接以安装预算为基础，额外核对的用量另计。":"只改变面板预览。实际钩子仍按安装时的预算工作。"}</p>
  <div class="budgetline"><b id="val">${data.budget}</b> UTF-8 字节</div>
  <input type="range" id="range" min="900" max="${maximum}" step="1" value="${data.budget}" aria-label="预览预算">
  <div class="preset">${[...new Set([900,1600,data.defaultBudget,maximum])].map(v=>button("budget:"+v,v===data.defaultBudget?"面板默认":v+" B",null,"border")).join("")}</div>
  <p>${quotesMode()==="compact"?"按标准格式筛选，之后再精简。":""}筛选前的有效原话与交接说明共 ${full} B。${data.memory?.deferred?"增加预算后仍会按交接偏好筛选。":""}${full>32768?"超出安装上限，可手动导出交接。":button("budget:"+target,data.memory?.deferred?"试算带入其余原话":"试算全部带入","ArrowUpRight","link")}</p>
  <div class="actions">${button("close","取消",null,"border")}<button type="submit" class="primary">应用预览</button></div></form>`);
}
function memory(){
  const list=page==="list";
  const rows=matchingRows();
  const filters={all:"全部",goal:"目标",rule:"约束",change:"变更"};
  if(data.rows.some(r=>r.category==="note"))filters.note="备注";
  if(list)filters.retired="已失效";
  if(filter==="source")filters.source="来源轮次";
  if(list && data.coverage.omitted)filters.missing=data.memory?.deferred?"预算未带入":"未带入";
  if(list && data.memory?.deferred)filters.deferred="按需回查";
  const counter=`<span class="counter">${rows?.length??selectedReceipt().selected}</span>`;
  const head=`<div class="cardhead"><h2>${list?"会话原话":past()?"当时带入的原话":manualResume()?"可交接的原话":"带入的原话"}</h2>${counter}<div class="spacer"></div>${list?memoryLink():past()?"":button("page:list","查看全部", "ArrowUpRight","link")}</div>`;
  return `<section class="card memories">
    ${inlinePanel()?"":head}
    <div class="filters">${Object.entries(filters).map(([k,v])=>button("filter:"+k,v,null,k===filter?"picked":"",`aria-pressed="${filter===k}"`)).join("")}
    ${inlinePanel()?counter:""}<div class="spacer"></div>${list||past()?"":tool("search","搜索记忆","Search")}</div>
    ${list?`<label class="search">${icon("Search")}<input id="query" type="search" placeholder="搜索内容或来源轮次" value="${esc(query)}"></label>`:""}
    <div id="results">${results(rows)}</div>
  </section>`;
}
function matchingRows(){
  if(past()&&!selectedReceipt().indexes)return null;
  const term=query.toLowerCase();
  if(page==="list")return data.rows.filter(r=>{
    if(filter==="source")return String(r.seq)===term;
    if(term&&!r.body.toLowerCase().includes(term)&&String(r.seq)!==term)return false;
    if(filter==="all")return !!term||r.state==="active";
    if(filter==="retired")return r.state!=="active";
    if(filter==="deferred")return r.deferred;
    return r.state==="active"&&(filter==="missing"?!r.included&&!r.deferred:r.category===filter);
  });
  return (past()?selectedReceipt().indexes:nowSet()).map(i=>data.rows[i]).filter(r=>filter==="all"||r.category===filter);
}
function updateResults(next=filter,reset=true){
  if(reset)shown=80;
  if(filter==="source"&&next!=="source"){
    if(query===$("query").value.trim())query=$("query").value="";
    document.querySelector('[data-do="filter:source"]')?.remove();
  }
  filter=next;
  document.querySelectorAll('.filters [data-do^="filter:"], .legend [data-do^="type:"]').forEach(b=>{
    const chosen=b.dataset.do.split(":")[1]===filter;
    b.classList.toggle("picked",chosen);
    b.setAttribute("aria-pressed",String(chosen));
  });
  const rows=matchingRows();
  document.querySelector(".memories .counter").textContent=rows?.length??selectedReceipt().selected;
  $("results").innerHTML=results(rows);
  if(page==="list")updateReader();
}
function results(rows){
  if(!rows)return '<div class="empty">这次交接只有统计记录。</div>';
  if(!rows.length)return `<div class="empty">${icon("Inbox",26)}${page==="overview"&&filter==="all"?(past()?"这次没有带入原话。":"当前没有可带入的原话。"):"没有匹配的记忆"}</div>`;
  const all=page==="list"||past();
  const origins=new Map();
  for(const r of data.rows){
    if(r.replaced_by&&!r.repeated&&!r.closed_by_user&&!origins.has(r.replaced_by))origins.set(r.replaced_by,r.seq);
  }
  const cap=all?shown:9+(shown-80);
  return rows.slice(0,cap).map(r=>{
    const annotation=past()?(r.replaced_by>selectedReceipt().turn?"后来在第 "+r.replaced_by+" 轮更新":""):
      filter==="all"&&query&&r.state!=="active"?"已失效 · "+label(r):
      r.paused_by||r.reported_done||r.restored_by||!r.included?label(r):
      r.corrects_turn?`更正第 ${r.corrects_turn} 轮`:r.restores?.length?"恢复第 "+r.restores.join("、")+" 轮":
      origins.has(r.seq)?"更新了第 "+origins.get(r.seq)+" 轮":"";
    return `<button class="row excerpt" data-do="row:${r.index}" title="查看第 ${r.seq} 轮原话">
      <small class="turnNo" aria-label="第 ${r.seq} 轮">${String(r.seq).padStart(2,"0")}</small>
      <span class="bodyText"><span class="${all?"":"shortQuote"}">${esc(r.body)}</span>
      ${annotation?`<small class="annotation">${esc(annotation)}</small>`:""}</span>${icon("ArrowUpRight",15)}</button>`;
  }).join("")
    +(rows.length>cap?button("more",`再显示 ${Math.min(rows.length-cap,80)} 条`,"ChevronDown","link more"):"");
}
function changes(index=data.history.length){
  const before=data.history[index-1], prior=index<data.history.length;
  const after=prior?data.history[index].indexes:nowSet();
  const delta=compare(before?.indexes,after);
  const checks=prior?[]:data.coverage.host_review_turns||[];
  const review=checks.length?`<button class="scopeLink" data-do="scope">${icon("ArrowRightLeft",15)}助手核对范围 · 第 ${checks.join("、")} 轮${icon("ChevronRight",13)}</button>`:"";
  if(!delta)return review+`<p class="subtle">${prior?(before?"没有完整的来源记录可供对比。":"这是最早一次交接。"):before?"上次交接没有保留来源位置。":"首次压缩后，会在这里列出交接内容的变化。"}</p>`;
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
  const caption=inlinePanel()?"":`<div class="diffTitle">自第 ${before.turn} 轮交接以来 ${deltaLabels(delta)}</div>`;
  return review+caption+(lines||'<p class="subtle">这次带入的原话没有变化。</p>');
}
function previewCost(){
  const review=data.coverage.assist, ceiling=data.coverage.budget??data.budget;
  const extra=Number.isSafeInteger(review?.added_bytes)?review.added_bytes:0;
  const saved=data.coverage.projection?.saved_bytes;
  const asBytes=value=>esc(value.toLocaleString("en-US"));
  const percent=length=>Math.min(100,Math.max(0,length/ceiling*100));
  const split=extra&&!saved;
  const details=saved?`<p class="budgetParts"><strong>紧凑格式节省 ${asBytes(saved)} B</strong>
    ${extra?`额外核对 ${asBytes(extra)} B（精简前）`:""}</p>`:extra?`<p class="budgetParts">
    <span>基础 ${asBytes(data.size-extra)} / ${asBytes(review.base_budget)} B</span>
    <span>额外核对 ${asBytes(extra)} / ${asBytes(review.limit)} B</span></p>`:"";
  return `<div class="capacity"><button data-do="openBudget" title="试算交接预算">${icon("SlidersHorizontal",14)} ${data.budget===data.defaultBudget?"交接预算":"试算预算"}</button>
    <b>${asBytes(data.size)} <small>/ ${asBytes(ceiling)} B</small></b>
    <div aria-hidden="true"><span style="width:${percent(split?data.size-extra:data.size)}%"></span>${split?`<i style="width:${percent(extra)}%"></i>`:""}</div>
    ${details}</div>`;
}
function preview(){
  const previous=data.history.at(-1);
  const original=raw||manualResume();
  const title=manualResume()?"复制到豆包后接续":raw?"交接原文":!inlinePanel()?"交接变化":previous?.indexes?`自第 ${previous.turn} 轮交接以来`:"下次交接";
  return `<section class="card preview">
    <div class="cardhead"><h2>${title}</h2>${tool("previewHelp","预览说明","CircleHelp","tiny")}
      <div class="spacer"></div>${manualResume()?"":tool("raw",raw?"查看变化":"查看交接原文",raw?"AlignLeft":"Code2",raw?"pressed":"")}${tool("copy","复制交接原文","Copy")}</div>
    <div class="readout">${original?`<pre>${esc(data.brief)}</pre>`:changes()}</div>
    ${!original&&data.history.length?`<div class="detailLink">${changeButton()}</div>`:""}
    ${previewCost()}
    ${data.coverage.omitted?`<button class="warning" data-do="type:missing">${icon("ListFilter",14)}${data.coverage.omitted} 条因预算未带入，查看原话 ${icon("ChevronRight",13)}</button>`:""}
    <div class="trail"><button class="auditLink" data-do="audit">${icon("ScanLine",16)}核对一份摘要${icon("ChevronRight",13)}</button></div>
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
function modal(title,body){
  setDrawer(false);
  $("dialog").innerHTML=`<div class="cardhead"><h2 id="dialogTitle">${esc(title)}</h2><div class="spacer"></div>${tool("close","关闭","X")}</div><div class="dialogBody">${body}</div>`;
  $("dialog").setAttribute("aria-labelledby","dialogTitle");
  if(!$("dialog").open)$("dialog").showModal();
  $("dialog").scrollTop=0;
  $("dialog").querySelector("input,textarea")?.focus();
}
function navigate(target){
  atReceipt=null;page=target;shown=80; filter="all";query="";
  $("dialog").close();setDrawer(false);
  render(); window.scrollTo(0,0);
}
function menuList(term=""){
  $("sessionOptions").innerHTML=data.sessions.map((s,i)=>(s.name+" "+s.id).toLowerCase().includes(term.toLowerCase())?`<button class="row" data-do="session:${i}">${icon("MessageSquare")}<span class="truncate">${esc(s.name)}</span><div class="spacer"></div>${data.demo?"":`<small>${esc(s.id.slice(-8))}</small>`}${icon(s===current()?"Check":"ChevronRight")}</button>`:"").join("")||'<div class="empty">没有匹配的会话</div>';
}
const exportStale="会话或偏好可能已变更，请刷新后重新选择原话。";
async function currentForExport(snapshot){
  // Keep clipboard text, audit input and drafts inside this tab. Real
  // sessions can change while polling is paused in a modal or past view.
  if(snapshot!==data)return false;
  if(data.demo)return true;
  const stamp=snapshot.memory?.stamp;
  if(!snapshot.current||!stamp)return false;
  try{
    const response=await post({action:"validate",session:snapshot.current,stamp});
    return response.ok&&(await response.json()).unchanged===true&&data.current===snapshot.current&&data.memory?.stamp===stamp;
  }catch{return false;}
}
async function copy(text,check=true) {
  if(!text)return toast("没有可复制的内容");
  if(check&&!await currentForExport(data))return toast(exportStale);
  try {await navigator.clipboard.writeText(text);toast("已复制到剪贴板");}
  catch{modal("手动复制",`<textarea readonly>${esc(text)}</textarea>`);$("dialog").querySelector("textarea").select();}
}

const voteNames={more:"优先带入",less:"减少带入"};
const modeNames={adaptive:"自适应",classic:"经典"};
const assistNames={off:"关闭",host:"当前助手"};
const assistMode=()=>!manualResume()&&data.memory?.assist==="host"?"host":"off";
const quotesNames={standard:"标准",compact:"紧凑"};
const quotesMode=()=>data.memory?.quotes==="compact"?"compact":"standard";
const canEditMemory=()=>data.memory?.editable===true&&!memoryStale;
const memoryLink=()=>data.memory&&current()?button("preferences","交接偏好","SlidersHorizontal","memoryLink",'aria-haspopup="dialog"'):"";
const recallLink=()=>data.memory?.deferred?button("seeType:deferred",`${data.memory.deferred} 轮按需回查`,"ChevronRight","link recallLink"):"";
const staleNotice=()=>(memoryStale==="saved"?"偏好已保存，请刷新查看。":"会话或偏好已变更，本次未保存。")+button("refreshMemory","刷新会话","RefreshCw","link");
const memoryStatus=()=>`<div class="memoryStatus" role="status">${memoryStale?staleNotice():""}</div>`;
function memoryChoice(action,choices,selected){
  return Object.entries(choices).map(([value,name])=>button(action+":"+value,name,value===selected?"Check":null,
    "border",`aria-pressed="${value===selected}"`)).join("");
}
function quotePreference(){
  const mode=quotesMode(), saved=data.coverage?.projection?.saved_bytes;
  const control=canEditMemory()?
    `<div class="memoryEdit" role="group" aria-label="原话格式" aria-describedby="quotesHelp">${memoryChoice("memoryQuotes",quotesNames,mode)}</div>`:
    `<strong>${quotesNames[mode]}</strong>`;
  const tip=mode==="standard"||!current()?"六条起可合并成表格，原话和标注不变。":
    saved?`本次预览保留相同原话和标注，节省 ${esc(saved.toLocaleString("zh-CN"))} 字节。`:"本次预览沿用标准格式。六条起且能缩短时才合并。";
  return `<div class="memoryLine"><h3>原话格式</h3>${control}</div>
    <p id="quotesHelp">${tip}旧版读取工具请用标准格式。</p>`;
}
function assistPreference(){
  if(manualResume())return `<div class="memoryLine"><h3>额外核对</h3><span>不支持</span></div>
    <p>豆包 PC 仅记录输入。手动粘贴的交接原话可能发给模型。</p>`;
  const mode=assistMode();
  const choice=canEditMemory()&&!manualResume()?
    `<div class="memoryEdit assistChoices" role="group" aria-label="额外核对" aria-describedby="assistHelp assistUsage">${memoryChoice("memoryAssist",assistNames,mode)}</div>`:
    `<strong>${assistNames[mode]}</strong>`;
  const line=`<div class="memoryLine"><h3>额外核对</h3>${choice}</div>`;
  const review=mode==="host"?data.coverage?.assist:null;
  const added=mode==="host"?review?.added_bytes:0;
  const refs=ids=>ids.filter(Number.isInteger).map(n=>`#${n}`).join("、");
  const detail=added>0?`<span class="assistDetail">请助手核对 ${refs(review.check)}${review.turns.length?`，其中 ${refs(review.turns)} 为补回的原话`:"，只引用已选原话"}。</span>`:"";
  const ask=["codex","claude","gemini"].includes(data.agent);
  const note=mode==="host"?"随当前请求核对遗漏和冲突。":"开启后由当前助手核对遗漏和冲突。";
  return line+`<p id="assistHelp">${note}交接仍可能发给模型并产生费用。</p>
    <div class="assistUsage" id="assistUsage">
      ${current()?`<div><span>本次预览额外用量${data.coverage.projection?.saved_bytes?"（精简前）":""}</span><strong>${Number.isInteger(added)?added+" 字节":"暂无数据"}</strong></div>${detail}`:""}
      <details><summary>${icon("ChevronRight",14)}查看用量规则</summary>
        <p>基础预算 ${esc(data.budget.toLocaleString("zh-CN"))} 字节。额外核对最多增加 512 个 UTF-8 字节，合计不超过 32768 字节。${ask?"压缩后追问多项细节，还可用核对余量补一次原话。":""}</p>
        ${ask?`<p>自适应模式下，明确追问单个旧细节，每次可另补最多 900 字节。关闭额外核对仍可使用。${data.agent==="gemini"?"紧接压缩的第一句追问只用基础预算的余量。":""}</p>`:""}
        <p>无需另配密钥。字节数用于控制长度，实际 token 消耗和费用取决于助手与模型。</p>
      </details>
    </div>`;
}
function preferenceFields(){
  const m=data.memory;
  return `<div class="memoryLine"><h3>交接模式</h3>${canEditMemory()?
      `<div class="memoryEdit modes" role="group" aria-label="交接模式">${memoryChoice("memoryMode",modeNames,m.mode)}</div>`:
      `<strong>${esc(modeNames[m.mode])}模式</strong>`}</div>
    <p>${m.mode==="adaptive"?"按你的反馈调整取舍，重复背景留待回查。预算有限，细节可能遗漏。":"按固定规则筛选。你的反馈仍保留，切回自适应后继续生效。"}</p>
    ${assistPreference()}
    ${quotePreference()}`;
}
function preferences(){
  const m=data.memory;
  if(!m||!current())return;
  modal("交接偏好",`<section class="memoryBox preferences">
    ${preferenceFields()}
    <div class="memoryLine previewLine"><h3>本次预览</h3>${recallLink()||`<span>${esc(data.coverage.selected)} 条原话 · ${esc(data.size.toLocaleString("zh-CN"))} 字节</span>`}
      ${button("compareMemory","对比两种交接","ArrowUpRight","link",memoryStale?"disabled":"")}</div>
    <p>${m.automatic||m.learned?`重复背景 ${esc(m.automatic)} 轮，匹配个人模板 ${esc(m.learned)} 轮。`:""}${m.repeated?`另有 ${esc(m.repeated)} 个目标因省略后再次提出而提高优先级。`:""}${m.reconsidered?`你重申过省略的原话，后续 ${esc(m.reconsidered)} 轮相似内容已恢复常规筛选。`:""}${m.deferred?
      `按需回查的原话序列化后共 ${esc(m.saved_bytes.toLocaleString("zh-CN"))} 字节，实际用量见交接预览。`:""}</p>
    <div class="memoryLine"><h3>本机学习</h3><span>${esc(data.project)} · ${hostName()}</span></div>
    <p>${m.votes?`已反馈 ${esc(m.votes)} 轮，形成 ${esc(m.patterns)} 个个人模板。`:""}两条不同原话的反馈一致，就能在此项目和助手中按相同开头或标签筛选。反馈冲突时暂停。${data.demo?"演示结束后清除。":""}</p>
    ${!m.editable?`<p class="memoryGuide">${icon("LockKeyhole",15)} 当前面板只读。请在启动器选择「管理交接偏好」，或使用 <code>dashboard --manage-memory</code> 打开管理面板。</p>`:""}
    ${m.votes?`<div class="memoryEdit">${button("feedback","查看反馈","ChevronRight","border")}
      ${canEditMemory()?button("confirmMemoryReset","清除反馈","RotateCcw","link"):""}</div>`:""}
    ${memoryStatus()}</section>`);
  ($("dialog").querySelector('[aria-pressed="true"]')||$("dialog").querySelector('[data-do="close"]')).focus({preventScroll:true});
}
function feedbackList(){
  const m=data.memory;
  const turns=new Map();
  for(const row of data.rows){
    if(!row.memory_vote)continue;
    if(!turns.has(row.seq))turns.set(row.seq,[]);
    turns.get(row.seq).push(row);
  }
  const list=(m.feedback||[]).map(({turn,direction})=>{
    const rows=turns.get(turn)||[],active=rows.some(r=>r.state==="active");
    const text=rows.map(r=>r.body).join(" ")||"没有可显示的摘录";
    const title=`第 ${turn} 轮 · ${voteNames[direction]}${active?"":" · 已失效"}`;
    const preview=`<small>${esc(title)}</small><span class="truncate">${esc(text)}</span>`;
    return `<div class="ratingRow">${rows.length
      ?`<button class="ratingPreview" data-do="row:${rows[0].index}">${preview}</button>`
      :`<div class="ratingPreview">${preview}</div>`}
      ${canEditMemory()?button("withdrawVote:"+turn,"撤销",null,"link",`aria-label="撤销第 ${turn} 轮反馈"`):""}</div>`;
  }).join("");
  const others=data.sessions.map((s,i)=>s!==current()&&s.ratings?
    `<button class="trialQuote" data-do="ratedSession:${i}"><span>${s.ratings}</span>
      <span class="truncate">${esc(s.name)}</span>${icon("ChevronRight",15)}</button>`:"").join("");
  modal("交接反馈",`<section class="memoryBox feedback">
    <div class="memoryLine"><h3>${esc(current().name)}</h3><span>${m.feedback?.length||0} 轮</span></div>
    <p>原话失效后，反馈仍会参与个人模板的学习。撤销仅影响这轮反馈，保留原话和交接记录。${m.mode==="classic"?"经典模式已暂停应用反馈。":""}</p>
    ${memoryStatus()}${list||"<p>当前会话没有反馈。</p>"}
    ${others?`<div class="trialRows"><h3>其他有反馈的会话</h3>${others}</div>`:""}
    ${button("preferences","返回交接偏好","SlidersHorizontal","border")}</section>`);
  $("dialog").querySelector(".feedback button").focus({preventScroll:true});
}
async function compareMemory(node){
  const currentView=data, m=data.memory, dialog=$("dialog");
  if(busy||!current()||!m?.stamp||memoryStale||!dialog.open)return;
  const status=dialog.querySelector(".memoryStatus");
  node.disabled=busy=true;
  try{
    const response=await post({action:"compare-memory",session:data.current,stamp:m.stamp,budget:data.budget});
    if(!dialog.open||!node.isConnected||data!==currentView)return;
    if(response.status===409){
      status.innerHTML="会话已更新。"+button("refreshMemory","刷新会话","RefreshCw","link");
      return;
    }
    if(!response.ok)throw Error();
    const pair=await response.json();
    if(!dialog.open||!node.isConnected||data!==currentView)return;
    const number=n=>esc(n.toLocaleString("zh-CN"));
    const diff=pair.adaptive.bytes-pair.classic.bytes;
    const delta=diff===0?"两种模式占用相同":(diff<0?"少用 ":"多用 ")+number(Math.abs(diff))+" 字节";
    const changed=pair.adaptive.unique_count+pair.classic.unique_count;
    function size(mode){
      const r=pair[mode], width=Math.min(100,Math.max(0,r.bytes/pair.budget*100));
      return `<div class="trialLine ${mode}"><div class="memoryLine"><h3>${modeNames[mode]} · ${number(r.turns)} 轮</h3>
        <span>${number(r.bytes)} B</span></div>
        <div class="trialTrack" aria-hidden="true"><b style="width:${width}%"></b></div></div>`;
    }
    function only(mode){
      const part=pair[mode];
      if(!part.unique_count)return "";
      const list=part.unique.map(n=>{
        const rows=data.rows.filter(r=>r.seq===n&&r.state==="active");
        if(!rows.length)return "";
        return `<button class="trialQuote" data-do="row:${rows[0].index}" title="核对第 ${n} 轮原话">
          <span>${String(n).padStart(2,"0")}</span><span class="truncate">${esc(rows.map(r=>r.body).join(" "))}</span>${icon("ChevronRight",15)}</button>`;
      }).join("");
      return `<div class="trialRows"><div class="memoryLine"><h3>只有${modeNames[mode]}带入</h3><span>${number(part.unique_count)} 轮</span></div>
        ${list}${part.unique_count>part.unique.length?"<p>仅列出前 16 轮。</p>":""}</div>`;
    }
    function observed(){
      const pairs=pair.observed?.reassertions;
      if(!pairs?.length)return "";
      const links=pairs.slice(-3).reverse().map(({original,through,repeated})=>{
        const row=data.rows.find(r=>r.seq===repeated);
        if(!row)return "";
        return `<button class="trialQuote" data-do="row:${row.index}" title="查看第 ${repeated} 轮原话">
          <span>${String(original).padStart(2,"0")}</span><span class="truncate">第 ${through} 轮交接未带入，第 ${repeated} 轮重提</span>${icon("ChevronRight",15)}</button>`;
      }).join("");
      return `<div class="trialRows"><div class="memoryLine"><h3>交接后你又提过</h3><span>${number(pairs.length)} 次</span></div>
        ${links}<p>取自最近的交接记录${pairs.length>3?"，仅展示最近三条":""}。重提也可能只是强调。</p></div>`;
    }
    modal("对比两种交接",`<section class="memoryBox trial">
      <div class="trialHead"><strong>${delta}</strong><span>自适应与经典模式相比</span></div>
      <div class="trialBars">${size("adaptive")}${size("classic")}
        <div class="memoryLine"><span>截至第 ${number(pair.through)} 轮</span><span>相同预算 · ${number(pair.budget)} B</span></div>
      </div>
      ${changed?only("adaptive")+only("classic"):"<p>这次带入的原话相同。</p>"}
      ${observed()}
      <p>只对比基础交接，不含额外核对。试算不会修改偏好或记录。点开原话可核对取舍。</p>
      ${button("preferences","返回交接偏好","SlidersHorizontal","border")}</section>`);
    dialog.querySelector('[data-do="preferences"]').focus({preventScroll:true});
  }catch{
    if(dialog.open&&status.isConnected)status.textContent="无法完成试算，请刷新会话后重试。";
  }finally{
    busy=node.disabled=false;
  }
}
function confirmMemoryReset(){
  if(!canEditMemory()||!data.memory.votes)return;
  modal("清除交接反馈？",`<section class="memoryBox">
    <p>将永久清除「${esc(data.project)}」中 ${hostName()} 所有会话的 ${esc(data.memory.votes)} 轮反馈及由此学到的个人模板。此操作无法撤销。</p>
    <p>保留会话历史、自动识别结果和当前交接模式。其他项目和助手不受影响。</p>
    <div class="actions memoryEdit">${button("preferences","取消",null,"border")}${button("resetMemory","确认清除",null,"border clearMemory")}</div>
    ${memoryStatus()}</section>`);
  $("dialog").querySelector('[data-do="preferences"]').focus();
}
function turnMemory(item){
  if(!data.memory||past())return "";
  const notes=[];
  if(item.corrects_turn)notes.push(`更正第 ${esc(item.corrects_turn)} 轮`);
  if(item.recovered_from_turn)notes.push(`第 ${esc(item.recovered_from_turn)} 轮曾被省略，本轮重申后提高了优先级`);
  if(item.relevant_to_turn)notes.push(`与第 ${esc(item.relevant_to_turn)} 轮提到的内容有关，保留在候选中`);
  if(item.reconsidered_after)notes.push(`第 ${esc(item.reconsidered_after)} 轮重申了相似的内容，本轮按常规筛选`);
  if(item.memory_auto)notes.push("重复出现的背景信息");
  if(item.memory_focus)notes.push("空间有限，优先保留了这轮里的设置、改动或限定条件");
  if(item.memory_superseded)notes.push("之后提到了更正，这次暂不提高旧原话的优先级");
  else if(item.memory_stream&&!item.included)notes.push("同一时段有多条相似记录，在当前预算下靠后选择");
  if(item.memory_match)notes.push(`匹配「${esc(voteNames[item.memory_match])}」模板`);
  const editable=canEditMemory()&&item.can_rate===true;
  if(item.memory_vote&&!editable)notes.push(`已设为「${esc(voteNames[item.memory_vote])}」`);
  if(!item.can_rate&&!notes.length&&!item.deferred)return "";
  if(item.memory_vote&&data.memory.mode==="classic")notes.push("经典模式暂停应用反馈");
  return `<section class="memoryBox turnMemory" data-index="${item.index}">
    <div class="memoryLine"><h3>${editable?"整轮反馈":data.memory.editable?"本轮交接":"本轮交接 · 只读"}</h3>${memoryLink()}</div>
    ${notes.length?`<p>${notes.join(" · ")}</p>`:""}
    ${editable?`<div class="memoryEdit ratings" role="group" aria-label="调整第 ${item.seq} 轮的全部原话">
      ${memoryChoice("rate",item.can_reduce===true?voteNames:{more:voteNames.more},item.memory_vote)}
      ${button("rate:undo","恢复默认",null,"link",item.memory_vote?'title="仅撤销本轮反馈"':"disabled")}</div>`:""}
    ${memoryStatus()}</section>`;
}
async function saveMemory(node,op,value){
  const m=data.memory;
  if(!canEditMemory()||past()||!m.stamp||busy)return;
  const box=node.closest(".memoryBox"),dialog=node.closest("dialog");
  const initial=!current()&&!data.sessions.length&&box.closest(".initialPrefs");
  if(!current()&&(!initial||!["mode","assist","quotes"].includes(op)))return;
  const row=data.rows?.[box.dataset.index];
  const undo=op==="withdrawVote";
  const payload={action:initial?"defaults":"memory",stamp:m.stamp,budget:data.budget,op};
  if(!initial)payload.session=data.current;
  if(undo){
    if(!Number.isInteger(value)||!m.feedback?.some(r=>r.turn===value))return;
    Object.assign(payload,{op:"rate",value:"undo",turn:value});
  }else if(op==="rate"){
    if(row?.can_rate!==true||!Number.isInteger(row.seq)||value===row.memory_vote)return;
    if(value==="less"&&row.can_reduce!==true)return;
    if(value==="undo"?!row.memory_vote:!Object.hasOwn(voteNames,value))return;
    payload.turn=row.seq;
    payload.value=value;
  }else if(op==="mode"){
    if(!Object.hasOwn(modeNames,value)||value===m.mode)return;
    payload.value=value;
  }else if(op==="assist"){
    if(manualResume()||!Object.hasOwn(assistNames,value)||value===assistMode())return;
    payload.value=value;
  }else if(op==="quotes"){
    if(!Object.hasOwn(quotesNames,value)||value===quotesMode())return;
    payload.value=value;
  }else if(op!=="reset"||!m.votes||!node.matches(".clearMemory"))return;
  busy=true;
  box.setAttribute("aria-busy","true");
  const status=box.querySelector(".memoryStatus");
  try{
    const response=await post(payload);
    const result=response.ok?await response.json():null;
    if(response.status===409||(result?.saved&&result?.refresh)){
      memoryStale=result?.saved?"saved":true;
      document.querySelectorAll(".memoryEdit button").forEach(b=>b.disabled=true);
      document.querySelectorAll(".memoryStatus").forEach(el=>el.innerHTML=staleNotice());
      status.querySelector("button")?.focus();
      if(!box.isConnected)toast(result?.saved?"偏好已保存，请刷新查看。":"偏好已变更，请刷新会话。");
      return;
    }
    if(!response.ok)throw Error();
    if(initial){
      if(!result.memory||!Array.isArray(result.sessions))throw Error();
      useSnapshot(result);
      if(current())return;
      const target=document.querySelector(".initialPrefs");
      target.querySelector(`[data-do="${node.dataset.do}"]:enabled`)?.focus({preventScroll:true});
      return;
    }
    if(!result.memory||result.current!==data.current||!Array.isArray(result.rows))throw Error();
    const selected=row||data.rows[document.querySelector("#reader .turnMemory")?.dataset.index];
    const index=selected?result.rows.findIndex(r=>r.seq===selected.seq&&r.body===selected.body):-1;
    const fresh=result.rows[index];
    if(row&&fresh&&!dialog&&((filter==="deferred"&&!fresh.deferred)||(filter==="missing"&&fresh.included)))filter="all";
    useSnapshot(result,false,index);
    const message=undo?`已撤销第 ${value} 轮的反馈`:op==="assist"||op==="quotes"?"":op==="reset"?"已清除反馈和个人模板":op==="mode"?`已切换到${modeNames[value]}模式`:
      `第 ${row.seq} 轮${value==="undo"?"已恢复默认":"反馈已保存"}`;
    if(dialog?.open&&box.isConnected){
      if(undo)feedbackList();
      else if(!row)preferences();
      else if(fresh)describe(fresh);
      else dialog.close();
    }
    const target=dialog?dialog.querySelector(".memoryBox"):document.querySelector(`#reader .turnMemory[data-index="${index}"]`);
    if(!target||dialog&&!dialog.open){if(message)toast(message);return;}
    target.querySelector(".memoryStatus").textContent=message;
    (target.querySelector(`[data-do="${node.dataset.do}"]:enabled`)||target.querySelector(".memoryEdit button:enabled"))?.focus();
  }catch{
    const error="无法确认偏好已保存，请刷新会话后重试。";
    if(box.isConnected)status.textContent=error;
    else toast(error);
  }finally{
    box.removeAttribute("aria-busy");
    busy=false;
  }
}
function surroundingQuotes(item){
  // Only visible excerpts at the exact neighboring turn numbers. A gap can
  // be deliberate. Never step across it or look past the selected receipt.
  const receipt=past()?selectedReceipt():null;
  const sides=[item.seq-1,item.seq+1].map(seq=>{
    if(seq<1||(receipt&&seq>receipt.turn))return "";
    const rows=data.rows.filter(r=>r.seq===seq&&!r.turn_only&&!r.withheld&&
      !["filtered","continuation","expired"].includes(r.state));
    if(!rows.length)return "";
    const quotes=rows.map(r=>{
      const status=!receipt?label(r):!receipt.indexes?"当时仅有统计":
        receipt.indexes.includes(r.index)?"当时已带入":"当时未带入";
      return `<div class="nearbyLine"><small>第 ${esc(seq)} 轮 · ${esc(status)}</small>
        <span dir="auto">${esc(r.body)}</span></div>`;
    }).join("");
    return `<div class="nearbyTurn">${quotes}</div>`;
  });
  if(!sides.some(Boolean))return "";
  const name=sides.every(Boolean)?"查看前后原话":sides[0]?"查看上一轮原话":"查看下一轮原话";
  return `<details class="nearbyQuotes"><summary>${icon("ChevronRight",14)}${name}</summary>
    <div class="nearbyBody">${sides.join("")}</div></details>`;
}
function quoteDetails(item,allowCopy=true) {
  return `<div class="detail ${item.category}"><span class="badge">${icon(types[item.category][1],16)}${types[item.category][0]}</span>
    <span>第 ${item.seq} 轮 · ${past()?"当前状态为":""}${label(item)}</span></div><blockquote>${esc(item.body)}</blockquote>
    <p>摘自脱敏后的用户输入。${item.scope&&item.scope!=="project"?"范围为 "+esc(item.scope):""}${item.turn_only?"只在指定轮次有效。":""}</p>
    ${item.image_omitted===true?"<p>这条消息引用了图片。Relay 只保留文字，请回到原会话核对原图。</p>":""}
    ${surroundingQuotes(item)}
    ${turnMemory(item)}
    ${item.restored_by?`<h3>这条要求的变动</h3>${[item.prior_cancellation,item.restored_by].map(n=>data.rows.filter(r=>r.seq===n).map(r=>`<button class="hit eventQuote" data-do="row:${r.index}"><small>第 ${r.seq} 轮 · ${n===item.restored_by?"恢复":"取消"}</small>${esc(r.body)}</button>`).join("")).join("")}`:""}
    ${item.subject?`<p>原目标摘自第 ${item.subject.turn} 轮 · ${esc(item.subject.quote)}</p>`:""}
    ${data.rows.filter(r=>r.replaced_by===item.seq&&!r.repeated).map(r=>`<h3>${item.reported_done?"原任务":r.reversed_by?"撤回的要求":r.cancelled_by?"已取消的要求":"更新前"} · 第 ${r.seq} 轮</h3><button class="hit predecessor" data-do="row:${r.index}">${esc(r.body)} ${icon("ArrowUpRight",14)}</button>`).join("")}
    ${item.replaced_by?`<h3>第 ${item.replaced_by} 轮的更新</h3>${data.rows.filter(r=>r.seq===item.replaced_by).map(r=>`<blockquote>${esc(r.body)}</blockquote>`).join("")}`:""}
    ${allowCopy?button("copyRow:"+item.index,"复制原句","Copy","border"):""}`;
}
function describe(item){
  modal("记忆详情",quoteDetails(item)+quoteHistory(item));
}
function connection(){
  if(data.demo||!current())return;
  modal("连接 Agent",`<section class="connection">
    <h3>${esc(data.project)} · ${hostName()}</h3>
    <p>默认只读所选会话，切换会话不会改变已复制的配置。复制不会安装或启动服务。</p>
    <label>配置格式<select id="connectionFormat" autocomplete="off">
      <option value="toml"${data.agent==="codex"?" selected":""}>Codex · config.toml</option>
      <option value="json"${data.agent!=="codex"?" selected":""}>通用 · mcpServers JSON</option>
    </select></label>
    <p id="formatHelp"></p>
    <label><input id="checkpoints" type="checkbox" autocomplete="off">另允许 Agent 读取和改写本会话的本地进度笔记</label>
    <p class="connectionWarning">配置含完整项目路径、会话 ID 和本机程序路径。请勿上传或分享。</p>
    ${button("copyConnection","复制 MCP 配置","Copy","primary")}
    <div role="status"></div><div class="manualConfig"></div></section>`);
  explainConnection();
}
function explainConnection(){
  $("formatHelp").textContent=$("connectionFormat").value==="toml"?
    "添加到受信任项目的 .codex/config.toml。若已有同名配置，请替换对应段落，避免重复。":
    "合并到支持 MCP stdio 和 mcpServers 的客户端设置中。";
}
async function copyConnection(node){
  const panel=node.closest(".connection");
  if(!panel||data.demo||!current())return;
  const check=$("checkpoints"),status=panel.querySelector('[role="status"]');
  const manual=panel.querySelector(".manualConfig"),session=data.current;
  manual.replaceChildren();
  const format=$("connectionFormat");
  format.disabled=check.disabled=node.disabled=true;
  status.textContent="正在读取本机配置…";
  try{
    const response=await post({action:"connection",session,checkpoints:check.checked});
    if(!response.ok)throw Error();
    const {config,toml}=await response.json();
    if(!config?.mcpServers)throw Error();
    if(!panel.isConnected||!$("dialog").open||session!==data.current)return;
    const text=format.value==="toml"?toml:JSON.stringify(config,null,2);
    if(!text||typeof text!=="string")throw Error();
    try{
      await navigator.clipboard.writeText(text);
      status.textContent=check.checked?"已复制，包含进度笔记读写权限。":"已复制，只读当前会话。";
    }catch{
      status.textContent="无法访问剪贴板，请手动复制下方配置。";
      manual.innerHTML='<textarea readonly aria-label="MCP 配置" spellcheck="false" autocomplete="off"></textarea>';
      manual.firstChild.value=text;
      manual.firstChild.select();
    }
  }catch{
    status.textContent="无法读取配置，请刷新会话后重试。";
  }finally{
    format.disabled=check.disabled=node.disabled=false;
  }
}
let findTimer, findSeq=0, hits=[];
function projectSearch(){
  clearTimeout(findTimer);findSeq++;hits=[];
  modal("搜索项目原话",`<label class="search">${icon("Search",21)}
    <input id="findAll" aria-label="搜索项目原话" type="search" placeholder="搜索项目里的用户原话…" maxlength="128" autocomplete="off"></label>
    <div id="matches">${quickChoices()}</div>
    <div class="shortcuts"><span>${icon("Folder",14)}${esc(data.project)} · ${hostName()}</span>
    <kbd>↑</kbd><kbd>↓</kbd>选择 <kbd>↵</kbd>打开 <kbd>Esc</kbd>关闭</div>`);
}
function quickChoices(){
  const shortcuts=current()?[
    ["search","搜索当前会话","Search","/"],
    ["page:review","检查哪些要求会带入","ScanLine",""],
    manualResume()?["quickCopy","复制交接到剪贴板","Copy",""]:["page:history","对比两次交接","History",""],
    ["audit","用原话核对摘要","TextQuote",""],
    ["compose","导出 Markdown 交接","ArrowUpRight",""]
  ]:[["setup","查看接入步骤","PlugZap",""]];
  const option=(a,text,symbol,hint="")=>`<button data-do="${a}" class="quick">${icon(symbol,17)}<span class="truncate">${esc(text)}</span>
    ${hint?`<kbd>${hint}</kbd>`:""}</button>`;
  const others=data.sessions.map((s,i)=>({s,i})).filter(({s})=>s!==current()).slice(0,3);
  return '<h3>常用操作</h3>'+shortcuts.map(s=>option(...s)).join("")+
      (others.length?'<h3>切换会话</h3>'+others.map(({s,i})=>option("session:"+i,s.name,"MessageSquare")).join(""):"");
}
function highlightHit(text,term){
  const start=text.toLowerCase().indexOf(term.toLowerCase());
  if(start<0)return esc(text);
  const end=start+term.length;
  return esc(text.slice(0,start))+"<mark>"+esc(text.slice(start,end))+"</mark>"+esc(text.slice(end));
}
async function findAll(term){
  const ticket=++findSeq;
  const box=$("matches");
  if(!box)return;
  if(!term){box.innerHTML=quickChoices();return;}
  try{
    const resp=await post({action:"find",query:term});
    if(!resp.ok)throw Error();
    const json=await resp.json();
    if(ticket!==findSeq||$("findAll")?.value.trim()!==term)return;
    hits=json.matches;
    box.innerHTML=hits.length?`<p>最近 ${hits.length} 条，包含已失效的原话</p>`+hits.map((h,i)=>{
      const s=data.sessions.find(s=>s.id===h.session);
      return `<button class="hit" data-do="hit:${i}"><small>${esc(s?.name||h.session.slice(0,12))} · #${h.seq}</small><span>${highlightHit(h.body,term)}</span></button>`;
    }).join(""):"<p>没找到完全匹配的原话。</p>";
    if(term.length>=3&&current()&&data.memory?.stamp){
      box.insertAdjacentHTML("beforeend",button("findTopic","在当前会话找相关原话","Search","quick topicLink"));
    }
  }catch{if(ticket===findSeq)box.textContent="搜索失败，请稍后再试。";}
}
async function findTopic(){
  const term=$("findAll")?.value.trim(),box=$("matches"),session=data.current,stamp=data.memory?.stamp;
  if(!box||!term||!session||!stamp)return;
  const ticket=++findSeq;
  hits=[];
  box.innerHTML="<p>正在查找本会话…</p>";
  try{
    const resp=await post({action:"related",query:term,session,stamp});
    if(ticket!==findSeq)return;
    if(resp.status===409){box.innerHTML="<p>会话已更新，请刷新再查。</p>";return;}
    if(!resp.ok)throw Error();
    const json=await resp.json();
    if(ticket!==findSeq||$("findAll")?.value.trim()!==term||data.memory?.stamp!==stamp)return;
    if(json.reason==="archive_limit"){box.innerHTML="<p>会话过长，请改用关键词查找。</p>";return;}
    for(const seq of json.turns){
      const rows=data.rows.filter(r=>r.seq===seq);
      if(!rows.length)continue;
      const state=rows.find(r=>r.replaced_by||r.paused_by||r.closed_by_user)||rows[0];
      hits.push({session,seq,body:rows.map(r=>r.body).join(" "),status:label(state)});
    }
    box.innerHTML=(hits.length?`<p>当前会话 · 相关线索，请核对原话及后续变更</p>`+
      hits.map((h,i)=>`<button class="hit" data-do="hit:${i}"><small>#${h.seq} · ${esc(h.status)}</small><span>${esc(h.body.slice(0,210))}${h.body.length>210?"…":""}</span></button>`).join(""):
      "<p>当前会话里没有找到相关原话。</p>")+button("findLiteral","返回项目关键词搜索","ArrowRight","quick topicLink");
    $("findAll").focus({preventScroll:true});
  }catch{if(ticket===findSeq)box.textContent="查找失败，请刷新后再试。";}
}
async function visitHit(i){
  const h=hits[i];
  $("dialog").close();
  if(h.session!==data.current)await load("view",h.session);
  if(h.session!==data.current)return toast("会话已变化，请重新搜索");
  navigate("list");filter="source";query=String(h.seq);render();
}
function guides(action){
  const pack=["deepseek","doubao","workbuddy"].includes(data.agent);
  const setup=`python -m pip install .\nconstraint-relay ${pack?"prepare":"install"} --agent ${data.agent} --project .`;
  const steps={
    deepseek:"选择 DeepSeek Harness，生成本地插件。在所选目录运行配置助手给出的 dsh web --patch 命令。插件内含本机路径，请保留在本机。",
    doubao:"选择豆包后准备个人插件。豆包 PC 端的 dbx 上传会把插件代码发送到平台。请先审阅，只上传 plugin/ 子目录，父目录留在本机。切换到相同的工作目录，提交新消息后回到这里查看。",
    workbuddy:"桌面版选择「生成桌面技能」，到 WorkBuddy 的「技能 → 上传技能」导入 ZIP。它按需读写指定的交接内容。使用 WorkBuddy Code CLI 时可另行启用项目钩子，本面板展示 CLI 记录。"
  };
  if(action==="setup") modal("接入我的项目",`
    <h3>打开配置助手</h3><p>Windows 解压后打开 ConstraintRelay.exe，源码版可运行 Launch.cmd。macOS 或 Linux 在项目包中运行 bash Launch.command。</p>
    <p>${steps[data.agent]||"选择项目文件夹和使用的助手，核对配置文件路径，再启用项目钩子。已启用 Codex 原生插件时请勿重复接入。"}</p>
    <h3>喜欢命令行？</h3><p>在源码目录执行第一行，再到目标项目执行第二行。${pack?"生成后按输出说明在宿主里加载。":""}</p><pre>${esc(setup)}</pre>
    ${data.agent==="workbuddy"?"<p>WorkBuddy Code CLI 自动交接</p><pre>constraint-relay install --agent workbuddy --project .</pre>":""}
    <p>请在宿主内核对授权。启用记录后，新的输入会保存在本机，脱敏可能不完整。${manualResume()?"复制后请在发送前核对敏感信息。":"交接片段会交给宿主使用的模型。"}</p>`);
  if(action==="settings") modal("面板设置",`
    <h3>外观</h3><div class="appearance">${button("theme","切换浅色 / 深色","Sun","border")}
    ${button("cover",document.documentElement.dataset.cover==="off"?"显示封面插画":"隐藏封面插画","PanelsTopLeft","border")}</div>
    <h3>工作区</h3><p>${esc(data.project)} · ${data.demo?"隔离演示，关闭服务后清除":data.memory?.editable?"仅交接偏好可编辑":"真实项目，仅查看"} · 面板默认预算 ${data.defaultBudget} B</p>
    ${current()?`<div class="appearance">${memoryLink()}${!data.demo?button("connection","连接 Agent","Cable","memoryLink",'aria-haspopup="dialog"'):""}</div>`:""}
    ${current()?`<h3>会话 ID</h3><pre>${esc(data.current)}</pre>${button("copyId","复制会话 ID","Copy","border")}`:""}<p>面板仅读取本机数据，不向外部请求资源。${data.demo?"重置只会清除当前示例会话里新加入的消息。":"可通过命令行的 forget 操作移除指定会话。"}</p>
    ${data.demo?button("confirmReset","重置当前示例","RotateCcw","border")+" "+button("confirmStop","关闭演示服务","X","border"):""}`);
  if(action==="help") modal("使用指南",`<h3>压缩后仍能接着做</h3>
    <p>插件在本地记录用户提出的目标、限制与修订。${manualResume()?"豆包 PC 个人插件只记录输入。需要时点「复制交接」粘贴给豆包，或导出 Markdown 后交给技能接续。":"压缩或恢复会话时，插件会尝试交回经过筛选的原话。"}</p>
    <h3>怎样查看交接？</h3><p>在总览中点开${manualResume()?"「可交接的原话」或「交接文本」":"「带入的原话」「交接变化」或「交接轨迹」"}，也可以展开全部。在当前标签页内，每段会话会记住你的选择。点击原话查看来源，在记忆清单中查看失效项。按 / 搜索当前会话，按 Ctrl K 或 ⌘ K 搜索同一项目与助手的其他会话。交接预览使用当前会话重建，不包含未知轮次的临时指令。插件无法确认代码是否完成或测试是否通过。</p>
    ${data.agent==="gemini"?"<p>Gemini CLI 压缩后会在下一次用户输入时尝试交接。</p>":""}
    ${data.agent==="deepseek"?"<p>DeepSeek Harness 会在恢复或压缩成功后的下一次可处理步骤尝试交接。分支会话不会触发新交接，但可能从父会话继承已有的原话。</p>":""}
    ${data.demo?`<h3>试一试</h3><p>点击「模拟输入」，添加一条新约束，再点击「${manualResume()?"复制交接":"模拟压缩"}」。此处只模拟钩子，不会调用模型或改动你的项目。</p>`:""}
    ${button("setup","查看接入步骤","PlugZap","primary")}`);
  if(action==="previewHelp") modal("交接预览",manualResume()?"<p>这里只生成文本。点「复制交接」后，核对内容再粘贴到豆包。需要挑选原话时用「导出交接」。</p>":`<p>将下一次交接预览与上次记录对比。减号表示没有带入，点击原话查看原因。点击代码图标可查看实际生成的文本。复制按钮始终复制原文。</p>
    <p>用量按 UTF-8 字节计算。预览没有活动轮次信息，会排除仅限单轮的规则。打开面板不会触发交接。</p>`);
  if(action==="chartHelp") modal("回看一次交接",`<p>点选一次压缩或恢复，查看当时带入的原话。使用左右键切换，按 Esc 回到当前预览。</p>
    <p>每个点代表一段原话。实线表示连续带入，虚线表示新加入或不再带入。悬停原话可高亮对应轨迹，点击曲线可以查看原话。首次交接前，起点按来源轮次排列。颜色使用今天的分类，曲线只用于区分路线。</p>
    <p>每次展示最多四个节点、十六段来源。仅有统计的旧记录不会补画。轨迹记录插件生成的内容，无法确认模型是否采纳。</p>`);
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
    case "page":if(!current()){guides("setup");break;}navigate(v);animatePage();break;
    case "audit":if(current())openAudit();else guides("setup");break;
    case "sampleAudit":auditNow(true);break;
    case "auditNow":auditNow();break;
    case "copyRepair":{
      const repair=$("repair");
      if(!await currentForExport(data)||!repair?.isConnected){node.textContent="请刷新后重新核对";break;}
      try{await navigator.clipboard.writeText(repair.value);node.textContent="已复制";}
      catch{if(repair.isConnected){repair.select();node.textContent="请手动复制";}}break;
    }
    case "compose":openComposer();break;
    case "findAll":projectSearch();break;
    case "findTopic":await findTopic();break;
    case "findLiteral":$("findAll").focus();await findAll($("findAll").value.trim());break;
    case "hit":await visitHit(Number(v));break;
    case "ratedSession":
    case "session":{
      const session=data.sessions[v].id;
      $("dialog").close();setDrawer(false);
      if(session===data.current){navigate("overview");break;}
      filter="all";query="";page="overview";raw=false;shown=80;
      await load("view",session); window.scrollTo(0,0);
      if(a==="ratedSession"&&session===data.current)feedbackList();
      break;
    }
    case "sessionMenu":
      modal("切换会话",`<label class="search">${icon("Search")}<input id="sessionSearch" placeholder="搜索会话或 ID" type="search"></label><div id="sessionOptions"></div>`);
      menuList();break;
    case "menu":
      if(narrowScreen.matches)setDrawer(!drawerOpen());
      else{document.body.classList.toggle("collapsed");syncMenu();}
      break;
    case "refresh": await load("view",data.current);break;
    case "preferences":preferences();break;
    case "feedback":feedbackList();break;
    case "withdrawVote":await saveMemory(node,"withdrawVote",Number(v));break;
    case "compareMemory":await compareMemory(node);break;
    case "connection":connection();break;
    case "copyConnection":await copyConnection(node);break;
    case "rate":await saveMemory(node,"rate",v);break;
    case "memoryMode":await saveMemory(node,"mode",v);break;
    case "memoryAssist":await saveMemory(node,"assist",v);break;
    case "memoryQuotes":await saveMemory(node,"quotes",v);break;
    case "confirmMemoryReset":confirmMemoryReset();break;
    case "resetMemory":await saveMemory(node,"reset");break;
    case "refreshMemory":$("dialog").close();await load("view",data.current);break;
    case "filter":updateResults(v);break;
    case "search":navigate("list"); $("query").focus();break;
    case "row":
      if(page==="list"&&node.closest("#results")&&matchMedia("(min-width: 741px)").matches)updateReader(Number(v));
      else describe(data.rows[v]);
      break;
    case "visit":$("dialog").close();selectTime(Number(v),true);break;
    case "older":shown+=80;$("archiveRows").innerHTML=archiveRows();break;
    case "fold":toggleOverview(v);break;
    case "expand":expandChart();break;
    case "record":case "time":selectTime(Number(v),e.detail===0);break;
    case "compare":compareRecord(Number(v));break;
    case "seeType":navigate("list");filter=v;render();break;
    case "type":
      if(v==="missing"){navigate("list");filter=v;render();break;}
      if(!$("results"))toggleOverview("memory");
      updateResults(filter===v?"all":v);
      if(!matchMedia("(min-width:741px)").matches||inlinePanel()){
        document.querySelector(".memories .filters .picked")?.focus({preventScroll:true});
        document.querySelector(".memories").scrollIntoView({block:"start"});
      }
      break;
    case "scope":showScope();break;
    case "openBudget":openBudget();break;
    case "budget":$("range").value=v;$("val").textContent=v;break;
    case "more":{
      const n=$("results").querySelectorAll(".excerpt").length;
      shown+=80;updateResults(filter,false);
      if(e.detail===0)$("results").querySelectorAll(".excerpt")[n]?.focus();
      break;
    }
    case "raw":raw=!raw;document.querySelector(".preview").outerHTML=preview();break;
    case "copyId":await copy(data.current,false);break;
    case "quickCopy":$("dialog").close();if(!data.brief)toast("没有可复制的原话");else await copy(data.brief);break;
    case "copy":await copy(data.brief);break;
    case "copyRow":await copy(data.rows[v].body);break;
    case "theme":
      document.documentElement.dataset.theme=document.documentElement.dataset.theme==="dark"?"light":"dark";
      localStorage.setItem("relayTheme",document.documentElement.dataset.theme);frame();break;
    case "cover":{
      const root=document.documentElement;
      root.dataset.cover=root.dataset.cover==="on"?"off":"on";
      localStorage.setItem("relayCover",root.dataset.cover);
      node.innerHTML=icon("PanelsTopLeft")+(root.dataset.cover==="on"?"隐藏封面插画":"显示封面插画");
      break;
    }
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
  if(e.detail===0&&(a==="page"||a==="session")&&!$("dialog").open)$("pageTitle")?.focus({preventScroll:true});
});
document.addEventListener("input",e=>{
  if(e.target.id==="checkpoints"||e.target.id==="connectionFormat"){
    explainConnection();
    $("dialog").querySelector(".manualConfig").replaceChildren();
    $("dialog").querySelector('[role="status"]').textContent="";
  }
  if(e.target.id==="summary"){
    delete e.target.dataset.sample;
    $("auditResult").replaceChildren();
  }
  if(e.target.id==="findAll"){
    const term=e.target.value.trim();
    findSeq++;hits=[];clearTimeout(findTimer);
    $("matches").innerHTML=term?'<p>正在搜索…</p>':quickChoices();
    if(term)findTimer=setTimeout(()=>findAll(term),150);
  }
  if(e.target.id==="range")$("val").textContent=e.target.value;
  if(e.target.id==="query"){
    query=e.target.value.trim();
    if(filter==="source"&&!/^\d+$/.test(query)){
      filter="all";document.querySelector('[data-do="filter:source"]')?.remove();
    }
    updateResults();
  }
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
  if(drawerOpen()&&e.key==="Tab"&&!$("dialog").open){
    const buttons=$("rail").querySelectorAll("button:enabled");
    const first=buttons[0],last=buttons[buttons.length-1];
    if(e.target===(e.shiftKey?first:last)||!$("rail").contains(e.target)){
      e.preventDefault();
      (e.shiftKey?last:first).focus();
    }
    return;
  }
  if($("dialog").open && $("findAll") && !e.isComposing && ["ArrowDown","ArrowUp","Enter"].includes(e.key)){
    const choices=[...$("matches").querySelectorAll("button")];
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
  if(e.key==="Escape"&&!$("dialog").open){
    if(drawerOpen())setDrawer(false);
    else if(past()&&!e.defaultPrevented)selectTime(data.history.length,true);
  }
});
setInterval(()=>{
  if(data && !past() && !data.demo && !busy && !document.hidden && !$("dialog").open && document.activeElement!==$("query"))
    load("view",data.current||"","",null,true);
},10000);
// Deliberately manual. Summary text stays in this dialog and never goes to /api.
function openAudit(){
  const records=data.history;
  const selected=past()?atReceipt:Number($("endRecord")?.value);
  const options=records.map((r,i)=>{
    const repeated=records[i-1]?.turn===r.turn||records[i+1]?.turn===r.turn;
    const name=`第 ${r.turn} 轮 · ${kinds[r.event]||"交接"}${repeated?" ("+(i+1)+")":""}`;
    return `<option value="${i}" ${selected===i?"selected":""}>${esc(name)}</option>`;
  }).reverse().join("");
  modal("核对压缩摘要",`<section class="audit">
    ${options?`<div class="auditScope"><label for="auditScope">核对范围</label>
      <select id="auditScope" aria-describedby="auditHint"><option value="latest">最新要求</option>${options}</select></div>`:""}
    <p><span id="auditHint" role="status"></span>摘要只在浏览器内处理，关闭即清空。</p>
    <textarea id="summary" placeholder="在此粘贴摘要，支持分行和项目符号" aria-label="待核对摘要" aria-describedby="auditHint" maxlength="200000" autocomplete="off" spellcheck="false"></textarea>
    <div class="actions">${data.demo&&data.current==="example-1"?button("sampleAudit","填入有遗漏的示例","FileText","border"):""}${button("auditNow","核对原话","ScanLine","primary")}</div>
    <div id="auditResult" aria-live="polite"></div>
  </section>`);
  $("auditScope")?.addEventListener("change",auditScopeChanged);
  auditScopeChanged();
}
function auditReference(){
  const value=$("auditScope")?.value??"latest";
  return value==="latest"?null:auditReceipt(data.rows,data.history[value]);
}
function auditSample(receipt){
  return ["帮我把这个项目的 README 写一下。","中文英文各一版吧。","交付格式使用 PDF。",
    "所有示例必须可以离线运行。","不要在示例中暴露真实密钥。"]
    .filter(body=>!receipt||receipt.quotes?.some(q=>q.body===body)).join("");
}
function auditScopeChanged(){
  const receipt=auditReference();
  $("auditResult").replaceChildren();
  $("auditHint").textContent=receipt?.error||(receipt?
    `只比对当时带入的 ${receipt.quotes.length} 条原话，历史记录不代表当前要求。`:
    "逐句核对本会话的约束、变更和暂停项。");
  document.querySelector('.audit [data-do="auditNow"]').disabled=!!receipt?.error;
  if(receipt?.error)$("auditScope").focus();
  const sample=document.querySelector('.audit [data-do="sampleAudit"]');
  if(sample){
    const example=auditSample(receipt);
    sample.disabled=!example;
    // Adapt only untouched demo text. Never replace a user's paste on a scope change.
    if($("summary").dataset.sample)$("summary").value=example;
  }
}
function auditNow(sample=false){
  const receipt=auditReference();
  const output=$("auditResult");
  if(receipt?.error){output.textContent=receipt.error;return;}
  const input=$("summary");
  if(sample){
    input.value=auditSample(receipt);
    input.dataset.sample="true";
  }
  const text=input.value.trim();
  if(!text){output.textContent="请先粘贴一段摘要。";return;}
  const {missing,stale,matched,repair,error}=receipt?receipt.check(text):auditSummary(data.rows,text);
  if(error){output.textContent=error;return;}
  const group=(label,rows,style)=>rows.length?`<section class="auditGroup ${style}"><h3>${label} · ${rows.length}</h3>${rows.slice(0,12).map(r=>
     `<div><small>#${r.seq}</small><span>${esc(r.body)}${r.replaced_by?` <small>→ 第 ${r.replaced_by} 轮更新</small>`:""}</span></div>`).join("")}
     ${rows.length>12?"<small>只展示前 12 条</small>":""}</section>`:"";
  const matches=matched.length?`<details><summary>查看已匹配的原句</summary>${group("已匹配",matched,"matched")}</details>`:"";
  if(receipt){
    output.innerHTML=`<p>当时带入 ${receipt.quotes.length} 条，匹配 ${matched.length} 条。${missing.length?"未匹配的原话可能经过改写。":""}</p>
      ${group("未找到原句",missing,"absent")}${matches}`;
    return;
  }
  output.innerHTML=`<p>匹配 ${matched.length} 条关键原话。未匹配可能只是改写，命中旧句也可能是在解释变更。</p>
    ${group("仍出现在摘要中的旧句",stale,"older")}${group("未找到原句",missing,"absent")}
    ${repair?`<div class="patchHead"><h3>给助手的核对提示</h3>${button("copyRepair","复制提示","Copy","border")}</div>
    <textarea id="repair" autocomplete="off" aria-label="核对提示"></textarea>`:"<p>检查范围内未发现需要补充的原话。</p>"}
    ${matches}`;
  if(repair)$("repair").value=repair;
}
function animatePage(){
  if(matchMedia("(prefers-reduced-motion: reduce)").matches)return;
  const wires=$("main").querySelector(".wires");
  if(wires)wires.animate([{clipPath:"inset(0 98% 0 0)"},{clipPath:"inset(0)"}],{duration:320,easing:"cubic-bezier(.18,.75,.25,1)"});
  const blocks=[...$("main").children];
  blocks.forEach((block,i)=>block.animate([{opacity:.3,transform:"translateY(5px)"},{opacity:1,transform:"translateY(0)"}],
      {duration:165,delay:i*12,easing:"cubic-bezier(.2,.7,.2,1)",fill:"backwards"}));
}
function quietReview(){
  const high=data.rows.filter(r=>r.state==="active"&&(
    r.conflict_with_turn||(r.hard_stop&&!r.included&&data.budget===data.defaultBudget)));
  const notice=high.length?`<button class="auditLink notice" data-do="page:review">${icon("AlertCircle",15)}${high.some(r=>r.conflict_with_turn)?"操作要求有冲突":"禁令未带入"}${icon("ChevronRight",13)}</button>`:"";
  return notice+recallLink()+memoryLink();
}
document.addEventListener("close",e=>{
  if(e.target!==$("dialog")||e.target.open)return;
  if($("findAll")){clearTimeout(findTimer);findSeq++;hits=[];}
  e.target.replaceChildren();
},true);
document.addEventListener("DOMContentLoaded",()=>load());
