from __future__ import annotations
import hashlib
import json
import os
import re
from pathlib import Path
import sys
from .engine import Ledger, DEFAULT_BUDGET

from .hosts import EVENTS


_PAST = re.compile(
    r"之前|以前|当[初时]|先前|上[回次]|前文|[上前]面(?:说|提|约|定|讲|写)|原[来先本定]|最[初早]|刚[才刚]|说过|提过|来着|还记得|"
    r"回忆一下|最后(?:说好|选定|定下|定的)|第\s*\d+\s*轮|"
    r"\b(?:earlier|original(?:ly)?|initial(?:ly)?|previous(?:ly)?|before|last time|back then|"
    r"recall|remind me|remember|agreed|settled|decided|mentioned|discussed|talked|turn\s*#?\s*\d+|"
    r"did (?:we|i) (?:say|pick|mention|agree|choose|set|decide|settle))\b", re.I)
_ASK = re.compile(
    r"几|多[少大久长宽高远]|什么|啥|哪|谁|来着|记得|提醒|回忆|还是|要不要|"
    r"\b(?:what|which|where|when|who|how|recall|remind|remember)\b", re.I)


def _look_back(ledger, project, agent, session, capture, prompt, budget):
    # Keep normal prompt capture free of history reads and optional imports.
    if not (agent in ("codex", "claude", "gemini") and 0 < len(prompt) <= 240
            and _ASK.search(prompt) and prompt.isprintable()):
        return None
    past = _PAST.search(prompt)
    if past:
        from unicodedata import normalize
        from .lookback import _TURN, recall
        exact = _TURN.fullmatch(normalize("NFKC", prompt).strip())
        if exact:
            from .callbacks import may_recall_turn
            if not may_recall_turn(ledger, (project, agent, session), capture, int(exact[1] or exact[2])):
                return None
        quote = recall(ledger, project, agent, session, capture, prompt, budget)
        if quote:
            return quote
    if not (past or prompt.rstrip().endswith(("?", "？"))):
        return None
    # Optional fallback for questions about more than one fact. Check the
    # project switch before loading any search code or reading the history.
    from .engine import project_key
    if ledger.db.execute("SELECT 1 FROM memory_assist WHERE project=? AND agent=?",
                         (project_key(project), agent)).fetchone():
        from .question import followup
        return followup(ledger, project, agent, session, capture, prompt, budget, bool(past))


def active_codex_turn(transcript_path):
    """Return the transcript's active Codex turn identity, or None if uncertain."""
    if not isinstance(transcript_path,str) or not transcript_path:return None
    try:
        path=Path(transcript_path)
        with path.open('rb') as stream:
            stream.seek(0,2);size=stream.tell();stream.seek(max(0,size-4*1024*1024))
            raw=stream.read().decode('utf-8','replace')
        lines=raw.splitlines()
        if size>4*1024*1024 and lines:lines=lines[1:]
    except OSError:return None
    active=[];context_id=None
    for line in lines:
        try:entry=json.loads(line)
        except (TypeError,ValueError):
            active=[];context_id=None;continue
        if not isinstance(entry,dict):
            active=[];context_id=None;continue
        payload=entry.get('payload')
        if not isinstance(payload,dict):payload={}
        turn_id=payload.get('turn_id')
        event_type=payload.get('type') if entry.get('type')=='event_msg' else None
        if event_type=='task_started' and isinstance(turn_id,str) and turn_id:
            active=[value for value in active if value!=turn_id];active.append(turn_id)
            context_id=None
        elif event_type in ('task_complete','task_failed','turn_aborted') and isinstance(turn_id,str):
            active=[value for value in active if value!=turn_id]
            if context_id==turn_id:context_id=None
        elif entry.get('type')=='turn_context':
            context_id=turn_id if isinstance(turn_id,str) and turn_id in active else None
    return context_id


def _submission_id(turn_id, event_id):
    """Scope Codex and Claude message IDs to the turn that accepted them."""
    if not turn_id or not (isinstance(event_id, str) and event_id.isprintable() and event_id.strip()):
        # Preserve legacy single-ID keys and the ledger's no-ID sequence path.
        return turn_id or event_id
    # Legacy turn keys lost the message ID. Matching those as well would
    # suppress a reassertion after an edit. Keep the new pair opaque.
    pair = json.dumps([turn_id, event_id], separators=(",", ":")).encode()
    return "submit-v1:" + hashlib.sha256(pair).hexdigest()


def handle(agent,event,payload,home=None,budget=DEFAULT_BUDGET):
    if event not in EVENTS.get(agent, ()):return {}
    if not isinstance(payload,dict):return {}
    session=payload.get('session_id');project=payload.get('cwd')
    if not isinstance(session,str) or not isinstance(project,str) or not session or not project:return {}
    if event == "SessionStart" and payload.get("source") not in (
            ("resume", "clear", "startup") if agent == "gemini" else ("resume", "compact")):
        return {}
    if payload.get("hook_event_name",event) != event:return {}
    if agent == "doubao":
        # The PC personal plugin sends agent_id even for a primary submission.
        # It supports recording, never context injection or blocking here.
        kind = payload.get("agent_type")
        if kind not in (None,"main_agent") or (not kind and payload.get("agent_id")):return {}
    elif agent == "workbuddy":
        # Code CLI sometimes adds "cli" on later main-agent turns.
        if (payload.get("agent_id") or payload.get("agent_type") not in (None, "cli")
                or payload.get("is_internal_continuation")):
            return {}
    elif payload.get('agent_id') or payload.get('agent_type'):return {}
    ledger=Ledger(home)
    try:
        if agent == "gemini":
            capture = None
            identity = payload.get("event_id") or payload.get("timestamp")
            lifecycle = payload["source"] if event == "SessionStart" else event
            if event == "BeforeAgent":
                prompt = payload.get("prompt")
                if not isinstance(prompt, str):
                    return {}
                capture = ledger.record(project, agent, session, prompt, identity, capture=True)
                if not capture or not capture.fresh:
                    return {}

            def supplement(draft):
                # A compound question can be the very first prompt after
                # compression. Only an opted-in draft may ask for a match.
                if 0 < len(prompt) <= 240 and _ASK.search(prompt) and prompt.isprintable():
                    past = bool(_PAST.search(prompt))
                    if not past and not prompt.rstrip().endswith(("?", "？")):
                        return None
                    from .question import followup
                    return followup(ledger, project, agent, session, capture, prompt, budget,
                                    past, inline=draft)

            question = None
            if (capture and 0 < len(prompt) <= 240 and prompt.isprintable()
                    and _ASK.search(prompt) and _PAST.search(prompt)):
                question = prompt
            pack = ledger.gemini_event(project, session, lifecycle, budget,
                                       capture.seq if capture else None, capture=capture, event_id=identity,
                                       supplement=supplement if capture else None, question=question)
            if pack and pack.text:
                if capture:
                    from .callbacks import same_lifetime
                    if not same_lifetime(ledger, (project, agent, session), capture):
                        return {}
                return {"hookSpecificOutput": {"additionalContext": pack.text + pack.supplement}}
            if capture:
                text = _look_back(ledger, project, agent, session, capture, prompt, budget)
                if text:
                    return {"hookSpecificOutput": {"additionalContext": text}}
            return {}
        if event=='UserPromptSubmit':
            prompt=payload.get('prompt')
            if not isinstance(prompt,str):return {}
            turn_id=payload.get('turn_id')
            identifier = payload.get("event_id")
            if agent == "workbuddy":
                identifier = identifier or payload.get("generation_id")
            if agent in ("codex", "claude"):
                identifier = _submission_id(turn_id, identifier)
            else:
                identifier = identifier or turn_id
            capture = ledger.record(project, agent, session, prompt, identifier, turn_id=turn_id,
                                    capture=True)
            if agent in ("codex", "deepseek"):
                pack=ledger.restore_for_turn(project,agent,session,budget,event,active_turn_id=turn_id,
                                             exclude_seq=capture.seq,only_if_expired=True,capture=capture)
                if pack and pack.text:return {'hookSpecificOutput':{'hookEventName':event,'additionalContext':pack.text}}
            if not capture.fresh:
                return {}
            text = _look_back(ledger, project, agent, session, capture, prompt, budget)
            if text:
                return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}
            return {}
        active_turn_id = None
        if payload["source"] == "compact":
            if agent == "codex":
                active_turn_id = active_codex_turn(payload.get("transcript_path"))
            elif agent == "deepseek":
                active_turn_id = payload.get("turn_id")
        pack=ledger.restore_for_turn(project,agent,session,budget,payload['source'],
                                     active_turn_id=active_turn_id, event_id=payload.get("event_id"))
        if not pack.text:return {}
        return {'hookSpecificOutput':{'hookEventName':event,'additionalContext':pack.text}}
    finally:ledger.close()


def hook_main(agent,event,home=None,budget=DEFAULT_BUDGET,only_project=None):
    try:
        raw=sys.stdin.buffer.read(2*1024*1024+1)
        if len(raw)>2*1024*1024:raise ValueError('oversized hook payload')
        payload = json.loads(raw.decode("utf-8"))
        if only_project:
            from .engine import project_key
            if not isinstance(payload, dict):
                return 0
            if agent == "workbuddy" and event == "SessionStart" and "cwd" not in payload:
                # Code CLI 2.191.6 omits cwd on resume/compact. Accept only
                # when the host, the hook process and our installation agree.
                directory = os.environ.get("CODEBUDDY_PROJECT_DIR", "")
                if (not Path(directory).is_absolute() or project_key(directory) != only_project
                        or project_key(Path.cwd()) != only_project):
                    return 0
                payload["cwd"] = directory
            cwd = payload.get("cwd")
            # A missing or relative path must not silently resolve against the
            # launcher's own working directory and pass an exact-project check.
            if not isinstance(cwd, str) or not Path(cwd).is_absolute() or project_key(cwd) != only_project:
                return 0
        output=handle(agent,event,payload,home,budget)
        if output:sys.stdout.buffer.write((json.dumps(output,ensure_ascii=False,separators=(',',':'))+'\n').encode('utf-8'))
    except Exception as exc:
        print('constraint-relay: context capture unavailable ('+type(exc).__name__+'); continuing without added context.',file=sys.stderr)
    return 0
