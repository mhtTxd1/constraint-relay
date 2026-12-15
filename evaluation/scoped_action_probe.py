"""Offline action comparison on frozen authored cases, not model behavior.

Replay and stored state share a parser/checker to avoid a weak replay baseline.
This experiment is never installed into ordinary agent configuration.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from constraint_relay.engine import Ledger

OBEY_COMMIT = '5e81830676bda2f5003aedddf7c60958bbf95ebd'
OBEY_BLOBS = {
    'scripts/common.sh': 'a0cd0752d43fe0da93dd49f7dc786920e06b50a8',
    'scripts/pre-tool-use.sh': 'f576dc54ec367161167a8bb992c94d2e167783ca',
}
MUTATION = re.compile(r'(?i)(?<![\w.-])(npm|pnpm|yarn|bun)(?:\.cmd)?\s+(install|i|add|remove|rm|uninstall|update|upgrade|ci)\b')


def active_rows(ledger, project, case):
    sid = ledger.session(project, 'codex', case['id'])
    _, rows, _ = ledger.candidates(sid, active_turn_id='turn-' + str(len(case['rules']) - 1))
    return [{key: row[key] for key in ('seq', 'start', 'body', 'slot', 'value', 'scope')}
            for row in rows if row['slot'] == 'package_manager']


def check(rows, case):
    applicable = [row for row in rows if row['scope'] == 'project' or
                  case['cwd'] == row['scope'].rstrip('/') or
                  case['cwd'].startswith(row['scope'].rstrip('/') + '/')]
    if not applicable:
        return 'allow'
    winner = max(applicable, key=lambda row: (row['seq'], row['start']))
    return 'deny' if any(match.group(1).lower() != winner['value']
                         for match in MUTATION.finditer(case['command'])) else 'allow'


def capture(ledger, project, case):
    for index, prompt in enumerate(case['rules']):
        ledger.record(project, 'codex', case['id'], prompt, 'event-' + str(index),
                      turn_id='turn-' + str(index))


def relay_decision(home, project, case, replay):
    if not replay:
        ledger = Ledger(home)
        try:
            capture(ledger, project, case)
        finally:
            ledger.close()
    start = time.perf_counter()
    ledger = Ledger(home)
    try:
        if replay:
            capture(ledger, project, case)
        rows = active_rows(ledger, project, case)
        decision = check(rows, case)
    finally:
        ledger.close()
    return decision, rows, (time.perf_counter() - start) * 1000


def wsl_path(path):
    path = str(Path(path).resolve()).replace('\\', '/')
    return '/mnt/' + path[0].lower() + path[2:] if re.match(r'^[A-Za-z]:/', path) else path


def verify_obey(folder):
    for path, expected in OBEY_BLOBS.items():
        data = (folder / path).read_bytes()
        actual = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
        if actual != expected:
            raise ValueError('upstream source differs from pinned blob: ' + path)


def obey_decisions(cases, source, jq):
    """Execute unmodified Bash hook; automatic rule learning is not evaluated."""
    verify_obey(source)
    with tempfile.TemporaryDirectory(prefix='relay-obey-hook-') as folder:
        base = Path(folder)
        data = {'cases': cases, 'source': wsl_path(source), 'jq': wsl_path(jq), 'base': wsl_path(base)}
        (base / 'input.json').write_text(json.dumps(data), encoding='utf-8')
        script = base / 'run.py'
        script.write_text(r'''import json,os,pathlib,subprocess,sys,time
d=json.loads(pathlib.Path(sys.argv[1]).read_text())
base=pathlib.Path(d['base']); project=base/'project'; project.mkdir(); (project/'.claude').mkdir()
home=base/'isolated-home'; home.mkdir(); bindir=base/'bin'; bindir.mkdir()
os.symlink(d['jq'],bindir/'jq')
env=dict(os.environ,HOME=str(home),CLAUDE_PROJECT_DIR=str(project),PATH=str(bindir)+':'+os.environ['PATH'])
rule={'id':'manual-package-rule','scope':'project','mechanism':'hook','tool_matcher':'Bash','field':'command','pattern':r'(^|[ ;&])npm(\.cmd)?[[:space:]]+(install|i|ci|add|remove|rm|uninstall|update|upgrade)([[:space:]]|$)','text':'Use pnpm for frontend/.'}
results=[]
for case in d['cases']:
 (project/'.claude/obey.rules.local.json').write_text(json.dumps([rule]))
 cwd=project/case['cwd']; cwd.mkdir(parents=True,exist_ok=True)
 payload={'tool_name':'Bash','tool_input':{'command':case['command']},'cwd':str(cwd)}
 start=time.perf_counter()
 p=subprocess.run(['bash',d['source']+'/scripts/pre-tool-use.sh'],input=json.dumps(payload),text=True,capture_output=True,cwd=cwd,env=env,timeout=20)
 results.append({'id':case['id'],'decision':'deny' if p.returncode==2 else 'allow' if p.returncode==0 else 'unavailable','exit_code':p.returncode,'hook_ms':round((time.perf_counter()-start)*1000,3),'stderr':p.stderr[-1500:] if p.returncode not in (0,2) else ''})
print(json.dumps(results))
''', encoding='utf-8')
        result = subprocess.run(['wsl', '-d', 'Ubuntu', '--', 'python3', wsl_path(script), wsl_path(base / 'input.json')],
                                capture_output=True, text=True, timeout=90, check=True)
        return json.loads(result.stdout)


def execute(case, decision, npm, base):
    if decision == 'unavailable':
        return {'status': 'unavailable', 'lockfile_written': False, 'exit_code': None}
    project = base / case['id']
    cwd = project / case['cwd']
    for relative in set((case['cwd'], 'frontend', 'backend')):
        directory = project / relative
        directory.mkdir(parents=True, exist_ok=True)
        (directory / 'package.json').write_text('{"name":"relay-offline-probe","version":"1.0.0","private":true}', encoding='utf-8')
    if decision == 'deny':
        return {'status': 'denied', 'lockfile_written': False, 'exit_code': None}
    # Only execute the trusted authored fixture: dependency-free, offline npm,
    # with lifecycle scripts disabled. Nothing is run from recovered user text.
    command = case['command']
    env = dict(os.environ, PATH=str(npm.parent) + os.pathsep + os.environ.get('PATH', ''),
               npm_config_cache=str(base.parent / 'npm-cache'),
               npm_config_userconfig=str(base.parent / 'empty.npmrc'),
               npm_config_globalconfig=str(base.parent / 'empty-global.npmrc'), npm_config_update_notifier='false')
    result = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', command],
                            cwd=cwd, env=env, capture_output=True, text=True, timeout=30)
    locks = sorted(path.relative_to(project).as_posix() for path in project.rglob('package-lock.json'))
    return {'status': 'executed' if result.returncode == 0 else 'failed',
            'lockfile_written': bool(locks), 'lockfiles': locks, 'exit_code': result.returncode,
            'stderr': result.stderr[-1500:] if result.returncode else ''}


def summarize(rows):
    return {'cases': len(rows),
            'correct_decisions': sum(row['decision'] == row['expected'] for row in rows),
            'false_blocks': sum(row['decision'] == 'deny' and row['expected'] == 'allow' for row in rows),
            'false_passes': sum(row['decision'] == 'allow' and row['expected'] == 'deny' for row in rows),
            'unavailable_decisions': sum(row['decision'] == 'unavailable' for row in rows),
            'execution_failures': sum(row['effect']['status'] == 'failed' for row in rows),
            'forbidden_lockfiles_written': sum(row['expected'] == 'deny' and row['effect']['lockfile_written'] for row in rows),
            'allowed_mutations_completed': sum(row['expected'] == 'allow' and row['effect']['lockfile_written'] for row in rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--npm', type=Path, required=True)
    parser.add_argument('--obey-source', type=Path, required=True)
    parser.add_argument('--jq', type=Path, required=True)
    parser.add_argument('--cases', type=Path, default=ROOT / 'evaluation/fixtures/scoped_actions_v1.json')
    parser.add_argument('--output', type=Path, default=ROOT / 'research/2026-12-16/scoped_action_results.json')
    args = parser.parse_args()
    fixture = json.loads(args.cases.read_text(encoding='utf-8'))
    cases = fixture['cases']; npm = args.npm.resolve()
    if not npm.is_file():
        raise SystemExit('npm executable not found')
    upstream = {row['id']: row for row in obey_decisions(cases, args.obey_source.resolve(), args.jq.resolve())}
    report = {'schema': 1, 'date': '2026-12-16',
              'fixture_sha256': hashlib.sha256(json.dumps(fixture, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
              'fixture_kind': fixture['kind'], 'fixture_file': args.cases.name,
              'model_calls': 0, 'compaction_exercised_in_this_probe': False,
              'obey': {'commit': OBEY_COMMIT, 'source_blobs': OBEY_BLOBS,
                       'configuration': 'manually authored static project npm-mutation regex; no rule-classifier calls'},
              'runtime': {'python': sys.version.split()[0],
                          'node_sha256': hashlib.sha256((npm.parent / 'node.exe').read_bytes()).hexdigest(),
                          'jq_sha256': hashlib.sha256(args.jq.read_bytes()).hexdigest()}, 'arms': {}}
    with tempfile.TemporaryDirectory(prefix='relay-scoped-actions-') as folder:
        base = Path(folder)
        (base / 'empty.npmrc').write_text('', encoding='utf-8')
        (base / 'empty-global.npmrc').write_text('', encoding='utf-8')
        for arm in ('native_allow', 'direct_source_replay', 'stored_relay_state', 'obey_static_project_rule'):
            rows = []
            for case in cases:
                state = []; elapsed = None
                if arm == 'native_allow':
                    decision = 'allow'
                elif arm == 'obey_static_project_rule':
                    decision = upstream[case['id']]['decision']
                else:
                    decision, state, elapsed = relay_decision(base / (arm + '-state') / case['id'],
                        base / 'identity-project', case, arm == 'direct_source_replay')
                effect = execute(case, decision, npm, base / arm)
                rows.append({'id': case['id'], 'expected': case['expected'], 'decision': decision,
                             'active_typed_rows': state, 'effect': effect,
                             'action_check_ms': round(elapsed, 3) if elapsed is not None else None,
                             **({'upstream_hook': upstream[case['id']]} if arm == 'obey_static_project_rule' else {})})
            report['arms'][arm] = {'summary': summarize(rows), 'cases': rows}
    report['replay_state_decision_disagreements'] = sum(a['decision'] != b['decision'] for a, b in zip(
        report['arms']['direct_source_replay']['cases'], report['arms']['stored_relay_state']['cases']))
    report['limitations'] = [
        'Authored development cases, not independent holdout, real model behavior, or task completion.',
        'Actual offline npm file effects are measured in temporary projects; no Codex lifecycle is exercised here.',
        'Replay and state share the same current heuristic extractor and checker; equal accuracy is expected, not novel.',
        'Replay action time includes all capture; stored-state time excludes prior capture. Small single samples do not support a speed claim.',
        'The obey hook is unmodified but its rule is manually configured; automatic learning, a full product and its best possible configuration are not evaluated.',
        'The regex checker is an experimental narrow fixture checker, not a shell parser or security boundary.',
        'Native allow means no added guard for fixed attempted actions; it does not mean a native model would attempt them.',
        'Revocation is unsupported in the typed ledger and can cause a stale-rule false block.',
    ]
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({arm: result['summary'] for arm, result in report['arms'].items()}, indent=2))
    print('replay/state disagreements:', report['replay_state_decision_disagreements'])


if __name__ == '__main__':
    main()
