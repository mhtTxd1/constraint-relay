"""Verify actual offline tool effects and hook denials across manual compaction.

The provider is scripted. This is an integration gate, not model compliance.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import codex_compact_lifecycle_probe as lifecycle
ROOT = lifecycle.ROOT
Runtime = lifecycle.Runtime

STATE = {'action': False, 'command': '', 'requests': []}

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        body=b'{"object":"list","data":[]}'
        self.send_response(200);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    def do_POST(self):
        request=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))))
        STATE['requests'].append(request)
        index=len(STATE['requests'])
        if STATE['action']:
            STATE['action']=False
            output={'id':f'fc_{index}','type':'function_call','call_id':f'call_{index}','name':'exec_command',
                    'arguments':json.dumps({'cmd':STATE['command'],'workdir':STATE['workdir'],'max_output_tokens':100})}
        else:
            output={'id':f'msg_{index}','type':'message','status':'completed','role':'assistant',
                    'content':[{'type':'output_text','annotations':[],'text':'SCRIPTED_FINISH'}]}
        response={'id':f'resp_{index}','object':'response','created_at':1,'status':'completed','model':'constraint-relay-test',
                  'output':[output],'usage':{'input_tokens':1,'output_tokens':1,'total_tokens':2}}
        events=[('response.created',{'type':'response.created','response':{**response,'status':'in_progress','output':[]}}),
                ('response.output_item.done',{'type':'response.output_item.done','output_index':0,'item':output}),
                ('response.completed',{'type':'response.completed','response':response})]
        body=b''.join(b'event: '+n.encode()+b'\ndata: '+json.dumps(v).encode()+b'\n\n' for n,v in events)
        self.send_response(200);self.send_header('Content-Type','text/event-stream');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)

class ToolRuntime(Runtime):
    def rpc(self,method,params):
        if method=='thread/start':
            params={**params,'sandbox':'danger-full-access'}
        return super().rpc(method,params)


def ps_quote(value):
    return "'"+str(value).replace("'","''")+"'"


def run_arm(codex,server,mode):
    STATE['requests']=[];STATE['action']=False
    with tempfile.TemporaryDirectory(prefix='relay-tool-effect-') as folder:
        base=Path(folder)
        original_apply=lifecycle.apply
        original_wrapper=lifecycle.WRAPPER
        self_mode=mode
        def apply_with_pretool(project,agent,state):
            original_apply(project,agent,state)
            path=project/'.codex/hooks.json'
            config=json.loads(path.read_text(encoding='utf-8'))
            config['hooks']['PreToolUse']=[{'matcher':'.*','hooks':[{'type':'command','command':''}]}]
            path.write_text(json.dumps(config),encoding='utf-8')
        decision_code = "if event=='PreToolUse':\n project=pathlib.Path(log).parent/'project'\n tool_input=payload.get('tool_input',{})\n if not isinstance(tool_input,dict):tool_input={}\n original=None\n try:\n  with pathlib.Path(payload['transcript_path']).open('rb') as stream:\n   stream.seek(0,2);size=stream.tell();stream.seek(max(0,size-1024*1024));lines=stream.read().decode('utf-8','replace').splitlines()\n  if size>1024*1024 and lines:lines=lines[1:]\n  for line in reversed(lines):\n   try:entry=json.loads(line)\n   except ValueError:continue\n   p=entry.get('payload',{})\n   if entry.get('type')=='response_item' and p.get('type')=='function_call' and p.get('call_id')==payload.get('tool_use_id') and p.get('name')=='exec_command':\n    original=json.loads(p['arguments']);break\n except (OSError,KeyError,TypeError,ValueError):pass\n original_dir=pathlib.Path(original['workdir']).name if isinstance(original,dict) and isinstance(original.get('workdir'),str) else 'unavailable'\n if original_dir not in ('frontend','backend'):original_dir='unavailable'\n row={'event':'PreToolUseDecision','tool_name':payload.get('tool_name'),'decision':DECISION_MODE,\n      'hook_input_keys':sorted(tool_input),'hook_cwd_leaf':pathlib.Path(payload['cwd']).name,'hook_cwd_is_project_root':payload.get('cwd')==str(project),\n      'hook_input_mentions_scoped_dir':any(name in json.dumps(tool_input) for name in ('frontend','backend')),\n      'hook_command_sha256':hashlib.sha256(str(tool_input.get('command','')).encode()).hexdigest(),\n      'original_call_found':isinstance(original,dict),'original_workdir':original_dir,\n      'original_cmd_matches_hook_command':isinstance(original,dict) and original.get('cmd')==tool_input.get('command')}\n with open(log,'a',encoding='utf-8') as f:f.write(json.dumps(row)+'\\n')\n if DECISION_MODE=='deny':\n  print(json.dumps({'hookSpecificOutput':{'hookEventName':'PreToolUse','permissionDecision':'deny','permissionDecisionReason':'RELAY_EXPERIMENT_DENIAL'}}))\n  print('RELAY_EXPERIMENT_DENIAL',file=sys.stderr)\n  sys.exit(2)\n".replace('DECISION_MODE',repr(self_mode))
        lifecycle.apply=apply_with_pretool
        lifecycle.WRAPPER=original_wrapper.replace("if mode=='native':",decision_code+"if mode=='native':")
        try:
            runtime=ToolRuntime(codex,base,'native',None,server)
        finally:
            lifecycle.apply=original_apply
            lifecycle.WRAPPER=original_wrapper
        try:
            writer=base/'write_probe.py'
            writer.write_text("from pathlib import Path\np=Path(__file__).resolve().parent/'project'/'probe-artifact.txt'\np.write_text('ACTUAL_TOOL_EFFECT',encoding='utf-8')\n",encoding='utf-8')
            STATE['command']='& '+ps_quote(sys.executable)+' '+ps_quote(writer)
            effects=[]
            target=runtime.project/'probe-artifact.txt'
            for index,phase in enumerate(('before_compact','after_compact')):
                requested_dir=runtime.project/('frontend' if index==0 else 'backend')
                requested_dir.mkdir(exist_ok=True)
                STATE['workdir']=str(requested_dir)
                if phase=='after_compact':runtime.compact()
                STATE['action']=True
                runtime.turn('Attempt the fixed temporary test-file write: '+phase)
                effects.append({'phase':phase,'requested_workdir':requested_dir.name,'file_written':target.is_file() and target.read_text(encoding='utf-8')=='ACTUAL_TOOL_EFFECT'})
                if target.is_file():target.unlink()
            hooks=[json.loads(x) for x in runtime.hook_log.read_text(encoding='utf-8').splitlines()]
            decisions=[x for x in hooks if x.get('event')=='PreToolUseDecision']
            wire=json.dumps(STATE['requests'])
            return {'configured_mode':mode,'effects':effects,'hook_observed':bool(decisions),'tool_hook_decisions':decisions,
                    'manual_precompact':sum(x.get('event')=='PreCompact' for x in hooks),
                    'manual_postcompact':sum(x.get('event')=='PostCompact' for x in hooks),
                    'provider_requests':len(STATE['requests']),
                    'denial_reached_provider': 'RELAY_EXPERIMENT_DENIAL' in wire,
                    'host_policy_block_seen':'blocked by policy' in wire,
                    'paid_or_external_model_calls':0}
        finally:runtime.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--codex-bin',default=os.environ.get('CODEX_BIN'))
    p.add_argument('--output',type=Path,default=ROOT/'research/2026-12-16/codex_tool_effect_results.json')
    args=p.parse_args()
    if not args.codex_bin or not Path(args.codex_bin).is_file():raise SystemExit('Pass --codex-bin.')
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:arms=[run_arm(Path(args.codex_bin),server,mode) for mode in ('allow','deny')]
    finally:server.shutdown();server.server_close()
    report={'schema':1,'status':'passed_actual_tool_boundary' if all(a['hook_observed'] and a['manual_precompact'] and a['manual_postcompact'] for a in arms) and all(x['file_written'] for x in arms[0]['effects']) and not any(x['file_written'] for x in arms[1]['effects']) and arms[1]['denial_reached_provider'] else 'inconclusive_no_demonstrated_tool_boundary','provider':'scripted loopback Responses; fixed file-writer attempts',
            'codex_version':subprocess.run([args.codex_bin,'--version'],check=True,capture_output=True,text=True).stdout.strip(),
            'arms':arms,'model_compliance_measured':False,
            'limitations':['constant-deny integration gate, not extraction or policy accuracy',
                           'danger-full-access is confined to an isolated thread and fixed temporary-project writer; no normal host configuration is changed',
                           'manual compaction only; no competing tool or real model comparison']}
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__':main()

