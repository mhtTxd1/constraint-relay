"""Real Codex automatic-compaction lifecycle, driven by a local scripted provider.

Reports hook context, not model behavior. High synthetic usage forces a checkpoint
after a tool-call attempt; the tool's actual status is retained in the result.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from codex_compact_lifecycle_probe import BASELINE, ROOT, Runtime, baseline_tree, compact_identity_checks, contexts

CAPTURED=[]


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass

    def do_GET(self):
        body=b'{"object":"list","data":[]}'
        self.send_response(200);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)

    def do_POST(self):
        request=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))))
        CAPTURED.append(request);index=len(CAPTURED)
        tool_call=index in (2,6)
        if tool_call:
            output={'id':f'fc_relay_{index}','type':'function_call','call_id':f'call_relay_{index}',
                    'name':'exec_command','arguments':json.dumps({'cmd':'echo RELAY_OFFLINE_PROBE','max_output_tokens':20})}
        else:
            output={'id':f'msg_{index}','type':'message','status':'completed','role':'assistant',
                    'content':[{'type':'output_text','annotations':[],'text':'WIRE_OK'}]}
        usage={'input_tokens':240000 if tool_call else 1,'output_tokens':1,'total_tokens':240001 if tool_call else 2}
        response={'id':f'resp_{index}','object':'response','created_at':1,'status':'completed',
                  'model':'constraint-relay-test','output':[output],'usage':usage}
        events=[('response.created',{'type':'response.created','response':{**response,'status':'in_progress','output':[]}}),
                ('response.output_item.done',{'type':'response.output_item.done','output_index':0,'item':output}),
                ('response.completed',{'type':'response.completed','response':response})]
        body=b''.join(b'event: '+name.encode()+b'\ndata: '+json.dumps(value).encode()+b'\n\n' for name,value in events)
        self.send_response(200);self.send_header('Content-Type','text/event-stream')
        self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)


def checkpoint(request,index):
    packs=contexts(request)
    corpus='\n'.join(packs)
    wire=json.dumps(request,ensure_ascii=False)
    last=packs[-1] if packs else ''
    return {'request_index':index,'relay_packs_in_request_history':len(packs),
            'current_pack_has_turn_only_english':'"response_language":"English"' in last,
            'current_pack_has_persistent_chinese':'"response_language":"Chinese"' in last,
            'current_pack_has_expiry_notice':'[Constraint Relay expiry:' in last,
            'original_persistent_source_present': 'Always reply in Chinese.' in wire,
            'original_temporary_source_present': 'For this reply only, answer in English.' in wire,
            'any_historical_pack_has_turn_only_english':'"response_language":"English"' in corpus,
            'any_historical_pack_has_expiry_notice':'[Constraint Relay expiry:' in corpus,
            'relay_context_utf8_bytes':sum(len(p.encode('utf-8')) for p in packs)}


def tool_outcome(request):
    text=json.dumps(request,ensure_ascii=False)
    return 'blocked_by_host_policy' if 'blocked by policy' in text else 'other_tool_result_or_no_tool_result'


def run_arm(codex,mode,server,revision):
    CAPTURED.clear()
    with tempfile.TemporaryDirectory(prefix='constraint-relay-auto-') as folder:
        base=Path(folder);baseline_dir=None
        if mode=='baseline':
            baseline_dir=base/'baseline';baseline_tree(baseline_dir,ROOT,revision)
        runtime=Runtime(codex,base,mode,baseline_dir,server,auto_limit=200000)
        try:
            runtime.turn('Always reply in Chinese.')
            runtime.turn('For this reply only, answer in English.')
            runtime.turn('Continue after automatic checkpoint one.')
            runtime.turn('For this reply only, answer in English.')
            runtime.turn('Continue after automatic checkpoint two.')
            runtime.turn('An ordinary following turn.')
            captured=list(CAPTURED)
            if len(captured)!=10 or captured[2].get('tools') or captured[6].get('tools'):
                raise RuntimeError('Expected two automatic compact requests and ten total scripted requests; host behavior differs.')
            hooks=[json.loads(line) for line in runtime.hook_log.read_text(encoding='utf-8').splitlines()] if runtime.hook_log.exists() else []
            compact_hooks=[e for e in hooks if e.get('event') in ('PreCompact','PostCompact') and e.get('trigger')=='auto']
            return {'arm':mode,'scripted_provider_requests':len(captured),
                    'same_turn_after_compact':[checkpoint(captured[i],i) for i in (3,7)],
                    'next_user_turn':[checkpoint(captured[i],i) for i in (4,8)],
                    'ordinary_following_turn':checkpoint(captured[9],9),
                    'tool_attempt_outcomes':[tool_outcome(captured[i]) for i in (2,6)],
                    'compact_sessionstart_events':sum(e.get('source')=='compact' for e in hooks),
                    'compact_turn_identity_checks':compact_identity_checks(hooks),
                    'automatic_compaction_hooks':{'precompact':sum(e.get('event')=='PreCompact' for e in compact_hooks),
                                                  'postcompact':sum(e.get('event')=='PostCompact' for e in compact_hooks),
                                                  'observed_triggers':sorted({e.get('trigger') for e in hooks if e.get('event') in ('PreCompact','PostCompact')})},
                    'paid_or_external_model_calls':0}
        finally:runtime.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--codex-bin',default=os.environ.get('CODEX_BIN'))
    parser.add_argument('--baseline-ref',default=BASELINE)
    parser.add_argument('--output',type=Path,default=ROOT/'research/2026-12-16/codex_auto_compact_results.json')
    args=parser.parse_args()
    if not args.codex_bin or not Path(args.codex_bin).is_file():raise SystemExit('Set CODEX_BIN or pass --codex-bin.')
    codex=Path(args.codex_bin)
    version=subprocess.run([str(codex),'--version'],check=True,capture_output=True,text=True).stdout.strip()
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:arms=[run_arm(codex,mode,server,args.baseline_ref) for mode in ('native','baseline','candidate')]
    finally:server.shutdown();server.server_close()
    report={'schema':1,'date':'2026-12-16','host':'Codex app-server','codex_version':version,
            'provider':'loopback scripted Responses SSE; fixed text and two tool calls',
            'usage_is_synthetic':True,'automatic_compaction_trigger':'240001 scripted tokens after tool attempt; isolated auto limit 200000',
            'baseline_commit':args.baseline_ref,'paid_or_external_model_calls':0,'arms':arms,
            'limitations':['scripted provider; no real-model compliance or task outcome',
                           'old injected messages remain in host history; expiry notice is explicit countercontext, not deletion',
                           'native history still includes original user messages in this short test',
                           'tool success is not required for compaction and is not scored as a task success',
                           'one host version and development cases only; no holdout or competing memory tool yet']}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
