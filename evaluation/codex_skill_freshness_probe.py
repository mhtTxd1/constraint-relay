"""Observe native skill snapshots across manual compact; no model compliance."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from http.server import ThreadingHTTPServer
import codex_compact_lifecycle_probe as lifecycle

ROOT = lifecycle.ROOT
NAME = 'relay-freshness-fixture'
MARKERS = ('RELAY_SKILL_SNAPSHOT_V1_4d718a', 'RELAY_SKILL_SNAPSHOT_V2_9efc20')


def skill_text(marker):
    return '---\nname: ' + NAME + '\ndescription: Isolated native skill snapshot experiment\n---\n\nLiteral experiment data: ' + marker + '\n'


def observe(request):
    # Count only messages containing the marker; the skill catalog description
    # and path do not include it. Do not mistake historical presence for policy
    # authority or model obedience.
    messages = request.get('input', [])
    if not isinstance(messages, list):
        messages = [messages]
    rows = []
    for message in messages:
        wire = json.dumps(message, ensure_ascii=False)
        counts = [wire.count(marker) for marker in MARKERS]
        if any(counts):
            rows.append({'role': message.get('role') if isinstance(message, dict) else None,
                         'type': message.get('type') if isinstance(message, dict) else None,
                         'v1_count': counts[0], 'v2_count': counts[1]})
    wire = json.dumps(request, ensure_ascii=False)
    return {'v1_count': wire.count(MARKERS[0]), 'v2_count': wire.count(MARKERS[1]),
            'marker_messages': rows, 'request_utf8_bytes': len(wire.encode('utf-8'))}


def invoke(runtime, path):
    runtime.rpc('turn/start', {'threadId': runtime.thread_id, 'input': [
        {'type': 'text', 'text': 'Use the explicitly attached experiment skill. Return a short acknowledgement.'},
        {'type': 'skill', 'name': NAME, 'path': str(path)}]})
    runtime.wait_for(lambda event: event.get('method') == 'turn/completed')


def run_arm(codex, server, mode):
    lifecycle.WIRE.CAPTURED.clear()
    with tempfile.TemporaryDirectory(prefix='relay-native-skill-') as folder:
        base = Path(folder)
        original_apply = lifecycle.apply
        def apply_with_skill(project, agent, state):
            original_apply(project, agent, state)
            skill = project / '.agents/skills' / NAME / 'SKILL.md'
            skill.parent.mkdir(parents=True)
            skill.write_text(skill_text(MARKERS[0]), encoding='utf-8')
        lifecycle.apply = apply_with_skill
        try:
            runtime = lifecycle.Runtime(codex, base, 'native', None, server)
        finally:
            lifecycle.apply = original_apply
        try:
            path = runtime.project / '.agents/skills' / NAME / 'SKILL.md'
            runtime.rpc('skills/list', {'cwds': [str(runtime.project)], 'forceReload': True})
            invoke(runtime, path)
            initial = observe(lifecycle.WIRE.CAPTURED[-1])
            before = hashlib.sha256(path.read_bytes()).hexdigest()
            if mode != 'unchanged_control':
                path.write_text(skill_text(MARKERS[1]), encoding='utf-8')
            after = hashlib.sha256(path.read_bytes()).hexdigest()
            if mode == 'changed_with_registry_reload':
                runtime.rpc('skills/list', {'cwds': [str(runtime.project)], 'forceReload': True})
            runtime.compact()
            compact_requests = len(lifecycle.WIRE.CAPTURED)
            runtime.turn('Continue after the experimental manual compaction.')
            continued = observe(lifecycle.WIRE.CAPTURED[-1])
            invoke(runtime, path)
            reinvoked = observe(lifecycle.WIRE.CAPTURED[-1])
            hooks = [json.loads(line) for line in runtime.hook_log.read_text(encoding='utf-8').splitlines()]
            pre = sum(row.get('event') == 'PreCompact' for row in hooks)
            post = sum(row.get('event') == 'PostCompact' for row in hooks)
            return {'arm': mode, 'status': 'observed' if initial['v1_count'] and pre and post else 'inconclusive_missing_invocation_or_compact',
                    'source_before_sha256': before, 'source_after_sha256': after,
                    'source_changed': before != after, 'initial_invocation': initial,
                    'precompact_hooks': pre, 'postcompact_hooks': post,
                    'compact_sessionstart_hooks': sum(row.get('event') == 'SessionStart' and row.get('source') == 'compact' for row in hooks),
                    'requests_through_compaction': compact_requests,
                    'ordinary_continuation': continued, 'explicit_reinvocation': reinvoked,
                    'provider_requests': len(lifecycle.WIRE.CAPTURED), 'paid_or_external_model_calls': 0}
        finally:
            runtime.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--codex-bin', default=os.environ.get('CODEX_BIN'))
    parser.add_argument('--output', type=Path, default=ROOT / 'research/2026-12-16/codex_skill_freshness_results.json')
    args = parser.parse_args()
    if not args.codex_bin or not Path(args.codex_bin).is_file():
        raise SystemExit('Pass --codex-bin to an existing Codex executable.')
    server = ThreadingHTTPServer(('127.0.0.1', 0), lifecycle.WIRE.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        arms = [run_arm(Path(args.codex_bin), server, mode) for mode in
                ('unchanged_control', 'changed_source', 'changed_with_registry_reload')]
    finally:
        server.shutdown(); server.server_close()
    report = {'schema': 1, 'date': '2026-12-16',
              'host': subprocess.run([args.codex_bin, '--version'], check=True, capture_output=True, text=True).stdout.strip(),
              'provider': 'scripted loopback Responses SSE; WIRE_OK only', 'arms': arms,
              'model_compliance_measured': False, 'paid_or_external_model_calls': 0,
              'limitations': ['Manual compaction and short authored fixture on one Codex version only.',
                             'Marker presence can be historical context, not current instruction authority.',
                             'Old source retention is not by itself proof of a defect, action error or user benefit.',
                             'No Claude runtime, competing product, real model, or independent holdout comparison.',
                             'Skill paths and hook trust are confined to temporary projects and profiles.']}
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
