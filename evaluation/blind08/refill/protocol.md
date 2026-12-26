# Should compact formatting buy more history?

Design this as a separate experiment with the released v0.8.0 code. Do
not change any user settings. We know the results on the 30 [pressure
cases](../pressure/README.md) and the first coding comparison. Keep them
separate from the fresh test. Freeze the following choices before seeing
the new messages, labels or outputs.

## Candidates

Use the standard adaptive handoff at the original cap B, no votes, no
extra review, no previous handoff. Check that compact formatting decodes
to the identical packet. The released option stops here.

1. **Refill.** Only for partial packets with a saving S greater than zero.
   Ask the existing planner once more for a standard packet with cap B+S.
   Use the compacted result only if its actual UTF-8 length is no greater
   than the original standard handoff's length, **every** selected row is
   retained byte for byte with multiplicity, at least one new turn enters,
   and all non-coverage notices are unchanged. Decline refills if either
   packet marks deliberate deferrals, withheld text or turn-only material.
   Coverage counts and examples of omitted turns may change. Require exact
   reconstruction, or keep the released compact packet.
2. **Rules only.** Apply the same test and also require at least one
   explicit `"kind":"rule"` row in each newly admitted turn.

No tuning on new cases. Don't copy loose snippets or truncate a quote.
The selector never receives author labels. This tests a second pass, not
its feasibility under the hook timeout.

## New exercise

Use three separate contexts of the same assistant family, each asked for
eight synthetic coding sessions with 26–42 user messages and no assistant
replies. Languages are Chinese, English and mixed. Keep every session,
report ranges and any issues. Ask for specific required turns, obsolete
turns and related pairs of actions and conditions. Authors must not see
this plan, the package, any other sets, any scores or any selectable
condition. No constraints on the placement of a decision.

Grade at the default 3,600 bytes first. Repeat at 1,800 bytes as a stress
test. Use the [pressure rubric](../pressure/README.md), report each newly
introduced gap, obsolete turn and lost requirement, plus strict passes
and bytes. Report the 30 known cases separately at the original authored
budget. Selection alone does not demonstrate correct model responses.

**Decision.** Consider follow-up only for a variant that adds required
turns on at least three different new sessions at the primary cap, loses
none, and adds neither an obsolete turn nor a gap at either cap. No
variant will silently replace the released compact format. Additional
quotes may include sensitive or irrelevant details even if they fit.

## 中文

紧凑格式会留下空间。这次单独研究要不要用它多带几句。要求整包不超过原标准
交接的实际字节数，原有每一行和非覆盖率提示都保留。第二种实验只允许补入含
规则的轮次。新增 24 段合成对话，先看 3,600 字节，再看 1,800 字节。若要继续
研究，至少三段新对话在默认预算下多带回必要原话，两档预算都不能多带过期要求
或新增条件缺口。是否答对需要另外验证。本实验不改变用户设置。
