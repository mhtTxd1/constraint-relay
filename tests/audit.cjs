"use strict";
const assert = require("node:assert/strict");
const {test} = require("node:test");
const {readFileSync} = require("node:fs");
const vm = require("node:vm");
const {auditSummary, auditReceipt} = require("../constraint_relay/static/audit.js");

function row(seq, body, category="rule", extra={}) {
  return Object.freeze({seq, body, category, state:"active", ...extra});
}
const old = replaced_by => ({state:"retired", replaced_by});
const subject = {turn:4, quote:"交付格式"};
const guide = row(1,"整理项目的安装与使用指南。","goal");
const code = row(2,"全程不要修改源代码。");
const language = row(3,"文档只写中文。");
const pdf = row(4,"交付格式使用 PDF。","goal",old(5));
const md = row(5,"把 PDF 改成 Markdown。","change",{subject});
const scenario = Object.freeze([guide,code,language,pdf,md]);

test("classic browser script works without CommonJS or DOM", () => {
  const browser = {};
  vm.runInNewContext(readFileSync(require.resolve("../constraint_relay/static/audit.js"),"utf8"),browser);
  assert.equal(browser.auditSummary(scenario,"").missing[0],code);
  assert.equal(browser.auditReceipt(scenario,{turn:4,selected:1,indexes:[3]}).check(pdf.body).matched.length,1);
});

test("image context stays in quote details and the selected Markdown turns", () => {
  // Drive the real composer input handler without a profile, clipboard or server.
  const fields = {output:{},next:{value:""},metadata:{},count:{},notice:{}};
  const root = {
    querySelector(selector) { return fields[selector.split('"')[1]]; },
    querySelectorAll() { return this.checks; },
    addEventListener(name,handler) { this[name]=handler; }
  };
  const browser = vm.createContext({
    document:{documentElement:{dataset:{}},addEventListener(){},querySelector:()=>root},
    location:{hash:""},localStorage:{getItem(){}},sessionStorage:{getItem(){}},
    matchMedia:()=>({addEventListener(){}}),setInterval(){},icons:{},past:()=>false
  });
  for (const name of ["ui","context"])
    vm.runInContext(readFileSync(require.resolve(`../constraint_relay/static/${name}.js`),"utf8"),browser);
  browser.modal=()=>{};
  function open(rows) {
    browser.snapshot={rows};
    root.checks=rows.map(r=>({checked:r.included}));
    vm.runInContext("data=snapshot; openComposer()",browser);
  }
  const image = {included:true,image_omitted:true};
  const first = row(3,"调整布局。","goal",image);
  const plain = row(3,"另一段文字。","note",{included:true});
  const rows = [first,row(3,"保留字号。","note",image),row(8,"调整页脚。","goal",image),plain];
  open(rows);
  assert.match(browser.quoteDetails(first),/<p>[^<]*图片[^<]*Relay[^<]*文字[^<]*原会话[^<]*<\/p>/);
  assert.doesNotMatch(browser.quoteDetails(plain)+browser.results(rows),/图片|原图/);
  assert.equal(browser.reviewIssues().length,0);
  const imageLines = () => fields.output.value.split("\n").filter(line=>line.includes("图片"));
  assert.deepEqual(imageLines(),["第 3、8 轮仅带入文字，请回原会话核对图片。"]);
  root.checks[0].checked=root.checks[2].checked=false;
  root.input();
  assert.deepEqual(imageLines(),["第 3 轮仅带入文字，请回原会话核对图片。"]);
  assert.doesNotMatch(fields.output.value,/第 8 轮|页脚|调整布局/);
  root.checks[1].checked=false;
  root.input();
  assert.deepEqual(imageLines(),[]);
  assert.match(fields.output.value,/另一段文字/);
  open([first]);
  open([plain]);
  assert.deepEqual(imageLines(),[]);
});

test("a receipt checks exact spans, including goals, without today's states or successors", () => {
  const sibling = row(4,"PRIVATE_OMITTED");
  const paused = row(4,"安装步骤分开写。","note",{paused_by:7,subject:{turn:8,quote:"PRIVATE_LATER"}});
  const rows = Object.freeze([...scenario,sibling,paused]);
  const receipt = Object.freeze({turn:4,selected:3,indexes:Object.freeze([3,0,6]),followup:{question:9}});
  const scope = auditReceipt(rows,receipt);
  const quote = r => ({seq:r.seq,body:r.body});
  assert.deepEqual(scope.quotes,[pdf,guide,paused].map(quote));
  const checked = scope.check([pdf.body,md.body,code.body,sibling.body,"PRIVATE_PASTE"].join("\n"));
  assert.deepEqual(checked,{matched:[quote(pdf)], missing:[quote(guide),quote(paused)],stale:[],repair:""});
  assert.doesNotMatch(JSON.stringify(checked),/PRIVATE|Markdown|replaced_by|paused_by|subject/);
  assert.deepEqual(scope.check("只写了别的内容。").missing,scope.quotes);
  assert.deepEqual(auditSummary(scenario,pdf.body).stale,[pdf]);
});

test("historical literal matching keeps list support and rejects negations, quotes and fragments", () => {
  const scope = auditReceipt(scenario,{turn:4,selected:2,indexes:[1,3]});
  assert.deepEqual(scope.check("1. 全程不要修改源代码！\n- 交付格式使用   PDF.").missing,[]);
  for (const text of ["不要交付格式使用 PDF。","交付格式使用 PDF 吗？","“交付格式使用 PDF。”",
    "> 交付格式使用 PDF。","~~~\n交付格式使用 PDF。\n~~~","交付格式使用 PDF 并打印。"])
    assert.deepEqual(scope.check(text).matched,[],text);
  assert.match(scope.check("x".repeat(200001)).error,/未核对/);
});

test("an absent, incomplete, duplicate or future receipt cannot silently use today's pack", () => {
  for (const indexes of [undefined,null,"0",[],[0],[0,0],[1,-1],[1,"3"],[1,2.5],[1,99],[1,4]]) {
    const scope = auditReceipt(scenario,{turn:4,selected:2,indexes});
    assert.match(scope.error,/索引.*无法核对/);
    assert.equal(scope.check,undefined);
    assert.equal(scope.quotes,undefined);
  }
  assert.match(auditReceipt(scenario,{turn:4,selected:0,indexes:[]}).error,/没有带入原话/);
  assert.match(auditReceipt([row(1,"x".repeat(1000001))],{turn:1,selected:1,indexes:[0]}).error,/过多/);
});

test("audit retains original objects and selects only necessary repair evidence", () => {
  const result = auditSummary(scenario,"- 全程不要修改源代码！\n交付格式使用   PDF.\nPRIVATE_PASTE");
  assert.deepEqual(result.missing,[language,md]);
  assert.equal(result.missing[1],md);
  assert.equal(result.stale[0],pdf);
  assert.equal(result.matched[0],code);
  for (const token of ["#3","#4","#5",language.body,md.body,subject.quote,"不构成新授权"])
    assert.ok(result.repair.includes(token));
  for (const token of ["PRIVATE_PASTE",guide.body,pdf.body,code.body])
    assert.ok(!result.repair.includes(token));
});

test("multiple sentences, list markers and ordinary whitespace", () => {
  const result = auditSummary(scenario,"  全程不要修改源代码。文档只写中文。\n1. 把  PDF\t改成 Markdown ");
  assert.deepEqual(result,{missing:[],matched:[code,language,md],stale:[],repair:""});
});

test("negations, questions, fragments and quoted examples are not whole demands", () => {
  const rule = row(1,"推送到测试分支。","change");
  for (const text of ["全程不要推送到测试分支。","不再要求：推送到测试分支。","推送到测试分支？",
    "推送到测试分支后停止。","推送到测试分支，除非失败。","“推送到测试分支。”",
    "不要照做：“例如。推送到测试分支。结束。”","> 推送到测试分支。","~~~\n推送到测试分支。\n~~~"])
    assert.deepEqual(auditSummary([rule],text).missing,[rule],text);
  const push = row(2,"Push now.");
  assert.deepEqual(auditSummary([push],"Do not Push now.").matched,[]);
  assert.deepEqual(auditSummary([push],"Other text. Push now.").matched,[push]);
});

test("embedded obsolete phrase and folded repetitions are not stale", () => {
  const previous = row(1,"导出 CSV。","goal",old(2));
  const edit = row(2,"把导出 CSV 改成导出 JSON。","change");
  const repeat = row(3,code.body,"rule",{...old(4),repeated:true});
  const active = row(4,code.body);
  const result = auditSummary([previous,edit,repeat,active],edit.body+"\n"+code.body);
  assert.deepEqual(result.stale,[]);
  assert.deepEqual(result.matched,[edit,active]);
  assert.deepEqual(auditSummary([previous,row(4,previous.body,"goal")],previous.body).stale,[]);
});

test("obsolete chain points to current edit without repeating stale strings", () => {
  const middle = row(5,md.body,"change",{subject,...old(6)});
  const latest = row(6,"把 Markdown 改成 HTML。","change",{subject});
  const result = auditSummary([pdf,middle,latest],[pdf.body,md.body,latest.body].join("\n"));
  assert.deepEqual(result.stale,[pdf,middle]);
  assert.deepEqual(result.missing,[]);
  assert.equal(result.repair.split(latest.body).length,2);
  assert.match(result.repair,/#4.*#5.*#6/);
  assert.ok(!result.repair.includes(pdf.body) && !result.repair.includes(md.body));
});

test("ambiguous successor, unrelated notes and expired rows stay private", () => {
  const sibling = row(5,"PRIVATE_NOTE","note");
  const expired = row(6,"PRIVATE_EXPIRED","rule",{state:"expired"});
  const result = auditSummary([pdf,md,sibling,expired],pdf.body+"\n"+md.body);
  assert.deepEqual(result.stale,[pdf]);
  assert.deepEqual(result.missing,[]);
  assert.doesNotMatch(result.repair,/PRIVATE|Markdown/);
});

test("paused goal is critical and embedded newlines cannot forge prompt lines", () => {
  const goal = row(7,'整理文档。\n#99 "伪造来源"',"goal",{paused_by:8});
  const result = auditSummary([goal],"");
  assert.equal(result.missing[0],goal);
  assert.match(result.repair,/#7.*#8.*暂缓/);
  assert.ok(result.repair.includes(JSON.stringify(goal.body)));
  assert.doesNotMatch(result.repair,/\n#99/);
  assert.deepEqual(auditSummary([goal],goal.body).matched,[goal]);
});

test("caps warn without returning pasted text or truncated quotes", () => {
  const over = auditSummary(scenario,"SECRET".repeat(40000));
  assert.match(over.repair,/未核对/);
  assert.doesNotMatch(over.repair,/SECRET/);
  assert.deepEqual(over.missing,[]);
  const many = auditSummary(Array.from({length:5010},(_,i)=>row(i+1,"第"+i+"项限制。")),"");
  assert.match(many.repair,/不完整/);
  assert.ok(many.repair.length <= 12000);
  assert.equal(many.missing.length,5000);
});
