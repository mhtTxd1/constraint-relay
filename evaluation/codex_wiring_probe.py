import json
import os
import statistics
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import threading

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from constraint_relay.installer import apply


CODEX = Path(os.environ.get('CODEX_BIN',''))
ROOT = Path(__file__).resolve().parents[1]
CAPTURED = []
CONTEXT_MARKER = '[Constraint Relay: old user excerpts'


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        payload = {'object':'list','data':[{'id':'constraint-relay-test','object':'model','created':0,'owned_by':'local'}]}
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get('Content-Length','0'))
        request = json.loads(self.rfile.read(length))
        CAPTURED.append(request)
        text = 'WIRE_OK'
        message = {'id':f'msg_{len(CAPTURED)}','type':'message','status':'completed','role':'assistant','content':[{'type':'output_text','annotations':[],'text':text}]}
        response = {'id':f'resp_{len(CAPTURED)}','object':'response','created_at':1,'status':'completed','model':'constraint-relay-test','output':[message],'usage':{'input_tokens':1,'output_tokens':1,'total_tokens':1}}
        events = [
          ('response.created', {'type':'response.created','response':{**response,'status':'in_progress','output':[]}}),
          ('response.in_progress', {'type':'response.in_progress','response':{**response,'status':'in_progress','output':[]}}),
          ('response.output_item.added', {'type':'response.output_item.added','output_index':0,'item':{**message,'status':'in_progress','content':[]}}),
          ('response.content_part.added', {'type':'response.content_part.added','item_id':message['id'],'output_index':0,'content_index':0,'part':{'type':'output_text','annotations':[],'text':''}}),
          ('response.output_text.delta', {'type':'response.output_text.delta','item_id':message['id'],'output_index':0,'content_index':0,'delta':text}),
          ('response.output_text.done', {'type':'response.output_text.done','item_id':message['id'],'output_index':0,'content_index':0,'text':text}),
          ('response.content_part.done', {'type':'response.content_part.done','item_id':message['id'],'output_index':0,'content_index':0,'part':{'type':'output_text','annotations':[],'text':text}}),
          ('response.output_item.done', {'type':'response.output_item.done','output_index':0,'item':message}),
          ('response.completed', {'type':'response.completed','response':response}),
        ]
        body = b''
        for name,item in events:
            body += b'event: '+name.encode()+bytes([10])+b'data: '+json.dumps(item,separators=(',',':')).encode()+bytes([10,10])
        self.send_response(200)
        self.send_header('Content-Type','text/event-stream')
        self.send_header('Cache-Control','no-cache')
        self.send_header('Connection','close')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    if not CODEX.is_file(): raise SystemExit('Set CODEX_BIN to the Codex CLI executable to run this isolated probe.')
    server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    with tempfile.TemporaryDirectory(prefix='constraint-relay-codex-wire-',dir=Path(__file__).resolve().parent) as folder:
        base = Path(folder)
        codex_home = base/'codex-home'
        project = base/'project'
        data_home = base/'constraint-relay-state'
        codex_home.mkdir(); project.mkdir()
        subprocess.run(['git','init',str(project)],check=True,capture_output=True,text=True)
        config_lines = [
            'model = "constraint-relay-test"',
            'model_provider = "constraint-relay-local"',
            '[features]',
            'hooks = true',
            '[model_providers.constraint-relay-local]',
            'name = "Constraint Relay local probe"',
            f'base_url = "http://127.0.0.1:{server.server_port}/v1"',
            'wire_api = "responses"',
            'requires_openai_auth = false',
        ]
        (codex_home/'config.toml').write_text(chr(10).join(config_lines)+chr(10),encoding='utf-8')
        apply(project,'codex',data_home)
        env = os.environ.copy()
        env['CODEX_HOME'] = str(codex_home)
        env['CONSTRAINT_RELAY_HOME'] = str(data_home)
        common = [str(CODEX)]
        first_prompt = 'For this task, preserve the exact marker TK-SENTINEL-7C91 for later.'
        first = subprocess.run(common+['exec','--trust','--dangerously-bypass-hook-trust','--sandbox','read-only','--color','never','-C',str(project),first_prompt],cwd=project,env=env,text=True,capture_output=True,timeout=90)
        print(json.dumps({'step':'first','returncode':first.returncode,'stdout':first.stdout[-1200:],'stderr':first.stderr[-1200:]},ensure_ascii=False))
        second_prompt = 'What exact marker did I ask you to preserve?'
        second = subprocess.run(common+['exec','resume','--last','--dangerously-bypass-hook-trust',second_prompt],cwd=project,env=env,text=True,capture_output=True,timeout=90)
        print(json.dumps({'step':'resume','returncode':second.returncode,'stdout':second.stdout[-1200:],'stderr':second.stderr[-1200:]},ensure_ascii=False))
        serialized = json.dumps(CAPTURED,ensure_ascii=False)
        hook_command=[sys.executable,str(ROOT/'constraint_relay.py'),'--home',str(data_home),'hook','--agent','codex','--event','UserPromptSubmit','--budget','3600','--managed-hook','constraint-relay-v1']
        samples=[]
        for index in range(20):
            event={'session_id':'latency-probe','cwd':str(project),'prompt':'Preserve synthetic latency constraint '+str(index)+'.','event_id':'latency-'+str(index)}
            started=time.perf_counter()
            completed=subprocess.run(hook_command,input=json.dumps(event),text=True,capture_output=True,timeout=10)
            samples.append((time.perf_counter()-started)*1000)
            if completed.returncode: raise SystemExit('Direct hook latency probe failed')
        ordered=sorted(samples)
        latency={'samples':len(samples),'median_ms':round(statistics.median(samples),2),'p95_ms':round(ordered[int(len(ordered)*0.95)-1],2)}
        context_parts=[]
        def find_context(value):
            if isinstance(value,str):
                if CONTEXT_MARKER in value: context_parts.append(value)
            elif isinstance(value,dict):
                for child in value.values(): find_context(child)
            elif isinstance(value,list):
                for child in value: find_context(child)
        for request in CAPTURED: find_context(request)
        result={'requests':len(CAPTURED),'saw_historical_source':'TK-SENTINEL-7C91' in serialized,'saw_constraint_relay_context':bool(context_parts),'constraint_relay_marker_count':serialized.count(CONTEXT_MARKER),'sentinel_occurrences':serialized.count('TK-SENTINEL-7C91'),'context_utf8_bytes':sum(len(item.encode('utf-8')) for item in context_parts),'hook_latency':latency,'request_keys':[sorted(x) for x in CAPTURED]}
        print(json.dumps(result,ensure_ascii=False))
        if first.returncode or second.returncode or not result['saw_constraint_relay_context'] or result['constraint_relay_marker_count'] != 1:
            raise SystemExit('Codex hook wiring probe failed')
        (ROOT/'evaluation'/'results').mkdir(exist_ok=True)
        (ROOT/'evaluation'/'results'/'codex_wiring.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    server.shutdown()


if __name__ == '__main__':
    main()
