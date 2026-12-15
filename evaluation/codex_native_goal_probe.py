"""Offline probe of Codex's native explicit goal around a compact request.

Uses an isolated CODEX_HOME and a loopback scripted Responses provider. It
checks whether a compact lifecycle event actually occurred before making any
post-compaction claim. It does not measure model compliance or task quality.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import threading
from http.server import ThreadingHTTPServer

from codex_compact_lifecycle_probe import ROOT, Runtime, WIRE

OBJECTIVE='Finish the small requested change.'
ORDINARY_RULE='Keep the public API stable.'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--codex-bin',default=os.environ.get('CODEX_BIN'))
    parser.add_argument('--output',type=Path,default=ROOT/'research/2026-12-16/codex_native_goal_results.json')
    args=parser.parse_args()
    if not args.codex_bin or not Path(args.codex_bin).is_file():raise SystemExit('Set CODEX_BIN or pass --codex-bin.')
    codex=Path(args.codex_bin)
    version=__import__('subprocess').run([str(codex),'--version'],check=True,capture_output=True,text=True).stdout.strip()
    server=ThreadingHTTPServer(('127.0.0.1',0),WIRE.Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        WIRE.CAPTURED.clear()
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(prefix='constraint-relay-goal-') as folder:
            runtime=Runtime(codex,Path(folder),'native',None,server,auto_limit=1_000_000)
            try:
                runtime.turn(ORDINARY_RULE+' Please make a small code change.')
                for index in range(3):runtime.turn(f'Synthetic context filler {index}: '+('background detail; '*120))
                set_result=runtime.rpc('thread/goal/set',{'threadId':runtime.thread_id,'objective':OBJECTIVE,'status':'active','origin':'user'})
                compact_result=runtime.rpc('thread/compact/start',{'threadId':runtime.thread_id})
                runtime.wait_for(lambda m:m.get('method')=='turn/completed')
                get_result=runtime.rpc('thread/goal/get',{'threadId':runtime.thread_id})
                followup_succeeded=True
                try:runtime.turn('Continue the task.')
                except RuntimeError:followup_succeeded=False
                requests=list(WIRE.CAPTURED)
                def has(request,text):return text in json.dumps(request,ensure_ascii=False)
                hooks=[json.loads(line) for line in runtime.hook_log.read_text(encoding='utf-8').splitlines()] if runtime.hook_log.exists() else []
                pre_count=sum(e.get('event')=='PreCompact' and e.get('trigger')=='manual' for e in hooks)
                post_count=sum(e.get('event')=='PostCompact' and e.get('trigger')=='manual' for e in hooks)
                compact_observed=pre_count>0 and post_count>0
                goal_matches=get_result.get('goal',{}).get('objective')==OBJECTIVE
                report={'schema':2,'date':'2026-12-16','codex_version':version,'host':'Codex app-server',
                        'provider':'loopback scripted Responses SSE','paid_or_external_model_calls':0,
                        'status':'compact_lifecycle_observed' if compact_observed else 'inconclusive_no_compact_lifecycle_observed',
                        'compaction_exercised':compact_observed,
                        'manual_precompact_hook_count':pre_count,'manual_postcompact_hook_count':post_count,
                        'goal_set_succeeded':bool(set_result.get('goal')),
                        'goal_api_state_matches_after_compact_request':goal_matches,
                        'goal_in_post_compaction_model_context':None,
                        'goal_state_note':'thread/goal/get reads host goal state; it does not prove that a compact occurred or that the goal was injected into a later model request',
                        'compact_rpc_result_keys':sorted(compact_result),
                        'compact_rpc_result':compact_result,
                        'followup_turn_succeeded':followup_succeeded,
                        'provider_requests':[{'index':i,'explicit_goal_in_context':has(request,OBJECTIVE),
                                             'ordinary_prompt_rule_in_context':has(request,ORDINARY_RULE)} for i,request in enumerate(requests)],
                        'server_event_methods':[event.get('method','rpc_response') for event in runtime.events],
                        'server_warnings':[event.get('params',{}).get('message') for event in runtime.events if event.get('method')=='warning'],
                        'hook_events':[e.get('event') for e in hooks],
                        'limitations':['one explicit user-authorized native goal; compact lifecycle must be confirmed by paired manual PreCompact/PostCompact hooks',
                                       'scripted provider does not test response compliance or task outcome',
                                       'a matching thread/goal/get response is host state, not evidence of model-context delivery',
                                       'does not compare against third-party memory tools']}
            finally:runtime.close()
    finally:server.shutdown();server.server_close()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
