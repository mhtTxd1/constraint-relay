"""Freeze synthetic contexts and measure evidence presence, not model compliance."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from constraint_relay.engine import Ledger


def prepare():
    cases = json.loads((ROOT/'evaluation'/'cases.json').read_text(encoding='utf-8'))
    contexts = {arm: [] for arm in ('A_summary','B_recent_two','C_constraint_relay','D_full_history')}
    measurements = []
    with tempfile.TemporaryDirectory(prefix='constraint-relay-fixtures-') as folder:
        project = Path(folder)/'project'; project.mkdir()
        ledger = Ledger(Path(folder)/'state')
        try:
            for case in cases:
                for seq, prompt in enumerate(case['history'], 1):
                    ledger.record(project,'codex',case['id'],prompt,str(seq))
                pack = ledger.pack(project,'codex',case['id'],include_turn_only=False)
                evidence = {
                    'A_summary': '',
                    'B_recent_two': '\n'.join(case['history'][-2:]),
                    'C_constraint_relay': pack.text,
                    'D_full_history': '\n'.join(case['history']),
                }
                row={'id':case['id'],'constraint_relay_coverage':pack.coverage,'arms':{}}
                for arm,history in evidence.items():
                    combined=case['summary']+'\n'+history+'\n'+case['latest']
                    contexts[arm].append({'id':case['id'],'summary':case['summary'],'historical_evidence':history,'latest':case['latest'],'question':case['question'],'answer_keys':list(case['expected'])})
                    row['arms'][arm]={'history_utf8_bytes':len(history.encode('utf-8')),'all_required_terms_present':all(term in combined for term in case['evidence_terms'])}
                measurements.append(row)
        finally:
            ledger.close()
    return cases,contexts,measurements


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    cases,contexts,measurements=prepare()
    args.output.mkdir(parents=True,exist_ok=True)
    payload={'measure':'literal evidence presence in six constructed cases; not model accuracy','cases_sha256':hashlib.sha256((ROOT/'evaluation'/'cases.json').read_bytes()).hexdigest(),'measurements':measurements}
    (args.output/'contexts.json').write_text(json.dumps(contexts,ensure_ascii=False,indent=2),encoding='utf-8')
    (args.output/'evidence_presence.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'cases':len(cases),'all_evidence_present':{arm:sum(row['arms'][arm]['all_required_terms_present'] for row in measurements) for arm in contexts},'output':str(args.output.resolve())}))


if __name__=='__main__':
    main()
