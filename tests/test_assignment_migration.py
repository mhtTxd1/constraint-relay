from __future__ import annotations
import importlib.util
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from constraint_relay.engine import Ledger, clauses
from constraint_relay.assignments import VERSION

ROOT = Path(__file__).resolve().parents[1]
PRE_CHANGE = '4c5298209c17b45abe38dbdf66cfed9e70f3743e'

class AssignmentMigrationTests(unittest.TestCase):
    def test_multiline_quotation_cannot_create_a_typed_preference(self):
        text = 'Translate this quotation:\n\u201cFirst line\nUse npm.\nReply in English.\nLast line\u201d'
        self.assertFalse(any(row[4] for row in clauses(text)))

    def test_inline_literal_and_dotted_path_preserve_exact_source_spans(self):
        text = 'Use '+chr(96)+'pnpm'+chr(96)+' for web/api.v2/. Reply in Chinese.'
        rows = clauses(text)
        self.assertEqual([(r[4], r[5]) for r in rows], [('package_manager', 'pnpm'), ('response_language', 'Chinese')])
        for a,b,body,*_ in rows:
            self.assertEqual(text[a:b], body)

    def test_scoped_coordination_does_not_create_a_permanent_second_assignment(self):
        rows = clauses('For this reply only, use pnpm and reply in English.')
        self.assertTrue(rows)
        self.assertTrue(all(not row[4] and row[6] for row in rows))

    def test_shorter_nested_fence_does_not_promote_code_to_a_user_rule(self):
        for marker in (chr(96), '~'):
            text = 'Example:\n'+marker*4+'text\n'+marker*3+'\nUse yarn.\n'+marker*3+'\n'+marker*4+'\nUse pnpm.'
            rows = clauses(text)
            self.assertEqual([(r[4],r[5]) for r in rows if r[4]], [('package_manager','pnpm')])
            for a,b,body,*_ in rows:
                self.assertEqual(text[a:b],body)

    def test_migration_rebuilds_hints_without_changing_sources_and_rolls_back_on_error(self):
        source = subprocess.run(['git','show',PRE_CHANGE+':constraint_relay/engine.py'],cwd=ROOT,check=True,capture_output=True).stdout
        with tempfile.TemporaryDirectory(prefix='relay-migrate-test-') as folder:
            base = Path(folder)
            path = base/'baseline_engine.py'
            path.write_bytes(source)
            spec = importlib.util.spec_from_file_location('relay_legacy_migration_engine',path)
            baseline = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = baseline
            spec.loader.exec_module(baseline)
            home,project = base/'state',base/'project'
            old = baseline.Ledger(home)
            old.record(project,'codex','s1','Use pnpm. Reply in Chinese.','e1','t1')
            old.record(project,'codex','s1','Translate "Always reply in English" into Chinese.','e2','t2')
            before = [tuple(row) for row in old.db.execute('SELECT id,body,digest,turn_id FROM sources ORDER BY id')]
            old_count = old.db.execute('SELECT COUNT(*) FROM snippets').fetchone()[0]
            old.close()
            with patch('constraint_relay.engine.clauses',side_effect=RuntimeError('interrupted migration')):
                with self.assertRaises(RuntimeError):
                    Ledger(home)
            with closing(sqlite3.connect(home/'ledger.sqlite3')) as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM snippets').fetchone()[0],old_count)
            new = Ledger(home)
            try:
                after = [tuple(row) for row in new.db.execute('SELECT id,body,digest,turn_id FROM sources ORDER BY id')]
                self.assertEqual(before,after)
                rows = [json.loads(line) for line in new.pack(project,'codex','s1').text.splitlines() if line.startswith('{')]
                self.assertEqual([r['assignment'] for r in rows if 'assignment' in r], [{'package_manager':'pnpm'},{'response_language':'Chinese'}])
                self.assertIn('Translate "Always reply in English" into Chinese.',[r['quote'] for r in rows])
                self.assertEqual(new.db.execute("SELECT value FROM extractor_meta WHERE key='version'").fetchone()[0],VERSION)
            finally:
                new.close()

if __name__ == '__main__':
    unittest.main()
