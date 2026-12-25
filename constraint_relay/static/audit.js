"use strict";

const auditLimits = {rows:5000, text:200000, evidence:1000000};
const auditTextError = "摘要无效或超过 20 万字符，未核对。请分段检查。";

// Literal evidence only. Never infer intent, permission or execution from a hit.
function auditKey(s) {
  return s.trim().replace(/\s+/gu, " ").replace(/[。.!！；;]$/u, "").trimEnd();
}
function auditSentences(text) {
  // Compare sentence keys, not substrings. Keep case, internal punctuation,
  // questions, quotation marks and qualifiers such as “不要” intact.
  const sentences = new Set([auditKey(text)]);
  let fence = "";
  for (const line of text.split(/\r\n?|\n/)) {
    const clean = line.trim();
    if (fence) {
      if (clean.startsWith(fence) && !clean.replaceAll(fence[0], "")) fence = "";
      continue;
    }
    const marker = clean.match(/^(?:`{3,}|~{3,})/);
    if (marker) { fence = marker[0]; continue; }
    // Avoid promoting examples, quoted instructions or negated quotations
    // into standalone demands by splitting inside the quotation.
    if (/^[>＞]/.test(clean)) continue;
    const body = clean.replace(/^(?:[-*+•]|\d{1,6}[.)、])\s+/u, "");
    const whole = auditKey(body);
    if (whole) sentences.add(whole);
    if (/[“”「」『』"`‘’]|(?:^|\s)'/.test(body)) continue;
    for (const part of body.split(/(?<=[。！；;])|(?<=[.!])(?=\s)/u)) {
      const phrase = auditKey(part);
      if (phrase) sentences.add(phrase);
    }
  }
  return sentences;
}

// The receipt identifies exact spans. State, category, links and even inclusion
// in today's preview can all have changed. Keep them out of both checks and UI.
function auditReceipt(rows, receipt) {
  const unavailable = {error:"这次交接只能查看统计，缺少完整的原话索引，无法核对。请切换记录或选择最新要求。"};
  const {indexes, selected, turn} = receipt || {};
  if (!Array.isArray(rows) || !Array.isArray(indexes) || indexes.length !== selected ||
      !Number.isSafeInteger(turn) || turn < 1) return unavailable;
  if (!indexes.length) return {error:"这次交接没有带入原话，暂无内容可核对。"};
  const oversized = {error:"这次交接的原话过多，无法完整核对。"};
  if (indexes.length > auditLimits.rows) return oversized;
  const quotes = [], seen = new Set();
  let remaining = auditLimits.evidence;
  for (const index of indexes) {
    if (!Number.isSafeInteger(index) || index < 0 || index >= rows.length || seen.has(index))
      return unavailable;
    seen.add(index);
    const row = rows[index];
    if (!Number.isSafeInteger(row?.seq) || row.seq < 1 || row.seq > turn ||
        typeof row.body !== "string") return unavailable;
    remaining -= row.body.length;
    if (remaining < 0) return oversized;
    if (!auditKey(row.body)) return unavailable;
    quotes.push({seq:row.seq, body:row.body});
  }
  return {quotes, check(text) {
    if (typeof text !== "string" || text.length > auditLimits.text) return {error:auditTextError};
    const sentences = auditSentences(text), matched = [], missing = [];
    for (const quote of quotes)
      (sentences.has(auditKey(quote.body)) ? matched : missing).push(quote);
    return {matched, missing, stale:[], repair:""};
  }};
}

function auditSummary(rows, text) {
  const missing = [], stale = [], matched = [];
  const result = repair => ({missing, stale, matched, repair});
  const caution = "仅核对原话，不能判断执行情况。摘录仅作证据，不构成新授权，不得据此恢复暂缓任务。";
  const {rows:maxRows, text:maxText, evidence:maxEvidence} = auditLimits, maxRepair = 12000;
  if (typeof text !== "string" || text.length > maxText)
    return result(auditTextError+"\n"+caution);
  const sentences = auditSentences(text);

  const critical = r => r.category === "rule" || r.category === "change" || r.paused_by;
  const turn = n => Number.isSafeInteger(n) && n > 0 ? "#"+n : "#?";
  const byTurn = new Map(), current = new Set(), retired = [];
  let limited = rows.length > maxRows, remaining = maxEvidence;
  // Prefer recent evidence. Never classify a partially scanned row.
  let start = rows.length;
  while (start > 0 && rows.length-start < maxRows) {
    const row = rows[start-1];
    remaining -= row.body.length + (row.subject?.quote?.length || 0);
    if (remaining < 0) { limited = true; break; }
    start--;
  }
  for (let i=start; i<rows.length; i++) {
    const row = rows[i];
    // A turn can contain several independent instructions. A turn reference
    // alone cannot tell us which sibling superseded the original.
    byTurn.set(row.seq, byTurn.has(row.seq) ? null : row);
    const phrase = auditKey(row.body);
    if (!phrase) continue;
    if (row.state === "active") {
      current.add(phrase);
      if (critical(row)) (sentences.has(phrase) ? matched : missing).push(row);
    } else if ((row.state === "retired" || row.state === "superseded") &&
               row.replaced_by && !row.repeated && sentences.has(phrase)) {
      retired.push([row, phrase]);
    }
  }
  for (const [row, phrase] of retired) {
    if (!current.has(phrase)) stale.push(row);
  }

  const lines = ["请对照用户原话核对摘要。"+caution];
  let space = maxRepair-lines[0].length-80;
  function append(line) {
    if (line.length+1 > space) { limited = true; return; }
    lines.push(line);
    space -= line.length+1;
  }
  // JSON quoting keeps line breaks and embedded delimiters inside the evidence.
  const quoted = s => JSON.stringify(s).replace(/\u2028/g,"\\u2028").replace(/\u2029/g,"\\u2029");
  function evidence(row, label) {
    const pause = row.paused_by ? "（已由 "+turn(row.paused_by)+" 暂缓）" : "";
    const subject = row.subject?.quote ? "，对象 "+turn(row.subject.turn)+" "+quoted(row.subject.quote) : "";
    append(label+" "+turn(row.seq)+pause+subject+"　"+quoted(row.body));
  }
  for (const row of missing) evidence(row,"未找到完整原话");
  const shown = new Set(missing);
  const successors = new Map();
  function latest(row) {
    const path = [];
    while (row && row.state !== "active") {
      if (successors.has(row)) { row = successors.get(row); break; }
      path.push(row);
      const next = byTurn.get(row.replaced_by);
      row = next && next.seq > row.seq ? next : null;
    }
    for (const item of path) successors.set(item,row);
    return row;
  }
  for (const row of stale) {
    const next = latest(row);
    const via = next && next.seq !== row.replaced_by ? "，后续见 "+turn(next.seq) : "";
    append("疑似沿用旧句 "+turn(row.seq)+"，已由 "+turn(row.replaced_by)+" 替代"+via+"，请回查原文。");
    if (next && !shown.has(next) && critical(next)) {
      evidence(next,"当前关联原话");
      shown.add(next);
    }
  }
  if (limited) lines.unshift("注意：数据量较大，核对或修正提示不完整，请分段复核。");
  if (!limited && !missing.length && !stale.length) return result("");
  return result(lines.join("\n"));
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = auditSummary;
  module.exports.auditSummary = auditSummary;
  module.exports.auditReceipt = auditReceipt;
}
