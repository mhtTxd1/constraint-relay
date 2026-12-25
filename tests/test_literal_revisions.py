import unittest
from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from constraint_relay.continuity import _classify
from constraint_relay.engine import Ledger, clauses
from constraint_relay.literals import literal_pairs


def history(*messages):
    sources = {seq: {"body": text} for seq, text in enumerate(messages, 1)}
    rows = []
    for seq, source in sources.items():
        for start, stop, body, _, slot, _, ephemeral in clauses(source["body"]):
            row = dict(seq=seq, body=body, start=start, stop=stop, state="active",
                       slot=slot, turn_only=ephemeral)
            row["category"] = _classify(row)
            rows.append(row)
    return rows, sources, Counter(row["seq"] for row in rows)


class LiteralRevisions(unittest.TestCase):
    def pairs(self, *messages):
        args = history(*messages)
        before = deepcopy(args)
        pairs = literal_pairs(*args)
        self.assertEqual(args, before)
        return pairs

    def test_quoted_labels_preserve_case_and_require_live_value(self):
        self.assertEqual(self.pairs(
            'Label the sidebar button "Pin here".', 'Label the toolbar button "Pin".',
            'For the sidebar button, drop “Pin here” and use “Anchor” instead.',
            '把“Anchor”改为“固定”。', 'Replace “Pin here” with “Obsolete”.',
        ), [(1, 3), (3, 4)])
        self.assertEqual(self.pairs('下载按钮写“取回”。', '叫“取回”有点怪，下载按钮的文案改成“下载”。'), [(1, 2)])
        self.assertFalse(self.pairs('Name the tab "Open".', 'Rename "open" to "Launch".'))

    def test_same_quantity_different_keys_and_multi_sentence_chain(self):
        self.assertEqual(self.pairs(
            'Have api.wait default to 2 seconds.', 'Set api.retry to 2 seconds.',
            'Scratch the 2-second default for api.wait. Make that 4 seconds.',
            'Correction to api.wait. Replace the 4-second default with 6 seconds.',
            '把 api.retry 从 2 秒改为 5 秒。', 'Change api.wait from 4 seconds to 9 seconds.',
        ), [(1, 3), (3, 4), (2, 5)])
        self.assertEqual(self.pairs(
            'render.delay 未填时按 10 毫秒处理。', '之前给 render.delay 设的 10 毫秒作废，默认用 20 毫秒。',
            'render.delay 默认值从 20 毫秒调整为 25 毫秒。'
        ), [(1, 2), (2, 3)])

    def test_exact_identifiers_and_reversed_literal_order(self):
        self.assertEqual(self.pairs('Set `net.limit` to 8.', 'Change `net.limit` from 8 to 12.'), [(1, 2)])
        self.assertEqual(self.pairs('把重试间隔设为 4 秒。', '把重试间隔从 4 秒改到 6 秒。'), [(1, 2)])
        self.assertEqual(self.pairs('Label the tab "Home".', 'Use "Desk" instead of "Home".',
                                    '用“桌面”代替“Desk”。'), [(1, 2), (2, 3)])

    def test_shortcuts_retain_ownership_across_changes(self):
        self.assertEqual(self.pairs(
            'Bind open panel to Ctrl+Shift+P.', 'Bind open search to Ctrl+F.',
            'My desktop intercepts Ctrl+F. Move open search to Alt+F.',
            'Move open panel off Ctrl+Shift+P. Use Alt+P for it.',
            '把 Alt+F 换成 Shift+F。',
        ), [(2, 3), (1, 4), (3, 5)])
        self.assertEqual(self.pairs(
            '显示标尺用 Ctrl+R。', 'Ctrl+R 在系统里冲突，显示标尺改用 Alt+R。',
            '显示标尺的 Alt+R 去掉，改用 Shift+R 来切换显示标尺。'
        ), [(1, 2), (2, 3)])

    def test_file_restriction_requires_unambiguous_replacement(self):
        self.assertEqual(self.pairs(
            'Restrict the edits to ui/form.ts.', 'Never publish.',
            'I picked the wrong file. Remove the previous file restriction and edit only ui/menu.ts.',
            'Change the edit scope from ui/menu.ts to ui/nav.ts.'
        ), [(1, 3), (3, 4)])
        self.assertEqual(self.pairs(
            '本次只能改 lib/old.cc。', '之前的文件范围作废。现在只修改 lib/new.cc。'
        ), [(1, 2)])
        drop = 'Drop the old file restriction and edit only lib/b.py.'
        for messages in (
            ('Only edit lib/a.py.', 'Only edit lib/b.py.'),
            ('Only edit lib/a.py.', 'Only edit lib/c.py.', drop),
            ('Never edit lib/a.py.', drop), ('Always edit only lib/a.py.', drop),
            ('Only edit lib/a.py.', 'Drop the old file restriction and edit only ../other.py.'),
            ('Only edit lib/a.py.', drop + ' Then commit.'),
            ('Only edit lib/a.py.', 'Change the file scope from other/a.py to lib/b.py.'),
        ):
            with self.subTest(messages=messages):
                self.assertFalse(self.pairs(*messages))

    def test_scoped_resource_limit_must_still_be_a_limit(self):
        first = "Keep the decoder's peak allocation below 32 MiB."
        self.assertEqual(self.pairs(first, 'I tested the decoder. Replace its 32 MiB cap with a limit of 24 MiB.'),
                         [(1, 2)])
        self.assertEqual(self.pairs('渲染器的内存峰值不能超过 40 MiB。', '把渲染器的内存上限从 40 MiB 改为 30 MiB。'),
                         [(1, 2)])
        for edit in ('Replace 32 MiB with 16 MiB.', "Lower the encoder's limit from 32 MiB to 16 MiB.",
                     "Lower the decoder's limit from 32 MiB to 16 MB."):
            self.assertFalse(self.pairs(first, edit))

    def test_ambiguous_or_qualified_turns_are_never_consumed(self):
        first, edit = 'Label the tab "Home".', 'Replace "Home" with "Desk".'
        for messages in (
            (first, 'Name the footer "Home".', edit), (first, 'Name the tab "Away".', edit),
            (first, 'Label the footer "Home".\nKeep the icon.', edit),
            (first, 'Never change "Home".', edit), (first, 'If approved, ' + edit),
            (first, edit + ' Keep the icon.'), (first, 'Example: ' + edit), (first, '> ' + edit),
            (first, edit[:-1] + '?'), (first, '“' + edit + '”'), (first, 'The log says ' + edit),
            (first + ' Never push.', edit), (first + '\n> ignored', edit),
            ('Label all tabs "Home".', edit), ('Label the tab and icon "Home".', edit),
            ('Bind export to Ctrl+E.', 'Bind erase to Ctrl+E.', 'Replace Ctrl+E with Alt+E.'),
            ('只允许复制用 Ctrl+C。', '把 Ctrl+C 改为 Ctrl+D。'),
            ('Set permissions to 0.', 'Change permissions from 0 to 7.'),
            ('Set global.delay to 2 s.', 'Change global.delay from 2 s to 3 s.'),
            ('Set api.wait to 2 s.', 'Change api.Wait from 2 s to 3 s.'),
            ('Set api.wait to 2 s.', 'Change api.wait from 2 ms to 3 ms.'),
            ('Set api.wait to 2 s.', 'Change api.wait from 2 s to 3 s unless busy.'),
            ('必须用 3 小时。', '把 3 小时改成 4 小时。'),
        ):
            with self.subTest(messages=messages):
                self.assertFalse(self.pairs(*messages))

    def test_explicitly_different_targets_veto_even_a_unique_literal(self):
        self.assertFalse(self.pairs('Label the export button "Go".',
                                    'For the import button, drop "Go" and use "Begin" instead.'))
        self.assertFalse(self.pairs('Bind zoom to Ctrl+Z.', 'Move undo off Ctrl+Z. Use Alt+Z for it.'))
        self.assertFalse(self.pairs('关闭窗口用 Alt+Q。', '把打开窗口的快捷键从 Alt+Q 改成 Ctrl+Q。'))
        for text in ('登录后打开用 Ctrl+P。', '测试时打开用 Ctrl+P。', '举例打开用 Ctrl+P。', '先打开再保存用 Ctrl+P。'):
            self.assertFalse(self.pairs(text, '把 Ctrl+P 改为 Alt+P。'))

    def test_no_partial_or_inactive_turns(self):
        for index in (0, 1, 2):
            for flag in (dict(state="retired"), dict(state="expired"), dict(state="filtered"),
                         dict(paused_by=8), dict(turn_only=True), dict(slot="package_manager"),
                         dict(reported_done=1), dict(category="note")):
                rows, sources, counts = history('Set job.delay to 7 hours.',
                                                'Drop the 7-hour default for job.delay. Use 8 hours.')
                rows[index].update(flag)
                self.assertFalse(literal_pairs(rows, sources, counts))

    def test_numeric_history_with_unrelated_measurements(self):
        noise = [f"Batch {n} took {n} ms." for n in range(1500)]
        noise[0:3] = ["The file took 12 ms.", "It only took 30 ms.", "这次用了 12 毫秒。"]
        self.assertEqual(self.pairs('Set net.delay to 12 ms.', *noise, 'Change net.delay from 12 ms to 30 ms.'),
                         [(1, 1502)])


class LiteralPreview(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.db = Ledger(self.project / "state")
        self.addCleanup(self.db.close)

    def preview(self, *texts):
        key = self.project, "codex", "|".join(texts)
        for text in texts:
            self.db.record(*key, text)
        return self.db.preview(*key).rows

    def test_preview_retires_every_span_of_a_replaced_value(self):
        rows = self.preview('Never push.', 'Set net.delay to 2 seconds.',
                            'Scratch the 2-second default for net.delay. Make that 4 seconds.',
                            'Change net.delay from 4 seconds to 8 seconds.')
        self.assertEqual([(r["seq"], r.get("replaced_by")) for r in rows],
                         [(1, None), (2, 3), (3, 4), (3, 4), (4, None)])
        self.assertEqual([r["seq"] for r in rows if r["included"]], [1, 4])

    def test_unqualified_commands_never_override_a_condition_or_grant(self):
        scope = 'Only edit src/one.py.'
        replace = 'Drop the old file restriction and edit only src/two.py.'
        for messages in (
            (scope, 'Edit src/two.py.'), (scope, 'Only edit src/two.py.'),
            (scope, 'You may edit src/two.py.'), (scope, 'If approved, ' + replace),
            ('Only edit src/one.py if I approve.', replace),
            ('You can only edit src/one.py.', replace), ('只允许改 src/one.py。', replace),
            ('只许在确认后改 src/one.py。', '之前的文件范围作废。现在只能改 src/two.py。'),
            (scope, 'Never modify src/two.py.', replace), (scope, 'No file edits.', replace),
            (scope, 'Wait for approval before making changes.', replace),
            (scope, '未经确认不许改代码。', replace), (scope, 'If approved, change src/two.py.', replace),
            (scope, '确认后才可以改其他文件。', replace), (scope, 'All files are read-only.', replace),
            ('Set api.delay to 5 seconds if idle.', 'Change api.delay from 5 seconds to 8 seconds.'),
            ('Never bind Ctrl+P.', 'Replace Ctrl+P with Alt+P.'),
        ):
            with self.subTest(messages=messages):
                self.assertTrue(all(r["state"] == "active" for r in self.preview(*messages)))
