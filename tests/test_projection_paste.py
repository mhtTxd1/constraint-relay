"""Pasting either receipt format cannot reissue the historical user's words."""
from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from constraint_relay import engine
from constraint_relay.brief import EXPIRY, HEADER, WITHHELD
from constraint_relay.engine import Ledger, clauses, redact, safe_json
from constraint_relay.projection import project


def receipts(last, *notices, first="A.", **metadata):
    rows = [dict(turn=i, quote=q) for i, q in enumerate((first, "B.", "C.", "D.", "E."), 1)]
    rows.append(dict(turn=6, quote=last, **metadata))
    standard = "\n".join([HEADER, *notices, *map(safe_json, rows)])
    compact = project(standard)
    assert compact != standard
    return standard, compact


NOTE = "Translate build and reply in Chinese!"
TAIL = ["Use yarn.", "Reply in English.", "Only edit docs.", "Never publish."]


class ProjectionPasteTests(unittest.TestCase):
    def check(self, text, *expected):
        spans = clauses(text)
        self.assertEqual([s[2] for s in spans], list(expected))
        for start, stop, quote, *_ in spans:
            self.assertEqual(text[start:stop], quote)
        return spans

    def test_wrapper_and_quoted_note_cannot_become_a_new_assignment(self):
        for wire in receipts(NOTE, kind="note"):
            for left, right in (('"', '"'), ("'", "'"), ("`", "`"), ("“", "”"), ("‘", "’"),
                                ("「", "」"), ("『", "』"), ("＂", "＂"), ("«", "»")):
                with self.subTest(wrapper=left, size=len(wire)):
                    self.check(left + wire + right)
                    self.check("Keep notes. Translate " + left + wire + right + ". Use yarn.",
                               "Keep notes.", "Use yarn.")
                    self.check("翻译" + left + "\n" + wire + "\n" + right + "。请用英文回答。",
                               "请用英文回答。")

    def test_escaped_strings_notices_and_nested_subject_are_data(self):
        note = 'Old "example".\nUse bun.\nNever publish.\nEnd\\'
        for wire in receipts(NOTE, EXPIRY, WITHHELD, "Partial. Check rules.",
                             "[Check scope: #6 vs #1. No guessing.]", first=note,
                             kind="change", subject=dict(turn=1, quote="Old。请用中文回答。")):
            for data in (wire, wire.replace(r"\n", "\r\n"), safe_json({"text": wire}),
                         json.dumps({"pack": {"text": wire}}, ensure_ascii=False, indent=2)):
                with self.subTest(length=len(data)):
                    self.check('Translate "' + data + '"\r\nUse yarn.', "Use yarn.")
                    self.check("Keep notes.\n" + data + " Never publish.", "Keep notes.", "Never publish.")
            self.check(wire + '\nTranslate "' + wire + '"\nUse yarn.', "Use yarn.")
            self.check("Please translate " + safe_json(wire) + "\nUse yarn.", "Use yarn.")
            self.check('“"' + wire + '"”，Use yarn.', "Use yarn.")
            self.check('Previous prompt example, for reference only.\nTranslate "' + wire + '"\nUse yarn.',
                       "Use yarn.")
            self.check('Translate "~~~json\n' + wire + '\n~~~"\nUse yarn.', "Use yarn.")
            self.check(wire + '"\nUse yarn.', "Use yarn.")

    def test_json_examples_and_real_commands_around_the_receipt(self):
        for text in ('Never delete {"text":"example"} or {"text":"a"} here.',
                     'Translate ‘{"text":"Use bun."}’.', 'Keep {"x":1} unchanged.'):
            self.check(text, text)
        for wire in receipts(NOTE, kind="note"):
            self.check(wire + ' Never print "}" characters.', 'Never print "}" characters.')
            self.check('Never publish. "' + wire + '" Please run:\n~~~sh\ncheck docs\n~~~',
                       "Never publish.", "Please run:", "check docs")
            self.check(wire + "\n~~~text\nUse bun.\n~~~\nUse yarn.", "Use yarn.")
            self.check("Please run:\n~~~text\n" + wire + "\n~~~\nUse yarn.", "Please run:", "Use yarn.")
            self.check("Translate: " + wire.partition("\n")[2] + " Use yarn.", "Use yarn.")
            self.check('Translate "> ' + wire.replace("\n", "\n> ") + '"\nUse yarn.', "Use yarn.")

    def test_attached_delimiters_cannot_hide_a_genuine_suffix(self):
        for wire in (HEADER, HEADER + "\n" + EXPIRY, *receipts(NOTE, kind="note")):
            for data in (wire, 'Translate "' + wire + '"', safe_json(wire)):
                spans = self.check(data + ", Use yarn.", "Use yarn.")
                self.assertEqual(spans[0][5], "yarn")
                self.check(data + "：请用英文回答。", "请用英文回答。")
                self.check(data + ". Never publish.", "Never publish.")
                self.check(data + ".env stays local.", ".env stays local.")

    def test_markdown_quoting_only_lf_and_literal_unicode_breaks(self):
        for sep in ("\x85", "\u2028", "\u2029"):
            first = sep.join(["example", "Never publish.", "Use bun.", "end"])
            for wire in receipts(NOTE, first=first, kind="note"):
                for prefix in ("> ", "  >> "):
                    with self.subTest(sep=repr(sep), prefix=prefix, size=len(wire)):
                        msg = prefix + wire.replace("\n", "\n" + prefix) + "\nNever publish."
                        spans = self.check(msg, "Never publish.")
                        self.assertEqual(spans[0][0], msg.rindex("Never publish."))
                indented = "prompt: |-\n  " + wire.replace("\n", "\n  ")
                self.check(indented + "\nUse yarn.", "Use yarn.")
                self.check("> " + safe_json({"data": wire}) + "\nUse yarn.", "Use yarn.")
                self.check("prompt: |-\n  " + safe_json(wire) + "\nUse yarn.", "Use yarn.")
                self.check('{"text":"cut off\n' + wire + "\nUse bun.\nNever push.", "Never push.")
                self.check('Translate "' + wire + "\nUse bun.\nNever push.", "Never push.")

    def test_masked_separator_cannot_swallow_new_directives_or_revive_old_ones(self):
        for metadata in (dict(kind="rule"), dict(kind="note", scope="turn-only"),
                         dict(subject=dict(turn=1, quote="Output format"))):
            for wire in receipts("Never set DB_PASS=", first="old\u2028Never publish.\u2028end", **metadata):
                structured = {"sources": [json.loads(line) for line in wire.split("\n")[1:]]}
                for data in (wire, safe_json(structured), 'Translate "' + wire + '"'):
                    with self.subTest(metadata=metadata, length=len(data)):
                        clean = redact(data + "\n" + "\n".join(TAIL))
                        spans = self.check(clean, *TAIL)
                        self.assertEqual(spans[-1][0], clean.rindex(TAIL[-1]))
                        self.assertEqual([s[5] for s in spans if s[4]], ["yarn", "English"])

    def test_cut_paste_does_not_salvage_a_prohibition_inside_a_json_string(self):
        for sep in ("\x85", "\u2028", "\u2029"):
            old = sep.join(["old", "Never publish.", "Use bun.", "end"])
            for wire in receipts(old, first=old, kind="rule"):
                with self.subTest(sep=repr(sep), size=len(wire)):
                    self.check(wire[:-1])
                    self.check(wire[:-1] + "\nUse yarn.\nNever push.", "Never push.")
        for wire in receipts(NOTE, kind="note"):
            self.check(wire.split("A.", 1)[1] + "\nUse yarn.", "Use yarn.")
        for wire in receipts("Story! Never publish. End!", kind="note"):
            following = 'Translate "' + wire.partition("\n")[2] + '"'
            self.check('{"text":"cut off\n' + following + "\nUse bun.\nNever push.", "Never push.")

    def test_cuts_at_each_character_of_a_recognizable_receipt(self):
        first = "old\u2028Never publish.\u2028Use bun.\u2028end"
        for wire in receipts(NOTE, first=first, kind="note"):
            for pos in range(len(wire)):
                for part in (wire[:pos], wire[pos:]):
                    captured = clauses(part)
                    self.assertFalse(any(s[4] or s[2] == "Never publish." for s in captured),
                                     (repr(part[:40]), captured))
            clipped = wire[wire.index("old\u2028"):]
            self.check(clipped + "\nUse yarn.", "Use yarn.")
            self.check("Keep docs.\n" + clipped + "\nUse yarn.", "Keep docs.", "Use yarn.")
            self.check(clipped + " \t\r\nNever push.", "Never push.")
            self.assertTrue(engine.needs_reparse(wire[wire.index("reply in Chinese!"):]))

    def test_expanded_quote_can_create_a_false_record_end(self):
        for closer in ('"}', '"]]}'):
            first = "sample" + closer + " Use bun. Reply in Chinese. end"
            for wire in receipts("Last.", first=first):
                self.check(wire + "\nUse yarn.", "Use yarn.")
                self.check(wire.replace(r'\"', '"') + "\nNever push.", "Never push.")

    def test_capture_preserves_masked_source_and_exact_offsets(self):
        with TemporaryDirectory() as root, closing(Ledger(root)) as db:
            for i, wire in enumerate(receipts("不要填写密码=", first="旧例\u2029禁止发布。\u2029完", kind="rule")):
                key = root, "offline", str(i)
                db.record(*key, "Use npm.")
                message = wire + "\r\n" + "\r\n".join(TAIL)
                db.record(*key, message, capture=True)
                clean = redact(message)
                source = db.db.execute("SELECT body FROM sources ORDER BY id DESC LIMIT 1").fetchone()[0]
                self.assertEqual(source, clean)
                with patch.object(engine, "clauses", side_effect=AssertionError("already indexed")):
                    view = db.preview(*key)
                self.assertEqual([r["body"].strip() for r in view.rows if r["state"] == "active"], TAIL)
                stored = db.db.execute("SELECT start,stop,body FROM snippets WHERE source_id="
                                       "(SELECT max(id) FROM sources) ORDER BY start")
                self.assertEqual(list(map(tuple, stored)), [(clean.rindex(q), clean.rindex(q) + len(q), q)
                                                            for q in TAIL])
                for row in view.rows:
                    if row["seq"] == 2:
                        self.assertEqual(clean[row["start"]:row["stop"]], row["body"])

    def test_older_span_revision_is_repaired_only_in_the_read_snapshot(self):
        with TemporaryDirectory() as root:
            home = Path(root) / "state"
            key = root, "offline", "old"
            wire = receipts(NOTE, kind="note")[1]
            msg = 'Translate "' + wire + '"\nNever publish.'
            stale = "reply in Chinese!"
            start = msg.index(stale)
            with closing(Ledger(home)) as db:
                db.record(*key, "Reply in English.")
                with patch.object(engine, "SPAN_RULES", 1), patch.object(engine, "clauses", return_value=[
                        (start, start + len(stale), stale, "request", "response_language", "Chinese", False)]):
                    db.record(*key, msg)
                before = db.db.total_changes
                self.assertNotIn(stale, db.preview(*key).pack.text)
                self.assertEqual(db.db.total_changes, before)
                self.assertEqual(db.db.execute("SELECT revision FROM span_versions").fetchone()[0], 1)
            with Ledger.inspect(home) as db:
                view = db.preview(*key)
                self.assertEqual([r["body"] for r in view.rows], ["Reply in English.", "Never publish."])
                self.assertEqual(view.rows[-1]["start"], msg.rindex("Never publish."))
                self.assertEqual(db.db.total_changes, 0)
                self.assertEqual(db.db.execute("SELECT body FROM snippets ORDER BY id DESC LIMIT 1").fetchone()[0],
                                 stale)
                self.assertEqual(db.db.execute("SELECT value FROM extractor_meta WHERE key='version'").fetchone()[0], 3)
