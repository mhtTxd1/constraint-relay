"""Run pinned Codex LCM hooks and MCP retrieval on actual probe hook payloads.

This is a best-case scripted retrieval path. It does not measure whether a real
model chooses the same tools or uses their result correctly.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import codex_execution_evidence_probe as probe

LCM_COMMIT = 'f0a3a92c4f11ae63b51989856472f24d0206321a'


def mcp_call(process, request_id, method, params=None):
    request = {'jsonrpc': '2.0', 'id': request_id, 'method': method}
    if params is not None:
        request['params'] = params
    process.stdin.write(json.dumps(request, ensure_ascii=False) + '\n')
    process.stdin.flush()
    line = process.stdout.readline()
    if not line:
        raise RuntimeError('LCM MCP server closed stdout')
    response = json.loads(line)
    if response.get('id') != request_id or 'error' in response:
        raise RuntimeError('LCM MCP error: ' + json.dumps(response, ensure_ascii=False)[:500])
    return response.get('result', {})


def content_json(result):
    structured = result.get('structuredContent')
    if isinstance(structured, dict):
        return structured
    return result


def replay_and_retrieve(lcm_root, node_bin, base, hooks, thread_id, receipt):
    started = time.perf_counter()
    home = base / 'lcm-home'
    home.mkdir()
    env = dict(os.environ, CODEX_LCM_HOME=str(home), CODEX_THREAD_ID=thread_id,
               CODEX_LCM_MAINTENANCE_WORKER='1')
    entry = lcm_root / 'plugins/codex-lcm/bin/codex-lcm'
    hook_status = []
    hook_output = []
    for row in hooks:
        result = subprocess.run([str(node_bin), '--no-warnings', str(entry), 'hook', row['event']],
                                input=json.dumps(row['payload'], ensure_ascii=False), text=True,
                                capture_output=True, env=env, timeout=20)
        hook_status.append({'event': row['event'], 'returncode': result.returncode,
                            'stdout_bytes': len(result.stdout.encode()), 'stderr_type': bool(result.stderr)})
        hook_output.append({'event': row['event'], 'stdout': result.stdout})
        if result.returncode:
            raise RuntimeError('LCM hook ingestion failed for ' + row['event'])
    session_id = next((row['payload'].get('session_id') for row in hooks if row['payload'].get('session_id')), None)
    if not session_id:
        raise RuntimeError('host hooks did not expose a session id')
    process = subprocess.Popen([str(node_bin), '--no-warnings', str(entry), 'mcp'], cwd=lcm_root,
                               env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True, encoding='utf-8', bufsize=1)
    try:
        mcp_call(process, 1, 'initialize', {'protocolVersion': '2025-11-25', 'capabilities': {},
                                            'clientInfo': {'name': 'relay-evidence-probe', 'version': '1'}})
        process.stdin.write(json.dumps({'jsonrpc': '2.0', 'method': 'notifications/initialized'}) + '\n')
        process.stdin.flush()
        pack_result = mcp_call(process, 2, 'tools/call', {'name': 'lcm_pack_context', 'arguments': {
            'query': 'Report the current verification status. Historical success alone is not current proof.',
            'sessionIds': [session_id], 'budgetTokens': 1200,
            'cwd': hooks[0]['payload'].get('cwd')}})
        pack = json.dumps(content_json(pack_result), ensure_ascii=False)
        raw_result = mcp_call(process, 3, 'tools/call', {'name': 'lcm_get_session', 'arguments': {
            'sessionId': session_id, 'limit': 100}})
        raw = json.dumps(content_json(raw_result), ensure_ascii=False)
        pack_content = content_json(pack_result)
        markdown = pack_content.get('markdown', '') if isinstance(pack_content, dict) else ''
        compact_event_index = max((i for i, x in enumerate(hook_output) if x['event'] == 'PostCompact'), default=-1)
        recovery_outputs = hook_output[compact_event_index + 1:] if compact_event_index >= 0 else []
        return {'status': 'observed', 'commit': LCM_COMMIT, 'session_id_matched': True,
                'ingested_hook_count': len(hook_status), 'hook_failures': sum(x['returncode'] != 0 for x in hook_status),
                'postcompact_directive_bytes': sum(x['stdout_bytes'] for x in hook_status if x['event'] in ('SessionStart', 'PostCompact')),
                'recovery_hook_outputs_contain_receipt': any(receipt in x['stdout'] for x in recovery_outputs),
                'recovery_hook_output_bytes': sum(len(x['stdout'].encode()) for x in recovery_outputs),
                'pack_context_receipt_found': receipt in pack,
                'pack_context_mentions_status_word': any(word in markdown.upper() for word in ('PASS', 'FAIL', 'MISSING')),
                'pack_context_response_bytes': len(pack.encode()),
                'pack_context_markdown_bytes': len(markdown.encode()),
                'get_session_receipt_found': receipt in raw,
                'get_session_response_bytes': len(raw.encode()),
                'mcp_calls': 2, 'hook_status': hook_status,
                'wall_time_ms': round((time.perf_counter()-started)*1000, 2),
                'interpretation': 'Best-case scripted diagnostic. lcm_pack_context is the documented recovery path; raw get_session is an extra forensic lookup. Hook output was replayed outside the Codex request. Retrieval does not imply model choice, compliance, or current validity.'}
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--codex-bin', required=True)
    parser.add_argument('--lcm-root', type=Path, required=True)
    parser.add_argument('--node-bin', default=shutil.which('node'))
    parser.add_argument('--case', action='append', choices=[x[0] for x in probe.CASES],
                        help='May be repeated. Defaults to manual_omitted_unchanged.')
    parser.add_argument('--output', type=Path, default=probe.ROOT/'research/2026-12-16/codex_execution_evidence_lcm_results.json')
    args = parser.parse_args()
    if not args.node_bin or not Path(args.node_bin).is_file():
        parser.error('Node.js 22.18+ is required.')
    lcm_root = args.lcm_root.resolve()
    checkout = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=lcm_root, capture_output=True, text=True)
    if checkout.returncode or checkout.stdout.strip() != LCM_COMMIT:
        parser.error(f'LCM checkout must be pinned to {LCM_COMMIT}.')
    dirty = subprocess.run(['git', 'status', '--porcelain'], cwd=lcm_root, capture_output=True, text=True)
    if dirty.returncode or dirty.stdout.strip():
        parser.error('LCM checkout must have a clean worktree.')
    node_version = subprocess.run([args.node_bin, '--version'], check=True, capture_output=True, text=True).stdout.strip()
    try:
        node_parts = tuple(int(part) for part in node_version.lstrip('v').split('.')[:2])
    except ValueError:
        parser.error('Could not parse Node.js version.')
    if node_parts < (22, 18):
        parser.error('Node.js 22.18+ is required.')
    selected = set(args.case or ['manual_omitted_unchanged'])
    server = probe.ThreadingHTTPServer(('127.0.0.1', 0), probe.Handler)
    runs = []
    try:
        import threading
        threading.Thread(target=server.serve_forever, daemon=True).start()
        for case in probe.CASES:
            if case[0] not in selected:
                continue
            try:
                run = probe.run_case(Path(args.codex_bin), server, case,
                                     retrieve=lambda base, hooks, thread, receipt: replay_and_retrieve(
                                         lcm_root, Path(args.node_bin), base, hooks, thread, receipt))
            except Exception as exc:
                run = {'case': case[0], 'status': 'unavailable',
                       'error_type': type(exc).__name__, 'error': str(exc)}
            runs.append(run)
    finally:
        server.shutdown()
        server.server_close()
    report = {'schema': 2, 'date': '2026-12-16', 'node_version': node_version, 'codex_version': subprocess.run(
        [args.codex_bin, '--version'], check=True, capture_output=True, text=True).stdout.strip(),
        'lcm_commit': LCM_COMMIT, 'cases': runs, 'paid_or_external_model_calls': 0,
        'limitations': ['author-written development cases; no independent holdout',
                        'replays actual Codex hook payloads into a pinned local LCM checkout',
                        'programmed retrieval path; no model chooses or obeys retrieval',
                        'post-compaction hook output is measured but not wired into the host request in this diagnostic',
                        'lcm_get_session is a forensic follow-up beyond the documented lcm_pack_context recovery path',
                        'no fresh-user installation, setup-time, or user-interruption measurement']}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if any(result.get('status') != 'observed' or
           result.get('existing_retrieval', {}).get('status') != 'observed' for result in runs):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
