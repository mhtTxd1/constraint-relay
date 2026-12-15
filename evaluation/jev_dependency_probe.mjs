import path from "node:path";
import { pathToFileURL } from "node:url";

// The Python runner verifies every imported source blob before invoking this file.
globalThis.fetch = async () => { throw new Error("Network disabled in offline selector probe"); };
const { selectBlocks } = await import(pathToFileURL(path.join(process.argv[2], "src/compact/strategy.ts")));
const scenarios = [];
for (const padding of [0, 40, 120]) {
  for (const resultIndex of [1, 3, 7]) {
    const blocks = Array.from({ length: 8 }, (_, i) => ({ role: "assistant", text: "tail-" + i }));
    blocks[0] = { role: "assistant", text: "[tool_use create_thread] {name: ExampleThread}" + " ".repeat(padding) };
    blocks[resultIndex] = { role: "user", text: "[tool_result create_thread] {id: thread-42, status: success}", needs: 0 };
    blocks[2] = { role: "assistant", text: "Unrelated finding: " + "x".repeat(64 + padding) };
    const scores = blocks.map((_, i) => i === 0 ? .6 : i === resultIndex ? .99 : i === 2 ? .8 : .01);
    const backend = { name: "offline-controlled", async ask(_state, questions) {
      return Object.fromEntries(Object.keys(questions).map(key => {
        const index = Number(key.split("_").at(-1));
        return [key, { noul: key.startsWith("rerunnable_") ? 0 : scores[index] }];
      }));
    } };
    const pinned = blocks.slice(4).reduce((sum, row) => sum + row.text.length, 0);
    const result = resultIndex < 4 ? blocks[resultIndex].text.length : 0;
    const minimumPair = pinned + result + blocks[0].text.length;
    const full = minimumPair + blocks[2].text.length;
    const budgets = [...new Set([pinned + result, minimumPair - 1, minimumPair,
      minimumPair + Math.floor(blocks[2].text.length / 2), full])];
    for (const budget of budgets) {
      const [kept, stats] = await selectBlocks(blocks, null, null, backend, budget);
      scenarios.push({
        id: "p" + padding + "-r" + resultIndex + "-b" + budget,
        result_index: resultIndex, budget, minimum_complete_pair_bytes: minimumPair,
        catalog: blocks.map((b, i) => ({ id: String(i), text: b.text,
          score: i >= 4 ? 1 : scores[i], requires: b.needs === undefined ? [] : [String(b.needs)], pinned: i >= 4 })),
        requested: kept.map(row => String(row.i)),
        baseline: { selected_ids: kept.map(row => String(row.i)),
          content_bytes: stats.chars_after, status: "upstream_returned" },
      });
    }
  }
}
console.log(JSON.stringify({ scenarios }));
