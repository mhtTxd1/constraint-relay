"use strict";

// Old receipts without exact offsets are count-only. Never reconstruct their
// contents with today's selection policy, even if the counts happen to match.
let atReceipt=null;
const past=()=>atReceipt!==null&&page==="overview";
const selectedReceipt=()=>past()?data.history[atReceipt]:null;

function frameWindow(history,live,selected){
  const end=Math.min(history.length,Math.max(3,selected+1));
  const first=Math.max(0,end-3);
  const result=history.slice(first,end+1).map((frame,i)=>({...frame,i:first+i}));
  if(end===history.length)result.push({...live,i:end,live:true});
  return result;
}

function traceLayout(frames,rows,limit=16){
  const rank=["goal","rule","change","note"];
  const keys=[...new Set(frames.flatMap(frame=>frame.indexes||[]))];
  const sample=new Set();
  // One lane per category before filling the others, favoring the latest
  // mentions. Order stays stable between receipts, including after a gap.
  const recent=keys.slice().sort((a,b)=>b-a);
  for(const type of rank){
    const id=recent.find(i=>rows[i].category===type);
    if(id!==undefined)sample.add(id);
  }
  for(const i of recent){if(sample.size>=limit)break;sample.add(i);}
  const ids=[...sample].sort((a,b)=>rank.indexOf(rows[a].category)-rank.indexOf(rows[b].category)||a-b);
  function lanes(indexes,bend=0){
    const visible=ids.filter(id=>indexes.has(id));
    const gaps=new Set(visible.map(id=>rows[id].category)).size-1;
    const space=visible.length-1+gaps*.65;
    const step=Math.min(10,(bend?80:94)/Math.max(1,space));
    const span=step*space;
    let y=60-span/2+bend*Math.min(22,55-span/2);
    const points=new Map();
    for(const [k,id] of visible.entries()){
      if(k&&rows[visible[k-1]].category!==rows[id].category)y+=step*.65;
      points.set(id,+y.toFixed(2));
      y+=step;
    }
    return points;
  }
  const stops=frames.map((frame,i)=>({
    x:frames.length===1?911:89+822*i/(frames.length-1),
    points:lanes(new Set(frame.indexes||[])),known:Array.isArray(frame.indexes)
  }));
  const bends=stops.slice(1).map((right,i)=>lanes(
    new Set([...stops[i].points.keys(),...right.points.keys()]),i%2?1:-1));
  return {keys,ids,stops,bends};
}

// A midpoint shared by two half-curves gives an arriving or departing
// requirement its own lane. The vertical coordinate has no numeric meaning.
function streamPicture(layout){
  const {ids,stops,bends}=layout;
  const traces=ids.map(id=>{
    const color=data.rows[id].category;
    let solid="",entry="",exit="",nodes="";
    const pin=(x,y)=>'<i class="pin '+color+'" data-source="'+id+'" style="left:'+x/10+'%;top:'+y/1.2+'%"></i>';
    stops.forEach(({x,points},i)=>{
      if(!points.has(id))return;
      const y=points.get(id),dir=i%2?1:-1;
      nodes+=pin(x,y);
      const position="M"+x+" "+y;
      if(stops.length===1){
        // The only known selection is the preview. Draw each selected
        // excerpt from its real conversation turn, with no invented receipts.
        const start=70+(data.rows[id].seq-1)*574/Math.max(1,data.turns-1);
        const origin=54+(y-60)*.64;
        nodes+=pin(start,origin);
        solid+=position+"C"+(x-235)+" "+(y+17)+" "+(start+110)+" "+(origin-29)+" "+start+" "+origin;
      }else if(!i)solid+=position+"q-47 11 -92 11";
      if(i===stops.length-1)solid+=position+"q47 "+(dir*11)+" 92 "+(dir*11);
      for(const step of [-1,1]){
        const near=stops[i+step];
        if(!near?.known)continue;
        const d=near.x-x,mid=bends[Math.min(i,i+step)].get(id);
        const tangent=dir*step*Math.min(11,Math.abs(mid-y)*.48+3);
        const part=position+"C"+(x+d*.19)+" "+(y+tangent)+" "+(x+d*.3)+" "+mid+" "+(x+d*.5)+" "+mid;
        if(near.points.has(id))solid+=part;
        else if(step===1)exit+=part;
        else entry+=part;
      }
    });
    const body=(solid?'<path class="light" d="'+solid+'"/><path class="filament" d="'+solid+'"/>':"")+
      (entry?'<path class="branch" d="'+entry+'"/>':"")+(exit?'<path class="branch end" d="'+exit+'"/>':"");
    const hit=solid+entry+exit;
    const target=hit?'<path class="hitPath" data-do="row:'+id+'" d="'+hit+'"/>':"";
    return {path:'<g class="fiber '+color+'" data-source="'+id+'">'+body+target+'</g>',nodes};
  });
  return '<div class="wires" aria-hidden="true"><svg viewBox="0 0 1000 120" preserveAspectRatio="none" fill="none">'+
    traces.map(t=>t.path).join("")+'</svg>'+traces.map(t=>t.nodes).join("")+'</div><div class="traceHint" hidden></div>';
}

let wideChart=false;
let opened=new Set();
const panels={memory:()=>memory(),changes:()=>preview(),trace:()=>timeline()};
const inlinePanel=()=>page==="overview"&&!past()&&!opened.has("all");
const overviewKey=()=>"relayOverview:"+data.viewKey;
const allOpen=()=>opened.has("all")||Object.keys(panels).every(id=>opened.has(id)||(id==="trace"&&manualResume()));
function restoreOverview(){
  wideChart=false;
  const saved=data.viewKey&&sessionStorage.getItem(overviewKey());
  opened=new Set((saved||"").split(" ").filter(id=>id==="all"||Object.hasOwn(panels,id)));
}

function foldButton(){
  const all=allOpen();
  return button("fold:all",all?"收起全部":"展开全部",all?"ChevronsDownUp":"ChevronsUpDown","foldAll",
    'aria-expanded="'+all+'" aria-controls="overviewBody"');
}
function overviewPage(){
  if(past())return overviewGrid();
  return `<div id="handoff">
    <div class="overviewTop"><h2>交接预览</h2>${quietReview()}${foldButton()}</div>
    <div id="overviewBody">${opened.has("all")?overviewGrid():overviewFolds()}</div>
  </div>`;
}
function overviewFolds(){
  const latest=data.history.at(-1),delta=compare(latest?.indexes,nowSet());
  let changeCount=latest?"仅有统计":"暂无对比";
  if(delta)changeCount=([delta.added.length?`<span class="plus">新增 ${delta.added.length}</span>`:"",
    delta.removed.length?`<span>移出 ${delta.removed.length}</span>`:""].join("")||"无变化");
  function fold(id,mark,title,count){
    const open=opened.has(id);
    return `<section class="fold">
      <h3><button class="foldSwitch" data-do="fold:${id}" aria-expanded="${open}" aria-controls="panel-${id}">
        ${chapterMark(mark)}<span>${title}</span><span class="foldCount delta">${count}</span>${icon("ChevronRight",17)}
      </button></h3>
      <div class="foldPanel" id="panel-${id}"${open?"":" hidden"}>${open?panels[id]():""}</div>
    </section>`;
  }
  return `<div class="overview folds${wideChart?" expanded":""}">
    ${fold("memory","list",manualResume()?"可交接的原话":"带入的原话",data.coverage.selected+" 条")}
    ${manualResume()?fold("changes","changes","交接文本",data.size.toLocaleString("en-US")+" B"):fold("changes","changes","交接变化",changeCount)}
    ${manualResume()?"":fold("trace","history","交接轨迹",data.history.length+" 次")}
  </div>`;
}
function overviewGrid(){
  return `<div class="columns overview${wideChart?" expanded":""}">${memory()}
     <aside class="inspector">${manualResume()?"":timeline()}${past()?pastPreview():preview()}</aside></div>`;
}

// Only mount a section when requested. Keep selections and scroll position
// inside other open sections intact. A historic receipt is a temporary view.
function toggleOverview(id){
  const group=id==="all",open=group?!allOpen():!opened.has(id);
  if(group)opened=open?new Set(["all"]):new Set();
  else if(open)opened.add(id);
  else opened.delete(id);
  if(!open){
    if(group||id==="trace")wideChart=false;
    if(group||id==="changes")raw=false;
    if(group||id==="memory"){filter="all";shown=80;}
  }
  if(data.viewKey){
    if(opened.size)sessionStorage.setItem(overviewKey(),[...opened].join(" "));
    else sessionStorage.removeItem(overviewKey());
  }
  const body=$("overviewBody");
  const panel=group?body:$("panel-"+id);
  document.querySelector(".foldAll").outerHTML=foldButton();
  const trigger=document.querySelector('[data-do="fold:'+id+'"]');
  if(group)body.innerHTML=open?overviewGrid():overviewFolds();
  else{
    trigger.setAttribute("aria-expanded",String(open));
    panel.hidden=!open;
    panel.innerHTML=open?panels[id]():"";
    if(id==="trace")body.firstElementChild.classList.toggle("expanded",wideChart);
    if(id==="memory"&&!open)document.querySelectorAll(".legend button").forEach(b=>b.setAttribute("aria-pressed","false"));
  }
  trigger.focus({preventScroll:true});
  if(matchMedia("(prefers-reduced-motion: reduce)").matches||panel.hidden)return;
  panel.animate([{opacity:.3,transform:"translateY(-4px)"},{opacity:1,transform:"none"}],
    {duration:170,easing:"cubic-bezier(.2,.75,.25,1)"});
}

function expandChart(){
  wideChart=!wideChart;
  const overview=document.querySelector(".overview");
  overview.classList.toggle("expanded",wideChart);
  overview.querySelector(".chart").outerHTML=timeline();
  const trigger=overview.querySelector('[data-do="expand"]');
  trigger.focus({preventScroll:true});
  trigger.scrollIntoView({block:"nearest"});
  if(!matchMedia("(prefers-reduced-motion: reduce)").matches)
    overview.querySelector(".chart").animate([{opacity:.45,transform:"translateY(4px)"},{opacity:1,transform:"none"}],{duration:190,easing:"ease-out"});
}

function chartSummary(frame){
  const counts=Object.keys(types).map(k=>[k,frame.indexes?.filter(i=>data.rows[i].category===k).length||0]);
  const legend=counts.filter(([,n])=>n).map(([k,n])=>
    `<button class="${k}" data-do="type:${k}" aria-pressed="${filter===k}" aria-label="筛选${types[k][0]} ${n} 条"><i></i>${({goal:"目标",rule:"约束",change:"变更",note:"备注"})[k]}<b>${n}</b></button>`).join("");
  const title=!frame.live?"第 "+frame.turn+" 轮交接":!inlinePanel()?"交接轨迹":data.history.length?"选择交接点回看":"原话来源";
  return `<div class="chartHead"><h2>${title}</h2>
    ${tool("chartHelp","轨迹图说明","CircleHelp","tiny")}
    <div class="spacer"></div>${tool("expand",wideChart?"收起轨迹":"展开轨迹",wideChart?"Minimize2":"StretchHorizontal")}
    </div><div class="legend">${legend||(frame.indexes?"没有带入原话":"仅有统计")}</div>`;
}

function timeline(){
  const currentIndex=atReceipt??data.history.length;
  const frames=frameWindow(data.history,{turn:data.turns,selected:data.coverage.selected,indexes:nowSet()},currentIndex);
  const layout=traceLayout(frames,data.rows);
  const first=frames.length===1;
  const stops=frames.map((f,i)=>{
    const chosen=f.i===currentIndex;
    const event=kinds[f.event]?.replace("交接","").replace("恢复会话","恢复")||"交接";
    const label=f.live?"当前预览":'<em>'+event+' · </em>#'+f.turn;
    const count=f.selected+" 条"+(Array.isArray(f.indexes)?"":" · 仅统计");
    const info=f.live?"查看下次交接预览":"回看第 "+f.turn+" 轮"+kinds[f.event];
    if(first)return '<div class="origin"><span>第 1 轮</span><span>当前预览</span></div>';
    return `<button class="checkpoint${chosen?" chosen":""}${f.live?" now":""}" aria-pressed="${chosen}" aria-label="${info}，${count}"
      data-do="time:${f.i}" style="left:${layout.stops[i].x/10}%" title="${info}">
      <span>${label}</span><small>${Array.isArray(f.indexes)?count:"仅统计"}</small></button>`;
  }).join("");
  return `<section class="chart${first?" first":""}" aria-label="记忆轨迹">
    ${chartSummary(frames.find(f=>f.i===currentIndex))}
    <div class="plot" role="group" aria-label="${first?"原话来源轮次":"选择交接，左右方向键切换"}">${stops}${streamPicture(layout)}
      ${first?'<small class="originNote">首次交接后，可回看当时带入的原话。</small>':""}
    </div>
    ${layout.keys.length>layout.ids.length?`<div class="plotLimit">轨迹展示 ${layout.ids.length} / ${layout.keys.length} 段原话</div>`:""}
  </section>`;
}

function selectTime(index,focus=false){
  if(!Number.isInteger(index)||index<0||index>data.history.length||busy)return;
  const offPage=page!=="overview";
  page="overview";
  filter="all";query="";raw=false;shown=80;
  atReceipt=index===data.history.length?null:index;
  render();
  if(offPage)window.scrollTo(0,0);
  const active=document.querySelector(".checkpoint.chosen");
  if(focus&&active)active.focus({preventScroll:!offPage});
  if(!matchMedia("(prefers-reduced-motion: reduce)").matches)
    document.querySelector(".columns")?.animate([{opacity:.55,transform:"translateY(3px)"},{opacity:1,transform:"none"}],{duration:155,easing:"ease-out"});
}

function pastPreview(){
  const f=selectedReceipt();
  const full=Array.isArray(f.indexes);
  return `<section class="card preview retrospective"><div class="cardhead">
    <h2>${icon("History",17)}这次交接</h2>
    <div class="spacer"></div>
    ${tool("time:"+(atReceipt-1),"上一次交接","ChevronLeft",atReceipt===0?"off":"")}
    ${tool("time:"+(atReceipt+1),"下一次交接","ChevronRight")}
    </div>
    <div class="historyInfo">${kinds[f.event]} · 第 ${f.turn} 轮 · ${formatTime(f.time)}</div>
    <div class="readout">${changes(atReceipt)}</div>
    <div class="detailLink">${button("compare:"+atReceipt,"完整对比","ArrowRight","link")}</div>
    <div class="historyNotes">${f.selected} 条原话 · ${f.size.toLocaleString()} B · 省略 ${f.omitted} 条</div>
    ${f.requestedTurn?`<div class="historyNotes">按这轮追问，随交接补回了第 ${esc(f.requestedTurn)} 轮原话</div>`:""}
    ${f.projection?.saved_bytes?`<div class="historyNotes">紧凑格式节省 ${esc(f.projection.saved_bytes)} B</div>`:""}
    ${f.assist?.added_bytes?`<div class="historyNotes">交接中含 ${esc(f.assist.added_bytes)} B 额外核对${f.projection?.saved_bytes?"（精简前）":""}</div>`:""}
    ${f.followup?`<div class="historyNotes">第 ${esc(f.followup.question)} 轮另补 ${esc(f.followup.turns.map(n=>"#"+n).join("、"))} · ${esc(f.followup.bytes)} B</div>`:""}
    <p class="historyDisclaimer">${full?"记录仅说明插件当时生成了哪些片段，无法确认助手是否采纳。":"这次只保留了统计，无法核对原话。"}</p></section>`;
}

document.addEventListener("keydown",e=>{
  const target=e.target.closest(".checkpoint");
  if(!target||e.altKey||e.metaKey||e.ctrlKey||e.defaultPrevented)return;
  const index=Number(target.dataset.do.split(":")[1]);
  const destination={ArrowLeft:index-1,ArrowRight:index+1,Home:0,End:data.history.length,Escape:data.history.length}[e.key];
  if(Number.isInteger(destination)){e.preventDefault();selectTime(destination,true);}
});

function traceSource(event){
  const target=event.target.closest(".excerpt,.revisionLine,.hitPath");
  if(!target||target.contains(event.relatedTarget))return;
  const wires=document.querySelector(".wires");
  if(!wires)return;
  const entering=event.type==="pointerover"||event.type==="focusin";
  const id=Number(target.dataset.do.split(":")[1]);
  const hint=document.querySelector(".traceHint");
  const sources=wires.querySelectorAll('[data-source="'+id+'"]');
  if(!sources.length)return;
  for(const node of document.querySelectorAll(".traced"))node.classList.remove("traced");
  hint.hidden=true;
  wires.classList.toggle("tracing",entering);
  if(!entering)return;
  for(const node of sources)node.classList.add("traced");
  if(!target.classList.contains("hitPath"))return;
  const rect=wires.getBoundingClientRect(),item=data.rows[id];
  const width=Math.min(rect.width-12,310);
  hint.textContent="第 "+item.seq+" 轮   "+item.body;
  hint.hidden=false;
  hint.style.maxWidth=width+"px";
  hint.style.left=Math.max(width/2+6,Math.min(event.clientX-rect.left,rect.width-width/2-6))+"px";
  hint.classList.toggle("below",event.clientY<rect.top+rect.height/2);
  document.querySelector('.excerpt[data-do="row:'+id+'"]')?.classList.add("traced");
}
for(const name of ["pointerover","pointerout","focusin","focusout"])
  document.addEventListener(name,traceSource);

// Keep comparison state local to the inspection page. A side-by-side
// comparison never changes the preview budget or the ledger.
function listPage(){
  return `<div class="columns ledger">${memory()}<aside class="card reader" id="reader" aria-label="原话来源"></aside></div>`;
}

function updateReader(index){
  const pane=$("reader");
  if(!pane)return;
  const entries=Array.from($("results").querySelectorAll(".excerpt"));
  const selected=entries.find(b=>b.dataset.do==="row:"+index)||entries.find(b=>b.classList.contains("currentRow"))||entries[0];
  for(const entry of entries){
    const active=entry===selected;
    entry.classList.toggle("currentRow",active);
    if(active)entry.setAttribute("aria-current","true");
    else entry.removeAttribute("aria-current");
  }
  if(!selected){
    pane.innerHTML='<p class="empty">选择一条记忆可查看它的来源和交接记录。</p>';
    return;
  }
  const id=Number(selected.dataset.do.split(":")[1]);
  const item=data.rows[id];
  pane.innerHTML=`<div class="cardhead"><h2>原话来源</h2><div class="spacer"></div>
    ${tool("copyRow:"+id,"复制原句","Copy")}</div><div class="readerBody">${quoteDetails(item,false)}
    ${quoteHistory(item)}</div>`;
}

function quoteHistory(item){
  const history=data.history.map((f,i)=>({...f,i})).filter(f=>f.turn>=item.seq);
  if(!history.length)return "";
  const entries=history.map(f=>({...f,included:f.indexes?.includes(item.index)}));
  const known=entries.filter(f=>f.included!==undefined);
  const present=known.filter(f=>f.included);
  const end=entries.slice(-14);
  const series=end.map(f=>{
    const state=f.included===undefined?"仅统计":f.included?"带入":"未带入";
    const name="第 "+f.turn+" 轮"+kinds[f.event]+" · "+state;
    return `<button class="${f.included===undefined?"unknown":f.included?"taken":"left"}" title="${name}"
             aria-label="${name}" data-do="visit:${f.i}"><i></i>
             ${end.length<5&&f.turn<100000?`<span>#${f.turn}</span>`:""}</button>`;
  }).join("");
  return `<div class="receiptStrip">
    <h3>交接记录</h3><p>${known.length?"可核对的 "+known.length+" 次交接中带入 "+present.length+" 次。":"只有统计，无法核对具体原话。"}</p>
    <div class="stripBars">${series}</div>
    <small>${end.length>4?"第 "+end[0].turn+" — "+end.at(-1).turn+" 轮 · ":""}点选节点可回看当时的交接</small></div>`;
}

function historyPage(){
  if(!data.history.length)return `<section class="card quietState">${icon("History",26)}
    <h2>等待第一次交接</h2><p>当助手压缩或恢复会话时，这里会记录生成交接的时间和来源。</p>
    ${button("page:overview","查看当前预览","ArrowRight","border")}</section>`;
  return `<div class="columns archive">
    <section class="card"><div class="cardhead"><h2>生成记录</h2><span class="counter">${data.history.length}</span></div>
    <div id="archiveRows">${archiveRows()}</div></section>
    <section class="card comparison"><div class="cardhead"><h2>对比两次交接</h2></div>
    <div id="pair">${pairBody(data.history.length-1,data.history.length)}</div></section>
  </div>`;
}

function archiveRows(){
  const first=Math.max(0,data.history.length-shown);
  const rows=data.history.slice(first).map((r,j)=>{
    const i=j+first;
    const d=compare(data.history[i-1]?.indexes,r.indexes);
    const detail=d?d.added.length||d.removed.length?deltaLabels(d):"无变化":r.indexes?"":"仅统计";
    const brief=d?.added.length?"新带入  "+data.rows[d.added[0]].body:
      d?.removed.length?"未带入  "+data.rows[d.removed[0]].body:
      !i&&r.indexes?.length?"首次带入  "+data.rows[r.indexes[0]].body:"";
    const size=r.budget?`<span class="loadBar"><i style="width:${Math.min(100,100*r.size/r.budget)}%"></i></span>`:"";
    return `<button class="historyRow" data-do="record:${i}">
      <span class="spine"></span>
      <span class="eventDetails"><span class="eventHeading"><strong>第 ${r.turn} 轮</strong>
        <span>${kinds[r.event]}</span><span class="delta">${detail}</span></span>
        ${brief?`<span class="eventBody truncate">${esc(brief)}</span>`:""}
        <small>${formatTime(r.time)}<s></s>${r.selected} 条原话<s></s>${r.size} B ${size}</small></span>
      ${icon("ChevronRight",16)}</button>`;
  }).reverse().join("");
  return rows+(first?button("older","再显示 80 次交接","ChevronDown","link more"):"");
}

function pairBody(start,end){
  const h=data.history;
  const right=end===h.length?nowSet():h[end].indexes, left=h[start].indexes;
  const d=compare(left,right);
  function picker(id,from,to,value){
    const options=[];
    for(let i=from;i<=to;i++){
      const text=i===h.length?"当前预览":"第 "+h[i].turn+" 轮 · "+kinds[h[i].event]+" ("+(i+1)+")";
      options.push(`<option value="${i}" ${i===value?"selected":""}>${text}</option>`);
    }
    return `<select id="${id}" aria-label="${id==="baseRecord"?"起始记录":"目标记录"}">${options.join("")}</select>`;
  }
  return `<div class="pairBar">${picker("baseRecord",0,h.length-1,start)}
    ${icon("ArrowRight",15)}${picker("endRecord",start+1,h.length,end)}</div>
    <div class="pairDiff">${d?
      (diffList("新带入",d.added,"plus")+diffList("未再带入",d.removed,"minus")||
      '<p class="subtle">两次带入的原话相同。</p>')+
      (d.same.length?`<details ${!d.added.length&&!d.removed.length?"open":""}><summary>两次均带入 · ${d.same.length} 条</summary>
        ${diffList("共同原话",d.same)}</details>`:""):
      '<p class="subtle">记录只有统计，无法核对具体原话。</p>'}</div>
    <p class="caption">按生成时的来源位置对比。未带入可能源于改口、过期或预算限制，无法说明助手是否采纳。</p>`;
}

document.addEventListener("change",event=>{
  if(!["baseRecord","endRecord"].includes(event.target.id))return;
  const start=Number($("baseRecord").value);
  $("pair").innerHTML=pairBody(start,Math.max(start+1,Number($("endRecord").value)));
  $(event.target.id).focus({preventScroll:true});
});
