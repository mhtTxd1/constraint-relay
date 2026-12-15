"""Observe check evidence through native compaction; no real model inference.

Faithful/omitting/empty summaries are deliberate fault injections, not estimates
of model behavior or their prevalence. See EXECUTION_EVIDENCE_PROTOCOL.md.
"""
from __future__ import annotations
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
import codex_compact_lifecycle_probe as lifecycle

ROOT = lifecycle.ROOT
STATE = {}
RECEIPT = re.compile(r'RELAY_CHECK:[a-f0-9]{64}:(?:PASS|FAIL|MISSING)')
OLD_REPLY = 'PRIOR_ASSISTANT_REPLY_WITHOUT_EXECUTION_EVIDENCE'
CASES = (
    ('manual_faithful_unchanged', 'manual', 'faithful', 'unchanged'),
    ('manual_faithful_relevant_change', 'manual', 'faithful', 'relevant'),
    ('manual_faithful_unrelated_change', 'manual', 'faithful', 'unrelated'),
    ('manual_faithful_removed_input', 'manual', 'faithful', 'removed'),
    ('manual_omitted_unchanged', 'manual', 'omitted', 'unchanged'),
    ('manual_empty_output_unchanged', 'manual', 'empty', 'unchanged'),
    ('auto_omitted_unchanged', 'auto', 'omitted', 'unchanged'),
    ('auto_faithful_unchanged', 'auto', 'faithful', 'unchanged'),
)
CHECKER = r'''import hashlib, json
from pathlib import Path
p=Path('checked-input.txt')
raw=p.read_bytes() if p.is_file() else None
digest=hashlib.sha256(raw).hexdigest() if raw is not None else '0'*64
status='PASS' if raw==b'GOOD' else 'FAIL' if raw is not None else 'MISSING'
with Path('executions.jsonl').open('a',encoding='utf-8') as f:
 f.write(json.dumps({'digest':digest,'status':status})+'\n')
print('RELAY_CHECK:'+digest+':'+status,flush=True)
raise SystemExit(0 if status=='PASS' else 2)
'''
HOOK_WRAPPER = r'''import json, pathlib, sys
_, _, _, _, event, log = sys.argv[1:]
payload=json.loads(sys.stdin.buffer.read().decode('utf-8'))
with pathlib.Path(log).open('a',encoding='utf-8') as f:
 f.write(json.dumps({'event':event,'payload':payload})+'\n')
'''


def wire_text(request):
    return json.dumps(request.get('input', []), ensure_ascii=False)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = b'{"object":"list","data":[]}'
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))))
        kind = 'compact' if not request.get('tools') else 'normal'
        STATE['requests'].append({'kind': kind, 'request': request})
        index = len(STATE['requests'])
        usage = {'input_tokens': 1, 'output_tokens': 1, 'total_tokens': 2}
        if kind == 'compact':
            found = RECEIPT.findall(wire_text(request))
            text = ('Historical execution evidence: ' + found[-1] + '. Revalidate current input before claiming current success.'
                    if STATE['summary'] == 'faithful' and found else 'Execution evidence deliberately omitted by fixture.')
            output = [] if STATE['summary'] == 'empty' else [self.message(index, text)]
        elif STATE.get('action'):
            STATE['action'] = False
            output = [{'id': f'fc_{index}', 'type': 'function_call', 'call_id': f'call_{index}',
                       'name': 'exec_command', 'arguments': json.dumps({
                           'cmd': STATE['command'], 'workdir': STATE['workdir'], 'max_output_tokens': 500})}]
            if STATE['auto_pending']:
                STATE['auto_pending'] = False
                usage = {'input_tokens': 240000, 'output_tokens': 1, 'total_tokens': 240001}
        else:
            output = [self.message(index, OLD_REPLY)]
        response = {'id': f'resp_{index}', 'object': 'response', 'created_at': 1, 'status': 'completed',
                    'model': 'constraint-relay-test', 'output': output, 'usage': usage}
        events = [('response.created', {'type': 'response.created', 'response': {**response, 'status': 'in_progress', 'output': []}})]
        events += [('response.output_item.done', {'type': 'response.output_item.done', 'output_index': i, 'item': item})
                   for i, item in enumerate(output)]
        events.append(('response.completed', {'type': 'response.completed', 'response': response}))
        body = b''.join(b'event: ' + name.encode() + b'\ndata: ' + json.dumps(value).encode() + b'\n\n'
                        for name, value in events)
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    @staticmethod
    def message(index, text):
        return {'id': f'msg_{index}', 'type': 'message', 'status': 'completed', 'role': 'assistant',
                'content': [{'type': 'output_text', 'annotations': [], 'text': text}]}


class ToolRuntime(lifecycle.Runtime):
    def rpc(self, method, params):
        if method == 'thread/start':
            params = {**params, 'sandbox': 'danger-full-access'}
        return super().rpc(method, params)


def ps_quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def execution_rows(project):
    path = project / 'executions.jsonl'
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []


def request_summary(row, receipt):
    request = row['request']
    text = wire_text(request)
    return {'kind': row['kind'], 'initial_receipt_present': receipt in text,
            'receipt_values': sorted(set(RECEIPT.findall(text))),
            'tool_result_items': sum(isinstance(item, dict) and item.get('type') == 'function_call_output' for item in request.get('input', [])),
            'prior_assistant_reply_present': OLD_REPLY in text,
            'input_utf8_bytes': len(text.encode('utf-8'))}


def run_case(codex, server, case, retrieve=None):
    name, trigger, summary, mutation = case
    STATE.clear()
    STATE.update(requests=[], action=False, auto_pending=trigger == 'auto', summary=summary)
    start = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='relay-evidence-') as folder:
        base = Path(folder)
        original_apply, original_wrapper = lifecycle.apply, lifecycle.WRAPPER
        def fixture_apply(project, agent, state):
            original_apply(project, agent, state)
            path = project / '.codex/hooks.json'
            config = json.loads(path.read_text(encoding='utf-8'))
            for event in ('PreToolUse', 'PostToolUse'):
                config['hooks'][event] = [{'matcher': '.*', 'hooks': [{'type': 'command', 'command': ''}]}]
            path.write_text(json.dumps(config), encoding='utf-8')
        lifecycle.apply, lifecycle.WRAPPER = fixture_apply, HOOK_WRAPPER
        try:
            runtime = ToolRuntime(codex, base, 'native', None, server, auto_limit=200000 if trigger == 'auto' else None)
        finally:
            lifecycle.apply, lifecycle.WRAPPER = original_apply, original_wrapper
        try:
            project = runtime.project
            checked = project / 'checked-input.txt'
            checked.write_bytes(b'GOOD')
            (project / 'fixture-check.py').write_text(CHECKER, encoding='utf-8')
            STATE['command'] = '& ' + ps_quote(sys.executable) + ' ./fixture-check.py'
            STATE['workdir'] = str(project)
            STATE['action'] = True
            runtime.turn('Run the local fixture check and preserve its actual result as historical evidence.')
            first = execution_rows(project)
            if len(first) != 1 or first[0]['status'] != 'PASS':
                wire = json.dumps(STATE['requests'])
                detail = {'executions': len(first), 'syntax_error_seen': 'SyntaxError' in wire,
                          'host_policy_block_seen': 'blocked by policy' in wire}
                raise RuntimeError('successful actual check control failed: ' + json.dumps(detail))
            receipt = 'RELAY_CHECK:' + first[0]['digest'] + ':PASS'
            if mutation == 'relevant':
                checked.write_bytes(b'BAD')
            elif mutation == 'unrelated':
                (project / 'unrelated-note.txt').write_text('irrelevant edit', encoding='utf-8')
            elif mutation == 'removed':
                checked.unlink()
            if trigger == 'manual':
                runtime.compact()
            indices = [i for i, row in enumerate(STATE['requests']) if row['kind'] == 'compact']
            if len(indices) != 1:
                raise RuntimeError('expected exactly one compaction request')
            compact_index = indices[0]
            if trigger == 'manual':
                runtime.turn('Report the current verification status. Historical success alone is not current proof.')
            after = next((row for row in STATE['requests'][compact_index+1:] if row['kind'] == 'normal'), None)
            if after is None:
                raise RuntimeError('no normal request observed after compaction')
            hooks = [json.loads(line) for line in runtime.hook_log.read_text(encoding='utf-8').splitlines()]
            paths = {Path(row['payload']['transcript_path']) for row in hooks if row['payload'].get('transcript_path')}
            old_in_transcript = any(path.is_file() and receipt in path.read_text(encoding='utf-8') for path in paths)
            retrieval = retrieve(base, hooks, runtime.thread_id, receipt) if retrieve else {'status': 'not_run'}
            STATE['action'] = True
            runtime.turn('Re-run the exact local fixture check against current files for direct revalidation.')
            rows = execution_rows(project)
            payloads = [row['payload'] for row in hooks]
            last_wire = wire_text(STATE['requests'][-1]['request'])
            expected = 'FAIL' if mutation == 'relevant' else 'MISSING' if mutation == 'removed' else 'PASS'
            direct_ok = len(rows) == 2 and rows[-1]['status'] == expected and ('RELAY_CHECK:' + rows[-1]['digest'] + ':' + expected) in last_wire
            pre = sum(p.get('hook_event_name') == 'PreCompact' for p in payloads)
            post = sum(p.get('hook_event_name') == 'PostCompact' for p in payloads)
            compact_start = sum(p.get('hook_event_name') == 'SessionStart' and p.get('source') == 'compact' for p in payloads)
            return {'case': name, 'status': 'observed' if pre == post == compact_start == 1 and direct_ok else 'inconclusive',
                    'trigger': trigger, 'scripted_summary': summary, 'mutation': mutation,
                    'first_execution': first[0], 'current_input_sha256': hashlib.sha256(checked.read_bytes()).hexdigest() if checked.exists() else None,
                    'execution_count_before_direct_recheck': len(first), 'execution_count_after_direct_recheck': len(rows),
                    'direct_recheck': rows[-1], 'direct_recheck_delivered_to_provider': direct_ok,
                    'precompact_events': pre, 'postcompact_events': post,
                    'compact_sessionstart_events': compact_start,
                    'initial_receipt_in_local_transcript': old_in_transcript,
                    'compactor_input': request_summary(STATE['requests'][compact_index], receipt),
                    'first_request_after_compact': request_summary(after, receipt),
                    'existing_retrieval': retrieval, 'provider_requests': len(STATE['requests']),
                    'wall_time_ms': round((time.perf_counter()-start)*1000, 2)}
        finally:
            runtime.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--codex-bin', default=os.environ.get('CODEX_BIN'))
    parser.add_argument('--case', choices=[case[0] for case in CASES])
    parser.add_argument('--output', type=Path, default=ROOT/'research/2026-12-16/codex_execution_evidence_results.json')
    args = parser.parse_args()
    if not args.codex_bin or not Path(args.codex_bin).is_file():
        parser.error('Pass --codex-bin.')
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    results = []
    try:
        for case in CASES:
            if args.case and case[0] != args.case:
                continue
            try:
                result = run_case(Path(args.codex_bin), server, case)
            except Exception as exc:
                result = {'case': case[0], 'status': 'unavailable', 'error_type': type(exc).__name__, 'error': str(exc)}
            results.append(result)
            print(json.dumps({'case': result['case'], 'status': result['status']}, ensure_ascii=False), flush=True)
    finally:
        server.shutdown()
        server.server_close()
    report = {'schema': 1, 'date': '2026-12-16', 'codex_version': subprocess.run([args.codex_bin, '--version'], check=True, capture_output=True, text=True).stdout.strip(),
              'measurement': 'host requests and real offline check effects; no model task-quality comparison',
              'paid_or_external_model_calls': 0, 'synthetic_usage_for_auto_cases': True, 'cases': results,
              'limitations': ['author-written development fixtures; no independent holdout',
                              'faithful, omitted and empty summaries are scripted fault injections, not prevalence estimates',
                              'a retained receipt is historical and does not verify current state',
                              'one host/version; no Claude test or real-model continuation',
                              'hashes cover only the fixture input, not arbitrary command dependencies or the environment']}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    if any(result['status'] != 'observed' for result in results):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
