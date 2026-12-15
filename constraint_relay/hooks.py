from __future__ import annotations
import json
import sys
from .engine import Ledger, DEFAULT_BUDGET

SUPPORTED={'SessionStart','UserPromptSubmit'}


def handle(agent,event,payload,home=None,budget=DEFAULT_BUDGET):
    if agent not in ('codex','claude') or event not in SUPPORTED:return {}
    if not isinstance(payload,dict):return {}
    session=payload.get('session_id');project=payload.get('cwd')
    if not isinstance(session,str) or not isinstance(project,str) or not session or not project:return {}
    if event=='SessionStart' and payload.get('source') not in ('resume','compact'):return {}
    ledger=Ledger(home)
    try:
        if event=='UserPromptSubmit':
            prompt=payload.get('prompt')
            if not isinstance(prompt,str):return {}
            ledger.record(project,agent,session,prompt,payload.get('turn_id') or payload.get('event_id'))
            return {}
        pack=ledger.pack(project,agent,session,budget,event,include_turn_only=payload.get('source')=='compact')
        if not pack.text:return {}
        return {'hookSpecificOutput':{'hookEventName':event,'additionalContext':pack.text}}
    finally:ledger.close()


def hook_main(agent,event,home=None,budget=DEFAULT_BUDGET):
    try:
        raw=sys.stdin.buffer.read(2*1024*1024+1)
        if len(raw)>2*1024*1024:raise ValueError('oversized hook payload')
        output=handle(agent,event,json.loads(raw.decode('utf-8')),home,budget)
        if output:sys.stdout.buffer.write((json.dumps(output,ensure_ascii=False,separators=(',',':'))+'\n').encode('utf-8'))
    except Exception as exc:
        print('constraint-relay: context capture unavailable ('+type(exc).__name__+'); continuing without added context.',file=sys.stderr)
    return 0
