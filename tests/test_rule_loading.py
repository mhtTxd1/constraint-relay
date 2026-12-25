"""Exercise the same process from its first plain request through later edits."""
from pathlib import Path
import subprocess
import sys
import unittest


class RuleLoading(unittest.TestCase):
    def test_load_only_the_rules_needed_by_the_session(self):
        script = """
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, str(Path.cwd()))
from constraint_relay.engine import Ledger
from constraint_relay.literals import _pattern

with TemporaryDirectory() as tmp, closing(Ledger(Path(tmp) / 'relay')) as db:
    key = Path(tmp), 'codex', 'temporary'
    def append(text):
        db.record(*key, text)
        return db.preview(*key).rows

    append('Write the travel summary.')
    append('Also include a map of the city.')
    assert 'constraint_relay.redirects' not in sys.modules
    assert not _pattern.cache_info().currsize
    # Completion reports need matching helpers even with no cancellation cue.
    result = append("I've written the travel summary on my own.")
    assert result[0].get('replaced_by') == 3, result
    assert 'constraint_relay.redirects' in sys.modules
    append('Set net.delay to 2 seconds.')
    result = append('Change net.delay from 2 seconds to 8 seconds.')
    assert any(r['seq'] == 4 and r.get('replaced_by') == 5 for r in result), result
    size = _pattern.cache_info().currsize
    assert 0 < size <= 10
    append('Set net.delay to 9 seconds.')
    assert _pattern.cache_info().currsize == size
"""
        task = subprocess.run([sys.executable, "-IBS", "-X", "utf8", "-c", script],
                              cwd=Path(__file__).resolve().parents[1], capture_output=True,
                              timeout=30, encoding="utf-8")
        self.assertEqual(task.returncode, 0, task.stderr)
