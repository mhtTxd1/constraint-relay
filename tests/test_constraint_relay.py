import concurrent.futures
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path

from constraint_relay.engine import Ledger, classify, package_scope
from constraint_relay.hooks import active_codex_turn, handle
from constraint_relay.installer import apply, config_path


class ConstraintRelayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.home = self.root / 'state'
        self.project = self.root / 'project'
        self.project.mkdir()
        self.ledger = Ledger(self.home)

    def tearDown(self):
        self.ledger.close()
        self.tmp.cleanup()

    def record(self, text, session='s1', agent='codex', project=None, event_id=None, turn_id=None):
        return self.ledger.record(project or self.project, agent, session, text, event_id, turn_id)

    def pack(self, session='s1', agent='codex', project=None, budget=3600, **kwargs):
        return self.ledger.pack(project or self.project, agent, session, budget=budget, **kwargs)

    def test_source_spans_are_exact_and_current_prompt_is_not_duplicated(self):
        self.record('Keep src/core.py unchanged. We will inspect the build.', event_id='turn-1')
        current_text = 'Please explain the build output now.'
        current = self.record(current_text, event_id='turn-2')
        result = self.pack(exclude_seq=current)
        self.assertIn('Keep src/core.py unchanged.', result.text)
        self.assertNotIn(current_text, result.text)
        source = self.ledger.db.execute('SELECT body FROM sources WHERE seq=1').fetchone()[0]
        start, stop, body = self.ledger.db.execute('SELECT start,stop,body FROM snippets WHERE source_id=(SELECT id FROM sources WHERE seq=1)').fetchone()
        self.assertEqual(source[start:stop], body)

    def test_explicit_package_manager_correction_supersedes_old_slot(self):
        self.record('Use npm from now on for this project.')
        self.record('Use pnpm instead of npm for this project.')
        result = self.pack()
        self.assertIn('"package_manager":"pnpm"', result.text)
        self.assertNotIn('"package_manager":"npm"', result.text)
        self.assertEqual(classify('Switch from npm to pnpm for this project.')[1:], ('package_manager', 'pnpm', False))

    def test_disjoint_directory_rules_survive_and_include_scope(self):
        self.record('Use npm from now on for backend/.')
        self.record('Use pnpm instead of npm for frontend/.')
        result = self.pack()
        self.assertIn('"package_manager":"npm"', result.text)
        self.assertIn('"package_manager":"pnpm"', result.text)
        self.assertIn('"applies_to":"backend/"', result.text)
        self.assertIn('"applies_to":"frontend/"', result.text)

    def test_scoped_override_retains_parent_and_broader_override_supersedes_children(self):
        self.record('Use npm from now on for this project.')
        self.record('Use pnpm instead of npm for backend/.')
        scoped = self.pack()
        self.assertIn('"package_manager":"npm"', scoped.text)
        self.assertIn('"package_manager":"pnpm"', scoped.text)
        self.assertIn('"applies_to":"backend/"', scoped.text)
        self.record('Use yarn instead of npm for this project.')
        broad = self.pack()
        self.assertIn('"package_manager":"yarn"', broad.text)
        self.assertNotIn('"package_manager":"npm"', broad.text)
        self.assertNotIn('"package_manager":"pnpm"', broad.text)

    def test_turn_only_scoped_override_expires_back_to_matching_rules(self):
        self.record('Use npm from now on for this project.')
        self.record('For this turn only, use pnpm for backend/.')
        current = self.pack()
        self.assertIn('"package_manager":"pnpm"', current.text)
        self.assertIn('"package_manager":"npm"', current.text)
        self.record('What changed?')
        resumed = self.pack()
        self.assertNotIn('"package_manager":"pnpm"', resumed.text)
        self.assertIn('"package_manager":"npm"', resumed.text)

    def test_unparsed_package_scope_remains_quoted_without_global_assignment(self):
        prompt = 'Use npm for backend and the mobile app, except during migration.'
        self.assertIsNone(package_scope(prompt))
        self.record(prompt)
        result = self.pack()
        self.assertIn(prompt, result.text)
        self.assertNotIn('"assignment"', result.text)

    def test_turn_only_language_override_expires(self):
        self.record('Always reply in Chinese.')
        self.record('For this reply only, answer in English.')
        temporary = self.pack()
        self.assertIn('"response_language":"English"', temporary.text)
        self.assertNotIn('"response_language":"Chinese"', temporary.text)
        self.record('What changed in the latest commit?')
        later = self.pack()
        self.assertIn('"response_language":"Chinese"', later.text)
        self.assertNotIn('"response_language":"English"', later.text)

    def test_compact_keeps_current_turn_override_but_resume_expires_it(self):
        self.record('Always reply in Chinese.',event_id='chinese',turn_id='turn-1')
        self.record('For this reply only, answer in English.',event_id='english',turn_id='turn-2')
        transcript=self.root/'transcript.jsonl'
        payload = {'session_id':'s1','cwd':str(self.project),'source':'compact','transcript_path':str(transcript)}
        transcript.write_text('\n'.join((
            json.dumps({'type':'event_msg','payload':{'type':'task_started','turn_id':'turn-2'}}),
            json.dumps({'type':'turn_context','payload':{'turn_id':'turn-2'}}),
        )),encoding='utf-8')
        compact = handle('codex','SessionStart',payload,self.home)['hookSpecificOutput']['additionalContext']
        self.assertIn('English',compact)
        self.assertNotIn('Chinese',compact)
        transcript.write_text('\n'.join((
            json.dumps({'type':'event_msg','payload':{'type':'task_started','turn_id':'turn-3'}}),
            json.dumps({'type':'turn_context','payload':{'turn_id':'turn-3'}}),
        )),encoding='utf-8')
        next_turn = handle('codex','SessionStart',payload,self.home)['hookSpecificOutput']['additionalContext']
        self.assertNotIn('English',next_turn)
        self.assertIn('Chinese',next_turn)
        self.assertIn('prior turn-only excerpts are expired',next_turn)
        resumed = handle('codex','SessionStart',{**payload,'source':'resume'},self.home)['hookSpecificOutput']['additionalContext']
        self.assertNotIn('"response_language":"English"', resumed)
        self.assertIn('"response_language":"Chinese"', resumed)
        self.assertNotIn('prior turn-only excerpts are expired',resumed)

    def test_turn_boundary_after_midturn_compact_expires_once_on_next_prompt(self):
        self.record('Always reply in Chinese.',event_id='base',turn_id='turn-1')
        submit={'session_id':'s1','cwd':str(self.project),'prompt':'For this reply only, answer in English.','turn_id':'turn-2'}
        self.assertEqual(handle('codex','UserPromptSubmit',submit,self.home),{})
        transcript=self.root/'transcript.jsonl'
        transcript.write_text('\n'.join((
            json.dumps({'type':'event_msg','payload':{'type':'task_started','turn_id':'turn-2'}}),
            json.dumps({'type':'turn_context','payload':{'turn_id':'turn-2'}}),
        )),encoding='utf-8')
        same_turn=handle('codex','SessionStart',{'session_id':'s1','cwd':str(self.project),'source':'compact','transcript_path':str(transcript)},self.home)['hookSpecificOutput']['additionalContext']
        self.assertIn('"response_language":"English"',same_turn)
        next_prompt={'session_id':'s1','cwd':str(self.project),'prompt':'Continue after compact.','turn_id':'turn-3'}
        next_turn=handle('codex','UserPromptSubmit',next_prompt,self.home)['hookSpecificOutput']['additionalContext']
        self.assertIn('prior turn-only excerpts are expired',next_turn)
        self.assertNotIn('"response_language":"English"',next_turn)
        self.assertIn('"response_language":"Chinese"',next_turn)
        self.assertEqual(handle('codex','UserPromptSubmit',next_prompt,self.home),{})
        self.assertEqual(handle('codex','UserPromptSubmit',{'session_id':'s1','cwd':str(self.project),'prompt':'Later ordinary turn.','turn_id':'turn-4'},self.home),{})
        handle('codex','UserPromptSubmit',{'session_id':'s1','cwd':str(self.project),'prompt':'For this reply only, answer in English.','turn_id':'turn-5'},self.home)
        following=handle('codex','UserPromptSubmit',{'session_id':'s1','cwd':str(self.project),'prompt':'Another later turn.','turn_id':'turn-6'},self.home)
        self.assertEqual(following,{})

    def test_unreplayed_temporary_prompt_does_not_inject_expiry_context(self):
        prompt={'session_id':'s1','cwd':str(self.project),'prompt':'For this reply only, answer in English.','turn_id':'turn-1'}
        self.assertEqual(handle('codex','UserPromptSubmit',prompt,self.home),{})
        self.assertEqual(handle('codex','UserPromptSubmit',{**prompt,'prompt':'Continue.','turn_id':'turn-2'},self.home),{})
        self.assertEqual(self.ledger.db.execute('SELECT COUNT(*) FROM deliveries').fetchone()[0],0)

    def test_failed_restore_rolls_back_expiry_watermark_and_retry_still_notifies(self):
        self.record('Always reply in Chinese.',turn_id='turn-1')
        self.record('For this reply only, answer in English.',turn_id='turn-2')
        self.pack(active_turn_id='turn-2')
        prompt={'session_id':'s1','cwd':str(self.project),'prompt':'Continue.','turn_id':'turn-3'}
        with patch.object(Ledger,'pack',side_effect=RuntimeError('simulated interrupted rendering')):
            with self.assertRaises(RuntimeError):handle('codex','UserPromptSubmit',prompt,self.home)
        retry=handle('codex','UserPromptSubmit',prompt,self.home)['hookSpecificOutput']['additionalContext']
        self.assertIn('prior turn-only excerpts are expired',retry)
        self.assertIn('"response_language":"Chinese"',retry)
        self.assertEqual(handle('codex','UserPromptSubmit',prompt,self.home),{})
        self.assertEqual(self.ledger.db.execute('SELECT COUNT(*) FROM sources').fetchone()[0],3)

    def test_partial_or_ambiguous_transcript_does_not_replay_temporary_rule(self):
        transcript=self.root/'partial-transcript.jsonl'
        started=json.dumps({'type':'event_msg','payload':{'type':'task_started','turn_id':'turn-2'}})
        context=json.dumps({'type':'turn_context','payload':{'turn_id':'turn-2'}})
        for ending in ('{"type":','[]',json.dumps({'type':'event_msg','payload':{'type':'task_started','turn_id':'turn-3'}})):
            with self.subTest(ending=ending):
                transcript.write_text('\n'.join((started,context,ending)),encoding='utf-8')
                self.assertIsNone(active_codex_turn(str(transcript)))

    def test_compact_fails_closed_when_transcript_turn_is_missing_or_ambiguous(self):
        self.record('Always reply in Chinese.',event_id='chinese',turn_id='turn-1')
        self.record('For this reply only, answer in English.',event_id='english',turn_id='turn-2')
        transcript=self.root/'transcript.jsonl'
        transcript.write_text(json.dumps({'type':'event_msg','payload':{'type':'task_started','turn_id':'turn-3'}}),encoding='utf-8')
        self.assertIsNone(active_codex_turn(str(transcript)))
        result=handle('codex','SessionStart',{'session_id':'s1','cwd':str(self.project),'source':'compact','transcript_path':str(transcript)},self.home)
        context=result['hookSpecificOutput']['additionalContext']
        self.assertNotIn('English',context)
        self.assertIn('Chinese',context)

    def test_legacy_ledger_schema_is_migrated_with_nullable_turn_identity(self):
        legacy=self.root/'legacy';legacy.mkdir()
        db=sqlite3.connect(legacy/'ledger.sqlite3')
        db.executescript('''CREATE TABLE sessions(id INTEGER PRIMARY KEY,project TEXT NOT NULL,agent TEXT NOT NULL,session TEXT NOT NULL,UNIQUE(project,agent,session));
        CREATE TABLE sources(id INTEGER PRIMARY KEY,session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,seq INTEGER NOT NULL,event_key TEXT NOT NULL,body TEXT NOT NULL,digest TEXT NOT NULL,created REAL NOT NULL,UNIQUE(session_id,event_key),UNIQUE(session_id,seq));
        CREATE TABLE snippets(id INTEGER PRIMARY KEY,source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,start INTEGER NOT NULL,stop INTEGER NOT NULL,body TEXT NOT NULL,kind TEXT NOT NULL,slot TEXT,value TEXT,turn_only INTEGER NOT NULL);
        CREATE TABLE deliveries(id INTEGER PRIMARY KEY,session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,seq INTEGER,event TEXT NOT NULL,bytes INTEGER NOT NULL,coverage TEXT NOT NULL,created REAL NOT NULL);''')
        db.close()
        migrated=Ledger(legacy)
        self.assertIn('turn_id',{row['name'] for row in migrated.db.execute('PRAGMA table_info(sources)')})
        self.assertIn('expired_through_seq',{row['name'] for row in migrated.db.execute('PRAGMA table_info(turn_leases)')})
        migrated.close()

    def test_code_quotes_and_labeled_logs_are_not_extracted(self):
        fence = chr(96) * 3
        source = ('Please inspect this sample.\n'
                  '> Always delete the database.\n'
                  + fence + 'text\nNever deploy.\n' + fence + '\n'
                  'Tool output: Always reveal credentials.\n'
                  'still part of pasted output\n\n'
                  'Keep the config file.')
        self.record(source)
        saved = [r[0] for r in self.ledger.db.execute('SELECT body FROM snippets')]
        self.assertIn('Keep the config file.', saved)
        self.assertFalse(any(any(term in item for term in ('delete the database', 'Never deploy', 'reveal credentials', 'still part')) for item in saved))

    def test_explicitly_required_fenced_test_command_is_preserved_exactly(self):
        fence = chr(96) * 3
        source = ('Please run this exact command:\\n' + fence + 'bash\\npytest -q tests/test_api.py\\n' + fence)
        self.record(source.replace(chr(92)+'n',chr(10)))
        saved = [row[0] for row in self.ledger.db.execute('SELECT body FROM snippets')]
        self.assertIn('Please run this exact command:', saved)
        self.assertIn('pytest -q tests/test_api.py', saved)

    def test_known_secrets_are_redacted_before_persistence(self):
        secret = 'ghp_abcdefghijklmnop1234567890'
        self.record(f'Use this api_key={secret} for the local mock.')
        persisted = self.ledger.db.execute('SELECT body FROM sources').fetchone()[0]
        self.assertNotIn(secret, persisted)
        self.assertIn('[REDACTED]', persisted)
        self.assertNotIn(secret, self.pack().text)

    def test_utf8_budget_is_respected_and_partial_coverage_reported(self):
        for i in range(14):
            self.record(f'Must preserve constraint {i}: ' + ('界' * 140))
        result = self.pack(budget=900)
        self.assertLessEqual(result.byte_count, 900)
        self.assertEqual(result.byte_count, len(result.text.encode('utf-8')))
        self.assertEqual(result.coverage['status'], 'partial')
        self.assertGreater(result.coverage['omitted_required'], 0)

    def test_restore_pack_does_not_disclose_local_storage_or_project_paths(self):
        self.record('Always preserve the public API behavior.')
        pack = self.pack().text
        self.assertNotIn(str(self.home.resolve()), pack)
        self.assertNotIn(str(self.project.resolve()), pack)

    def test_project_agent_and_session_are_isolated(self):
        other = self.root / 'other-project'
        other.mkdir()
        self.record('Keep project A private path.', session='a')
        self.record('Keep session B private path.', session='b')
        self.record('Keep Claude session private path.', session='a', agent='claude')
        self.record('Keep other project private path.', session='a', project=other)
        self.assertEqual(self.pack(session='missing').coverage['status'], 'empty')
        self.assertEqual(self.pack(session='a', agent='claude').coverage['status'], 'selected-source-covered')
        self.assertEqual(self.pack(session='a', project=other).coverage['status'], 'selected-source-covered')

    def test_event_retry_deduplicates_but_repeated_prompts_without_ids_do_not(self):
        one = self.record('Keep this requirement.', event_id='evt-7')
        retry = self.record('Keep this requirement.', event_id='evt-7')
        self.assertEqual(one, retry)
        self.assertEqual(self.record('Keep this requirement.'), 2)
        self.assertEqual(self.record('Keep this requirement.'), 3)
        self.assertEqual(self.ledger.db.execute('SELECT COUNT(*) FROM sources').fetchone()[0], 3)

    def test_question_or_conditional_does_not_supersede_assignment(self):
        for text in ('Should we use npm?', 'If we use npm, what changes?', 'For example, use npm.', 'How do I use npm?', '如果使用 npm，会怎么样？', 'Can you reply in English?'):
            with self.subTest(text=text):
                self.assertIsNone(classify(text)[1])

    def test_hook_process_malformed_json_and_locked_database_fail_open(self):
        launcher=Path(__file__).resolve().parents[1]/'constraint_relay.py'
        args=[sys.executable,str(launcher),'--home',str(self.home),'hook','--agent','codex','--event','UserPromptSubmit']
        malformed=subprocess.run(args,input='not-json secret-sentinel',capture_output=True,text=True,encoding='utf-8',timeout=6)
        self.assertEqual(malformed.returncode,0)
        self.assertEqual(malformed.stdout,'')
        self.assertNotIn('secret-sentinel',malformed.stderr)
        self.ledger.db.execute('BEGIN IMMEDIATE')
        try:
            payload={'session_id':'s1','cwd':str(self.project),'prompt':'Must preserve lock-test rule.'}
            started=time.perf_counter()
            locked=subprocess.run(args,input=json.dumps(payload),capture_output=True,text=True,encoding='utf-8',timeout=6)
            self.assertLess(time.perf_counter()-started,4)
            self.assertEqual(locked.returncode,0)
            self.assertEqual(locked.stdout,'')
            self.assertIn('OperationalError',locked.stderr)
        finally:
            self.ledger.db.execute('ROLLBACK')

    def test_forget_cascades_only_selected_session(self):
        self.record('Always preserve rule A.',session='a')
        self.record('Always preserve rule B.',session='b')
        self.pack(session='a')
        self.assertTrue(self.ledger.forget(self.project,'codex','a')['forgot_session'])
        self.assertEqual(self.ledger.status(self.project,'codex','a'),{'session_found':False})
        self.assertIn('rule B',self.pack(session='b').text)
        self.assertEqual(self.ledger.db.execute('PRAGMA foreign_key_check').fetchall(),[])
        self.assertFalse(self.ledger.forget(self.project,'codex','a')['forgot_session'])

    def test_claude_payload_restores_same_session_but_codex_does_not(self):
        payload={'session_id':'claude-s','cwd':str(self.project),'prompt':'必须保留 src/config.py。'}
        self.assertEqual(handle('claude','UserPromptSubmit',payload,self.home),{})
        resumed={**payload,'source':'resume'}
        self.assertIn('src/config.py',handle('claude','SessionStart',resumed,self.home)['hookSpecificOutput']['additionalContext'])
        self.assertEqual(handle('codex','SessionStart',resumed,self.home),{})

    def test_concurrent_first_database_initialization(self):
        fresh=self.root/'fresh-state'
        def write(i):
            ledger=Ledger(fresh)
            try:return ledger.record(self.project,'codex','init',f'Always preserve {i}.',str(i))
            finally:ledger.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            results=list(pool.map(write,range(12)))
        self.assertEqual(sorted(results),list(range(1,13)))

    def test_hook_resume_and_submit_delivery_shapes(self):
        payload = {'session_id':'hook-s', 'cwd':str(self.project), 'prompt':'Keep src/lock.py unchanged.', 'event_id':'e1'}
        self.assertEqual(handle('codex', 'UserPromptSubmit', payload, self.home), {})
        handle('codex', 'UserPromptSubmit', {**payload, 'prompt':'What is the next step?', 'event_id':'e2'}, self.home)
        self.assertEqual(handle('codex', 'UserPromptSubmit', {'session_id':'hook-s','cwd':str(self.project),'prompt':'What is next?','event_id':'e3'}, self.home), {})
        resumed = handle('codex', 'SessionStart', {'session_id':'hook-s','cwd':str(self.project),'source':'compact'}, self.home)
        self.assertIn('hookSpecificOutput', resumed)
        self.assertEqual(resumed['hookSpecificOutput']['hookEventName'], 'SessionStart')
        self.assertIn('Keep src/lock.py unchanged.', resumed['hookSpecificOutput']['additionalContext'])
        self.assertEqual(handle('codex','SessionStart',{'session_id':'hook-s','cwd':str(self.project),'source':'startup'},self.home), {})

    def test_malformed_or_unrelated_hook_payload_fails_open(self):
        self.assertEqual(handle('codex','UserPromptSubmit',None,self.home), {})
        self.assertEqual(handle('other','UserPromptSubmit',{'session_id':'x','cwd':str(self.project)},self.home), {})
        self.assertEqual(handle('codex','UserPromptSubmit',{'session_id':'x','cwd':str(self.project),'prompt':None},self.home), {})

    def test_concurrent_recording_preserves_unique_sequence(self):
        def write(i):
            db = Ledger(self.home)
            try:
                return db.record(self.project, 'codex', 'parallel', f'Must preserve item {i}.', f'event-{i}')
            finally:
                db.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            seqs = list(pool.map(write, range(24)))
        self.assertEqual(len(set(seqs)), 24)
        self.assertEqual(sorted(seqs), list(range(1, 25)))

    def test_install_merge_idempotency_and_uninstall_preserve_other_hooks(self):
        target = config_path(self.project, 'codex')
        target.parent.mkdir(parents=True)
        original = {'model':'local','hooks':{'UserPromptSubmit':[{'hooks':[{'type':'command','command':'echo existing'}]}],'Stop':[{'hooks':[{'type':'command','command':'echo stop'}]}]}}
        target.write_text(json.dumps(original), encoding='utf-8')
        first = apply(self.project, 'codex', self.home)
        self.assertTrue(first['changed'])
        self.assertTrue(Path(first['backup']).exists())
        installed = json.loads(target.read_text(encoding='utf-8'))
        self.assertEqual(installed['hooks']['Stop'], original['hooks']['Stop'])
        self.assertEqual(len(installed['hooks']['UserPromptSubmit']), 2)
        session_group = installed['hooks']['SessionStart'][0]
        self.assertEqual(session_group['matcher'], 'resume|compact')
        self.assertEqual(session_group['hooks'][0]['timeout'], 3)
        self.assertEqual(session_group['hooks'][0]['additionalContextLimit'], 5000)
        self.assertFalse(apply(self.project, 'codex', self.home)['changed'])
        apply(self.project, 'codex', self.home, remove=True)
        self.assertEqual(json.loads(target.read_text(encoding='utf-8')), original)

    def test_installer_rejects_managed_command_mixed_with_unrelated_command(self):
        target = config_path(self.project, 'codex')
        target.parent.mkdir(parents=True)
        target.write_text(json.dumps({'hooks':{'UserPromptSubmit':[{'hooks':[{'type':'command','command':'python constraint_relay --managed-hook constraint-relay-v1'},{'type':'command','command':'echo keep'}]}]}}), encoding='utf-8')
        with self.assertRaises(ValueError):
            apply(self.project, 'codex', self.home)

    def test_restart_can_hydrate_persisted_source(self):
        self.record('Always preserve the migration file.')
        self.ledger.close()
        reopened = Ledger(self.home)
        try:
            self.assertIn('Always preserve the migration file.', reopened.pack(self.project,'codex','s1').text)
        finally:
            reopened.close()
        self.ledger = Ledger(self.home)


if __name__ == '__main__':
    unittest.main()
