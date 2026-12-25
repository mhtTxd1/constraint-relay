"use strict";
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[ch]);
const icon = (name, size=17) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]}</svg>`;
const brand = `<svg viewBox="0 0 36 36" width="32" height="32" aria-hidden="true"><path fill="#5149e8" d="M2 18 11 3h12L14 18l9 15H11Z"/><path fill="#8578ff" d="M16 18 25 3h8l-9 15 9 15h-8Z"/><path fill="#3730bc" d="m2 18 9 15h12l-9-15Z"/><path fill="#5d50f5" d="m16 18 9 15h8l-9-15Z"/></svg>`;
const types = {goal:["任务目标","Target"], rule:["约束条件","ShieldCheck"], change:["要求变更","ArrowRightLeft"],note:["对话备注","TextQuote"]};
const pages = {overview:["会话总览","LayoutDashboard"], list:["记忆清单","Layers"], history:["交接记录","History"]};
const kinds = {compact:"压缩交接", resume:"恢复会话", SessionStart:"历史交接"};
let data, page="overview", filter="all", query="", raw=false, busy=false, toastId;
const key = location.hash.slice(1) || sessionStorage.getItem("relayKey") || "";
if (location.hash) {
  sessionStorage.setItem("relayKey",key);
  history.replaceState(null,"","/");
}
document.documentElement.dataset.theme=localStorage.getItem("relayTheme") || "light";
const button = (action, name, symbol, css="", attrs="") => `<button type="button" class="${css}" data-do="${action}" ${attrs}>${symbol?icon(symbol):""}${esc(name)}</button>`;
const tool = (action, name, symbol, extra="") => button(action,"",symbol,"tool "+extra,`title="${name}" aria-label="${name}"`);
const current = () => data.sessions.find(s=>s.id===data.current);
const active = () => data.rows.filter(r=>r.state==="active");
const formatTime = t => new Date(t*1000).toLocaleString("zh-CN",{hour12:false,month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit"});
const label = r => r.replaced_by ? `已被第 ${r.replaced_by} 轮替代` : r.state==="expired" ? "临时要求已过期" : r.paused_by ? "暂缓" : r.included ? "预览已包含" : "超出预算";
function toast(text) {
  $("toast").textContent=text;
  $("toast").classList.add("on");
  clearTimeout(toastId);
  toastId=setTimeout(()=>$("toast").classList.remove("on"),2800);
}
async function load(action="view", session="", prompt="") {
  if(busy) return;
  busy=true;
  try {
    const response = await fetch("/api",{method:"POST",headers:{"Content-Type":"application/json","X-Relay":key},body:JSON.stringify({action,session,prompt})});
    if(!response.ok) throw Error(response.status===403 ? "请从终端重新打开带有访问密钥的本地链接。" : "无法读取会话，请刷新后重试。");
    const result=await response.json();
    if(result.stopped){
      $("dialog").close();
      document.body.innerHTML='<div class="empty big"><h1>演示服务已关闭</h1><p>重新运行 Launch-Demo.cmd 或 dashboard --demo 即可再次体验。</p></div>';
      return;
    }
    data=result;
    render();
    if(action!=="view") toast(action==="compact" ? "已模拟压缩，交接记录已更新" : action==="input" ? "已加入一轮用户输入" : "已恢复初始示例");
  } catch(error) {
    if(!data) $("main").innerHTML=`<h1>无法连接到本地面板</h1><p>${esc(error.message)}</p>`;
    else toast(error.message);
  } finally { busy=false; }
}

function frame(){
  $("rail").innerHTML=`
    <div class="brand">${brand}<b>Constraint Relay</b></div>
    <button class="project" data-do="sessionMenu">
      <span class="projectLogo">${icon("Box",20)}</span>
      <span class="truncate"><strong>${esc(data.project)}</strong><small>${data.agent==="codex"?"Codex":"Claude Code"} · ${data.demo?"示例项目":"本地项目"}</small></span>${icon("ChevronsUpDown",15)}
    </button>
    <nav>${Object.entries(pages).map(([id,[name,s]])=>button("page:"+id,name,s,id===page?"selected":"")).join("")}</nav>
    <section class="recent"><div class="caps">最近会话${tool("sessionMenu","搜索会话","Search")}</div>
      <div class="sessions">${data.sessions.map((s,i)=>`<button data-do="session:${i}" class="${s===current()?"chosen":""}">${icon("MessageSquare",16)}<span class="truncate">${esc(s.name)}</span></button>`).join("") || '<span class="muted">暂时没有会话</span>'}</div>
    </section>
    <footer>${data.demo?button("setup","接入我的项目","PlugZap","connect"):""}
      ${button("help","使用指南","BookOpen")}${button("settings","面板设置","Settings")}
      <div class="local">${icon("HardDrive",15)} 仅本地存储<span>v0.2.0</span></div>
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
  const title = page==="overview"? current().name : pages[page][0];
  $("main").innerHTML=`<div class="heading"><div class="headingText">
    <h1>${esc(title)}</h1>
    <div class="meta">${icon("SquareTerminal",16)}${data.agent==="codex"?"Codex":"Claude Code"}<s></s>${data.turns} 轮对话<s></s>${data.history.filter(e=>e.event==="compact").length} 次压缩<s></s>${active().length} 条记忆</div></div>
    <div class="actions">${data.demo?button("input","模拟输入","Plus","border")+button("compact","模拟压缩","ChevronsDownUp","primary"):button("copy","复制交接内容","Copy","primary")}</div></div>`+
    (page==="overview"?chart()+`<div class="columns">${memory()}${preview()}</div>`:page==="list"?memory():historyPage());
}

// Each band is a category. It begins when that category first occurs and
// narrows at real compact checkpoints. Vertical positions are illustrative.
function chart(){
  const events=data.history.map((h,i)=>({...h,i})).filter(h=>h.event==="compact");
  const end=Math.max(2,data.turns), at=t=>(t-1)/(end-1)*100;
  const points=[];
  for(const e of events.slice().reverse()){
    if(at(e.turn)<9||at(e.turn)>91||points.some(p=>Math.abs(at(e.turn)-at(p.turn))<15))continue;
    points.unshift(e);
  }
  const present=Object.keys(types).filter(k=>data.rows.some(r=>r.category===k));
  const series=present.map((k,j)=>{
    const color={goal:"#4165fb",rule:"#9861f9",change:"#14b8bb",note:"#dc8b3d"}[k];
    const first=at(data.rows.find(r=>r.category===k).seq);
    const start=Math.min(970,first*10);
    const nodes=[start,...points.map(p=>at(p.turn)*10).filter(x=>x>start+9),1000];
    let lines="";
    for(let f=0;f<18;f++){
      const offset=(f/17-.5);
      const y=(i)=>i===0? 55+[0,19,-18,-26][j]+offset*6:
           i===nodes.length-1? 55+[-25,12,31,-8][j]+offset*17 : 55+(j-1)*3+offset*6;
      let path=`M${start} ${y(0)}`;
      for(let i=1;i<nodes.length;i++){
        const a=nodes[i-1], b=nodes[i], w=b-a, sign=((i+j)%2)?-1:1;
        const amp=(j===2?12:34)+offset*(j===2?23:32);
        const h=Math.min(1,w/168);
        const mid=55+sign*amp*h;
        const bend=offset*26;
        path+=` C${a+w*.16} ${y(i-1)} ${a+w*.22} ${mid+bend*h} ${a+w*.50} ${mid}
          S${a+w*.80} ${y(i)} ${b} ${y(i)}`;
      }
      lines+=`<path d="${path}" stroke="${color}" stroke-width="${f===0||f===17?1.25:0.85}" opacity="${f===0||f===17?.76:.46}"/>`;
    }
    return lines;
  }).join("");
  return `<section class="card chart">
   <div class="cardhead"><h2>${icon("Activity",19)}上下文轨迹</h2>${tool("chartHelp","轨迹图说明","CircleHelp","tiny")}
    <div class="spacer"></div><div class="legend">${present.map(k=>`<span class="${k}"><i></i>${types[k][0]}</span>`).join("")}</div></div>
   <div class="plot">
    <svg class="flow" viewBox="0 0 1000 110" preserveAspectRatio="none" fill="none" aria-hidden="true">${series}</svg>
    ${points.map(p=>`<button class="checkpoint" style="left:${at(p.turn)}%" data-do="record:${p.i}" aria-label="第 ${p.turn} 轮压缩详情">
      <small>压缩 ${events.indexOf(p)+1}</small><span>${icon("ChevronsDownUp",16)}</span>
      <b>第 ${p.turn} 轮</b></button>`).join("")}
    <div class="axis first">第 1 轮</div><div class="axis last">当前${data.turns>1?" · 第 "+data.turns+" 轮":""}</div>
   </div></section>`;
}

function memory(){
  const list=page==="list";
  const filters={all:"全部",goal:"目标",rule:"约束",change:"变更"};
  if(data.rows.some(r=>r.category==="note"))filters.note="备注";
  if(list)filters.retired="已失效";
  return `<section class="card memories">
    <div class="cardhead"><h2>${icon("Layers",18)}核心记忆</h2><span class="counter">${active().length}</span><div class="spacer"></div>${list?"":button("page:list","查看全部", "ArrowUpRight","link")}</div>
    <div class="filters">${Object.entries(filters).map(([k,v])=>button("filter:"+k,v,null,k===filter?"picked":"")).join("")}
    <div class="spacer"></div>${list?"":tool("search","搜索记忆","Search")}</div>
    ${list?`<label class="search">${icon("Search")}<input id="query" type="search" placeholder="搜索内容或来源轮次" value="${esc(query)}"></label>`:""}
    <div id="results">${results()}</div>
  </section>`;
}
function results(){
  let rows=data.rows.filter(r=>(filter==="retired"?r.state!=="active":r.state==="active"&&(filter==="all"||r.category===filter))
    &&(!query||r.body.toLowerCase().includes(query.toLowerCase())||String(r.seq)===query));
  if(!rows.length)return `<div class="empty">${icon("Inbox",26)}没有匹配的记忆</div>`;
  const all=page==="list";
  return rows.slice(0,all?rows.length:8).map(r=>`<button class="row ${r.category}" data-do="row:${data.rows.indexOf(r)}">
    <span class="badge">${icon(types[r.category][1],15)}${({goal:"目标",rule:"约束",change:"变更",note:"备注"})[r.category]}</span>
    <span class="bodyText ${all?"":"truncate"}">${esc(r.body)}</span>
    ${r.paused_by||!r.included?`<small class="flag">${label(r)}</small>`:""}
    <small class="seq">#${String(r.seq).padStart(2,"0")}</small>${icon("ChevronRight",15)}</button>`).join("")
    +(rows.length>8&&!all?button("page:list",`另有 ${rows.length-8} 条记忆`,"ArrowRight","link more"):"");
}
function preview(){
  const rows=active().filter(r=>r.included);
  const groups=["rule","goal","change","note"].map(k=>{
    const items=rows.filter(r=>r.category===k);
    return !items.length?"":`<div class="group ${k}"><h3>${types[k][0]}</h3><ul>${items.map(r=>`<li>${r.paused_by?"[暂缓] ":""}${esc(r.body)}</li>`).join("")}</ul></div>`;
  }).join("");
  return `<section class="card preview">
    <div class="cardhead"><h2>${icon("FileText",18)}交接预览</h2>${tool("previewHelp","预览说明","CircleHelp","tiny")}
      <div class="spacer"></div>${tool("raw",raw?"查看易读版":"查看原文",raw?"AlignLeft":"Code2",raw?"pressed":"")}${tool("copy","复制交接原文","Copy")}</div>
    <div class="capacity"><span>上下文用量</span><b>${data.size.toLocaleString("en-US")} <small>/ ${data.budget.toLocaleString("en-US")} B</small></b>
      <div><span style="width:${100*data.size/data.budget}%"></span></div></div>
    ${data.coverage.omitted?`<p class="warning">${data.coverage.omitted} 个片段超出预算，详见记忆清单。</p>`:""}
    <div class="readout">${raw?`<pre>${esc(data.brief)}</pre>`:groups||'<div class="empty">暂无可交接的内容</div>'}</div>
  </section>`;
}
function historyPage(){
  return `<section class="card"><div class="cardhead"><h2>${icon("History",18)}已生成的交接</h2><span class="counter">${data.history.length}</span></div>
  <p class="caption">记录钩子生成的内容统计，不代表模型已采纳。</p>${data.history.map((r,i)=>`<button class="row historyRow" data-do="record:${i}">
    ${icon("FileText")}<strong>${kinds[r.event]}</strong><span>第 ${r.turn} 轮</span><span>${r.selected} 个片段</span><div class="spacer"></div><small>${formatTime(r.time)}</small><b>${r.size} B</b>${icon("ChevronRight")}</button>`).reverse().join("")||'<div class="empty">暂时没有交接记录</div>'}</section>`;
}

function modal(title,body){
  $("dialog").innerHTML=`<div class="cardhead"><h2>${esc(title)}</h2><div class="spacer"></div>${tool("close","关闭","X")}</div><div class="dialogBody">${body}</div>`;
  if(!$("dialog").open)$("dialog").showModal();
  $("dialog").querySelector("input,textarea")?.focus();
}
function navigate(target){
  page=target; filter="all";query="";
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
    ${item.replaced_by?`<h3>第 ${item.replaced_by} 轮的更新</h3>${data.rows.filter(r=>r.seq===item.replaced_by).map(r=>`<blockquote>${esc(r.body)}</blockquote>`).join("")}`:""}
    ${button("copyRow:"+data.rows.indexOf(item),"复制原句","Copy","border")}`);
}
function describeRecord(r){
  modal(kinds[r.event],`<p>${formatTime(r.time)} · 第 ${r.turn} 轮</p><blockquote>生成 ${r.size} 字节的交接内容，选入 ${r.selected} 个片段，因预算省略 ${r.omitted} 个。</blockquote>
   <p>${data.demo?"示例使用与真实钩子相同的恢复算法，没有向模型发起请求。":"此记录只表明插件生成了交接内容，无法判断模型是否遵循。"}</p>${button("page:history","查看所有交接","History","border")}`);
}
function guides(action){
  const setup=`python -m pip install .\nconstraint-relay install --agent ${data.agent} --project .`;
  if(action==="setup") modal("接入我的项目",`
    <h3>1 · 安装插件</h3><p>在 Constraint Relay 仓库目录运行，需 Python 3.10 或更高版本。</p>
    <pre>python -m pip install .</pre>
    <h3>2 · 在目标项目中启用</h3><p>切换到要使用的项目目录后运行以下命令。若已启用原生插件，请勿重复安装。</p>
    <pre>${setup.split("\n")[1]}</pre>
    <h3>3 · 审阅钩子</h3><p>在宿主的 /hooks 中确认信任，再从目标目录启动只读面板。</p><pre>constraint-relay dashboard --agent ${data.agent}</pre>
    <p>启用后会在本机保存脱敏后的新输入，敏感内容可能无法完全识别。恢复内容会发给宿主使用的模型。</p>`);
  if(action==="settings") modal("面板设置",`
    <h3>外观</h3>${button("theme","切换浅色 / 深色","Sun","border")}
    <h3>工作区</h3><p>${esc(data.project)} · ${data.demo?"隔离演示，关闭服务后清除":"真实项目，仅查看"} · 交接上限 ${data.budget} B</p>
    ${current()?`<h3>会话 ID</h3><pre>${esc(data.current)}</pre>${button("copyId","复制会话 ID","Copy","border")}`:""}<p>面板仅读取本机数据，不向外部请求资源。${data.demo?"重置只会清除当前示例会话里新加入的消息。":"可通过命令行的 forget 操作移除指定会话。"}</p>
    ${data.demo?button("confirmReset","重置当前示例","RotateCcw","border")+" "+button("confirmStop","关闭演示服务","X","border"):""}`);
  if(action==="help") modal("使用指南",`<h3>压缩后仍能接着做</h3>
    <p>插件在本地记录用户提出的目标、限制与修订。当宿主压缩或恢复会话时，它会自动交回经过筛选的原话。普通对话无需额外操作。</p>
    <h3>哪些内容会被带回？</h3><p>点击记忆查看来源，在记忆清单中查看失效项。交接预览使用当前会话重建，不包含未知轮次的临时指令。插件无法确认代码是否完成或测试是否通过。</p>
    ${data.demo?`<h3>试一试</h3><p>点击「模拟输入」，添加一条新约束，再点击「模拟压缩」。此处只模拟钩子，不会调用模型或改动你的项目。</p>`:""}
    ${button("setup","查看接入步骤","PlugZap","primary")}`);
  if(action==="previewHelp") modal("交接预览",`<p>这里展示下一次恢复时可使用的内容，按类别整理。点击代码图标可查看实际生成的文本。复制按钮始终复制原文。</p>
    <p>用量按 UTF-8 字节计算。预览没有活动轮次信息，会排除仅限单轮的规则。打开面板不会触发交接。</p>`);
  if(action==="chartHelp") modal("如何读这张图",`<p>每种颜色代表一类信息，线条从该类别首次出现的轮次开始。交汇点对应已记录的压缩，可点击查看详情。</p>
    <p>曲线的高度和粗细只作示意，不代表记忆数量或准确率。相邻或边缘的标记会合并或隐藏，完整事件请查看交接记录。</p>`);
}
document.addEventListener("click", async e=>{
  if(e.target===$("dialog")){
    const b=e.target.getBoundingClientRect();
    if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)$("dialog").close();
  }
  const node=e.target.closest("[data-do]");
  if(!node||busy||!data)return;
  const [a,v]=node.dataset.do.split(":");
  switch(a){
    case "page":navigate(v);break;
    case "session":
      $("dialog").close();document.body.classList.remove("opened");
      filter="all";query="";page="overview";raw=false;
      await load("view",data.sessions[v].id); window.scrollTo(0,0); break;
    case "sessionMenu":
      modal("切换会话",`<label class="search">${icon("Search")}<input id="sessionSearch" placeholder="搜索会话" type="search"></label><div id="sessionOptions"></div>`);
      menuList();break;
    case "menu": document.body.classList.toggle(matchMedia("(max-width: 900px)").matches?"opened":"collapsed"); break;
    case "refresh": await load("view",data.current);break;
    case "filter":filter=v;node.parentElement.querySelectorAll("button").forEach(b=>b.classList.toggle("picked",b===node));$("results").innerHTML=results();break;
    case "search":navigate("list"); $("query").focus();break;
    case "row":describe(data.rows[v]);break;
    case "record":describeRecord(data.history[v]);break;
    case "raw":raw=!raw;document.querySelector(".preview").outerHTML=preview();break;
    case "copyId":await copy(data.current);break;
    case "copy":await copy(data.brief);break;
    case "copyRow":await copy(data.rows[v].body);break;
    case "theme":
      document.documentElement.dataset.theme=document.documentElement.dataset.theme==="dark"?"light":"dark";
      localStorage.setItem("relayTheme",document.documentElement.dataset.theme);frame();break;
    case "close":$("dialog").close();break;
    case "input":
      modal("模拟用户输入",`<form id="write"><textarea name="prompt" maxlength="4096" required aria-label="新的用户消息" placeholder="例如：全程不要修改测试文件。"></textarea>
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
  if(e.target.id==="query"){query=e.target.value.trim();$("results").innerHTML=results();}
  if(e.target.id==="sessionSearch")menuList(e.target.value);
});
document.addEventListener("submit",e=>{
  e.preventDefault();
  const text=e.target.elements.prompt.value.trim();if(!text||busy)return;
  $("dialog").close();query="";filter="all";page="overview"; load("input",data.current,text);
});
document.addEventListener("keydown",e=>{
  if(e.key==="Escape")document.body.classList.remove("opened");
});
load();
