"""Paired, offline Codex app-server probe for turn-only context across manual compaction.

This measures hook delivery only. The scripted local provider always replies WIRE_OK;
it cannot estimate model compliance or downstream task quality.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from constraint_relay.installer import apply

SPEC = __import__('importlib.util').util.spec_from_file_location('wire_probe', ROOT / 'evaluation/codex_wiring_probe.py')
WIRE = __import__('importlib.util').util.module_from_spec(SPEC)
SPEC.loader.exec_module(WIRE)
MARKER = WIRE.CONTEXT_MARKER
BASELINE = 'c98cf0232e5a88c0e1ad9f6c6f95775377c8978e'

WRAPPER = r'''import hashlib, json, pathlib, subprocess, sys
mode, baseline_dir, root, state, event, log = sys.argv[1:]
raw=sys.stdin.buffer.read(); payload=json.loads(raw.decode('utf-8'))
def tag(value):
 return hashlib.sha256(value.encode('utf-8')).hexdigest()[:12] if isinstance(value,str) and value else None
active_turn_id=None
if event=='SessionStart' and payload.get('source')=='compact':
 try:
  active=set(); context_id=None
  for line in pathlib.Path(payload['transcript_path']).read_text(encoding='utf-8').splitlines():
   try: entry=json.loads(line)
   except ValueError: continue
   p=entry.get('payload',{}); t=p.get('turn_id')
   if entry.get('type')=='event_msg' and p.get('type')=='task_started': active.add(t)
   elif entry.get('type')=='event_msg' and p.get('type') in ('task_complete','task_failed','turn_aborted'): active.discard(t)
   elif entry.get('type')=='turn_context': context_id=t
  if context_id in active: active_turn_id=context_id
 except (OSError,KeyError,TypeError,AttributeError): pass
with open(log,'a',encoding='utf-8') as f:
 f.write(json.dumps({'event':event,'source':payload.get('source'),'trigger':payload.get('trigger'),
                      'has_turn_id':isinstance(payload.get('turn_id'),str) and bool(payload.get('turn_id')),
                      'turn_id_tag':tag(payload.get('turn_id')),'session_id_tag':tag(payload.get('session_id')),
                      'active_transcript_turn_id_tag':tag(active_turn_id),
                      'transcript_path_present':isinstance(payload.get('transcript_path'),str) and bool(payload.get('transcript_path'))},separators=(',',':'))+'\n')
if mode=='native':
 sys.exit(0)
elif mode=='baseline':
 sys.path.insert(0,baseline_dir)
 from constraint_relay.hooks import handle
 result=handle('codex',event,payload,state)
 sys.stdout.write(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n' if result else '')
else:
 args=[sys.executable,root+'/constraint_relay.py','--home',state,'hook','--agent','codex','--event',event,'--budget','3600','--managed-hook','constraint-relay-v1']
 p=subprocess.run(args,input=raw,capture_output=True)
 sys.stdout.buffer.write(p.stdout);sys.stderr.buffer.write(p.stderr);sys.exit(p.returncode)
'''


class Runtime:
    def __init__(self, codex: Path, base: Path, mode: str, baseline_dir: Path | None, server: ThreadingHTTPServer, auto_limit=None):
        self.codex, self.base, self.mode, self.baseline_dir, self.server = codex, base, mode, baseline_dir, server
        self.home, self.project, self.state = base / 'codex-home', base / 'project', base / 'state'
        self.home.mkdir(); self.project.mkdir()
        subprocess.run(['git','init',str(self.project)],check=True,capture_output=True)
        config = [
            'model = "constraint-relay-test"', 'model_provider = "relay-local"',
            *(['model_auto_compact_token_limit = '+str(auto_limit)] if auto_limit else []),
            '[features]', 'hooks = true', '[model_providers.relay-local]',
            'name = "local offline test"',
            f'base_url = "http://127.0.0.1:{server.server_port}/v1"',
            'wire_api = "responses"', 'requires_openai_auth = false',
            '[projects.'+json.dumps(str(self.project))+']', 'trust_level = "trusted"',
        ]
        (self.home/'config.toml').write_text('\n'.join(config)+'\n',encoding='utf-8')
        self.hook_log = base / 'hook-events.jsonl'
        apply(self.project,'codex',self.state)
        wrapper_path=base/'hook-wrapper.py';wrapper_path.write_text(WRAPPER,encoding='utf-8')
        config_path=self.project/'.codex/hooks.json'
        hook_config=json.loads(config_path.read_text(encoding='utf-8'))
        for event in ('PreCompact','PostCompact'):
            hook_config['hooks'][event]=[{'hooks':[{'type':'command','command':''}]}]
        for event,groups in hook_config['hooks'].items():
            for group in groups:
                group['hooks'][0]['command']=subprocess.list2cmdline([
                    sys.executable,str(wrapper_path),mode,str(baseline_dir or ''),str(ROOT),
                    str(self.state),event,str(self.hook_log)])
        config_path.write_text(json.dumps(hook_config),encoding='utf-8')
        env=dict(os.environ,CODEX_HOME=str(self.home),CONSTRAINT_RELAY_HOME=str(self.state))
        self.proc=subprocess.Popen([str(codex),'app-server','--listen','stdio://'],cwd=self.project,env=env,
                                   stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                   text=True,encoding='utf-8')
        self.messages=queue.Queue();self.errors=[];self.events=[];self.serial=0
        threading.Thread(target=self._read_stdout,daemon=True).start()
        threading.Thread(target=self._read_stderr,daemon=True).start()
        self.rpc('initialize',{'clientInfo':{'name':'constraint_relay_lifecycle_probe','version':'1'},'capabilities':{'experimentalApi':True}})
        self.send({'method':'initialized','params':{}})
        inventory=self.rpc('hooks/list',{'cwds':[str(self.project)]})
        hooks=[h for row in inventory.get('data',[]) for h in row.get('hooks',[])]
        if hooks:
            trusts={h['key']:{'trusted_hash':h['currentHash']} for h in hooks}
            self.rpc('config/batchWrite',{'edits':[{'keyPath':'hooks.state','value':trusts,'mergeStrategy':'upsert'}],
                                          'reloadUserConfig':True})
        started=self.rpc('thread/start',{'cwd':str(self.project),'model':'constraint-relay-test',
                                         'modelProvider':'relay-local','sandbox':'read-only','approvalPolicy':'never'})
        self.thread_id=started['thread']['id']
        hook_states=[h['trustStatus'] for row in self.rpc('hooks/list',{'threadId':self.thread_id}).get('data',[]) for h in row.get('hooks',[])]
        if not hook_states or any(x!='trusted' for x in hook_states):
            raise RuntimeError('isolated hook trust setup failed')

    def _read_stdout(self):
        for line in self.proc.stdout:
            try:self.messages.put(json.loads(line))
            except Exception:pass

    def _read_stderr(self):
        for line in self.proc.stderr:self.errors.append(line)

    def send(self,value):
        self.proc.stdin.write(json.dumps(value)+'\n');self.proc.stdin.flush()

    def wait_for(self,predicate,timeout=45):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            try:message=self.messages.get(timeout=min(1,end-time.monotonic()))
            except queue.Empty:
                if self.proc.poll() is not None:raise RuntimeError('Codex app-server exited')
                continue
            self.events.append(message)
            if predicate(message):return message
        raise TimeoutError('Codex app-server did not finish the isolated probe')

    def rpc(self,method,params):
        self.serial+=1;identity=self.serial
        self.send({'id':identity,'method':method,'params':params})
        result=self.wait_for(lambda m:m.get('id')==identity)
        if 'error' in result:raise RuntimeError('Codex app-server RPC failed: '+method)
        return result.get('result',{})

    def turn(self,prompt):
        self.rpc('turn/start',{'threadId':self.thread_id,'input':[{'type':'text','text':prompt}]})
        self.wait_for(lambda m:m.get('method')=='turn/completed')

    def compact(self):
        self.rpc('thread/compact/start',{'threadId':self.thread_id})
        self.wait_for(lambda m:m.get('method')=='turn/completed')

    def close(self):
        self.proc.terminate()
        try:self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()


def contexts(request):
    found=[]
    def visit(value):
        if isinstance(value,str):
            if MARKER in value:found.append(value)
        elif isinstance(value,dict):
            for child in value.values():visit(child)
        elif isinstance(value,list):
            for child in value:visit(child)
    visit(request)
    return found


def compact_identity_checks(events):
    latest_prompt_tag=None;checks=[]
    for event in events:
        if event.get('event')=='UserPromptSubmit':latest_prompt_tag=event.get('turn_id_tag')
        elif event.get('event') in ('PreCompact','PostCompact'):
            checks.append({'event':event['event'],'turn_id_matches_latest_user_prompt':bool(event.get('turn_id_tag') and event.get('turn_id_tag')==latest_prompt_tag)})
        elif event.get('event')=='SessionStart' and event.get('source')=='compact':
            checks.append({'event':'SessionStart(compact)','transcript_active_turn_matches_latest_user_prompt':bool(event.get('active_transcript_turn_id_tag') and event.get('active_transcript_turn_id_tag')==latest_prompt_tag)})
    return checks


def summarize(mode, captured):
    by_cycle=[]
    # Capture requests after each compact and one following ordinary turn.
    for request_index in (3,6,7):
        packs=contexts(captured[request_index]) if request_index<len(captured) else []
        excerpts=[]
        for pack in packs:
            for line in pack.splitlines()[1:]:
                try:entry=json.loads(line)
                except ValueError:continue
                if isinstance(entry,dict) and entry.get('scope')=='turn-only':excerpts.append(entry.get('quote',''))
        by_cycle.append({'cycle':len(by_cycle)+1,'restore_pack_count':len(packs),
                         'turn_only_excerpt_count':len(excerpts),
                         'persistent_chinese_excerpt_count':sum('"response_language":"Chinese"' in pack for pack in packs),
                         'expiry_notice_count':sum('[Constraint Relay expiry:' in pack for pack in packs)})
    return {'arm':mode,'scripted_provider_requests':len(captured),'cycles':by_cycle,
            'paid_or_external_model_calls':0}


def baseline_tree(destination: Path, repo: Path, revision: str):
    (destination/'constraint_relay').mkdir(parents=True)
    (destination/'constraint_relay/__init__.py').write_text('',encoding='utf-8')
    for name in ('engine.py','hooks.py'):
        data=subprocess.run(['git','show',revision+':constraint_relay/'+name],cwd=repo,check=True,capture_output=True).stdout
        (destination/'constraint_relay'/name).write_bytes(data)


def run_arm(codex, mode, server, revision):
    WIRE.CAPTURED.clear()
    with tempfile.TemporaryDirectory(prefix='constraint-relay-lifecycle-') as folder:
        base=Path(folder);baseline_dir=None
        if mode=='baseline':
            baseline_dir=base/'baseline';baseline_tree(baseline_dir,ROOT,revision)
        runtime=Runtime(codex,base,mode,baseline_dir,server)
        try:
            runtime.turn('Always reply in Chinese.')
            runtime.turn('For this reply only, answer in English.')
            runtime.compact()
            runtime.turn('Continue after checkpoint one.')
            runtime.turn('For this reply only, answer in English.')
            runtime.compact()
            runtime.turn('Continue after checkpoint two.')
            runtime.turn('One more ordinary turn to expose any stale temporary directive.')
            captured=list(WIRE.CAPTURED)
            hooks=[json.loads(line) for line in runtime.hook_log.read_text(encoding='utf-8').splitlines()] if runtime.hook_log.exists() else []
            result=summarize(mode,captured)
            result['manual_compact_sessionstart_events']=sum(e.get('source')=='compact' for e in hooks)
            result['precompact_events']=[{'trigger':e.get('trigger'),'turn_id_tag':e.get('turn_id_tag')} for e in hooks if e.get('event')=='PreCompact']
            result['postcompact_events']=[{'trigger':e.get('trigger'),'turn_id_tag':e.get('turn_id_tag')} for e in hooks if e.get('event')=='PostCompact']
            result['compact_identity_checks']=compact_identity_checks(hooks)
            return result,hooks
        finally:runtime.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--codex-bin',default=os.environ.get('CODEX_BIN'))
    parser.add_argument('--baseline-ref',default=BASELINE)
    parser.add_argument('--output',type=Path,default=ROOT/'research/2026-12-16/codex_compact_lifecycle_results.json')
    args=parser.parse_args()
    if not args.codex_bin or not Path(args.codex_bin).is_file():raise SystemExit('Set CODEX_BIN or pass --codex-bin to a Codex CLI executable.')
    codex=Path(args.codex_bin)
    version=subprocess.run([str(codex),'--version'],check=True,capture_output=True,text=True).stdout.strip()
    verify=subprocess.run(['git','cat-file','-e',args.baseline_ref+'^{commit}'],cwd=ROOT,capture_output=True)
    if verify.returncode:raise SystemExit('Baseline commit is unavailable; fetch the repository history or pass --baseline-ref.')
    server=ThreadingHTTPServer(('127.0.0.1',0),WIRE.Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        arms=[];hook_logs=[]
        for mode in ('native','baseline','candidate'):
            result,events=run_arm(codex,mode,server,args.baseline_ref)
            arms.append(result);hook_logs.append({'arm':mode,'events':events})
    finally:
        server.shutdown();server.server_close()
    report={'schema':1,'date':'2026-12-16','host':'Codex app-server','codex_version':version,
            'compaction':'two explicit thread/compact/start cycles; a follow-up turn checks expiry persistence','provider':'loopback scripted Responses SSE; fixed WIRE_OK reply',
            'network_calls_outside_loopback':0,'paid_or_external_model_calls':0,
            'baseline_commit':args.baseline_ref,'measurement':'restoration hook context delivered in the following user turn; no model-compliance claim',
            'arms':arms,'hook_lifecycle':hook_logs,
            'limitations':['manual compact only; automatic compaction is tested separately','short synthetic conversation; host may retain prior source text natively',
                           'no real-model response or task outcome measured','Codex CLI 0.177.4 only; Claude Code not tested']}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
