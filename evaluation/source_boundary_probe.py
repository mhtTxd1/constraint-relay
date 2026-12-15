"""Reproduce source-boundary counterexamples and a fence geometry matrix.

These are authored lexical invariants, not a holdout or model benchmark.
"""
from __future__ import annotations
from contextlib import contextmanager
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from constraint_relay import engine as candidate
BASE_COMMIT = 'dec501ed0479755825c0a86c346f78a19081434c'

@contextmanager
def pinned_engine():
    with tempfile.TemporaryDirectory(prefix='relay-boundary-baseline-') as folder:
        package=Path(folder)/'baseline'
        package.mkdir()
        hashes={}
        for name in ('engine.py','assignments.py'):
            source=subprocess.run(['git','show',BASE_COMMIT+':constraint_relay/'+name],cwd=ROOT,check=True,capture_output=True).stdout
            (package/name).write_bytes(source)
            hashes[name]=hashlib.sha256(source).hexdigest()
        namespace='relay_boundary_baseline'
        parent=types.ModuleType(namespace)
        parent.__path__=[str(package)]
        sys.modules[namespace]=parent
        spec=importlib.util.spec_from_file_location(namespace+'.engine',package/'engine.py')
        module=importlib.util.module_from_spec(spec)
        sys.modules[spec.name]=module
        spec.loader.exec_module(module)
        try:yield module,hashes
        finally:
            for name in (namespace+'.engine',namespace+'.assignments',namespace):
                sys.modules.pop(name,None)


def typed(module,text):
    return [{'slot':row[4],'value':row[5]} for row in module.clauses(text) if row[4]]


def main():
    fixture=json.loads((ROOT/'evaluation/fixtures/source_boundaries_v1.json').read_text(encoding='utf-8'))
    canonical=json.dumps(fixture,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')
    details=[]
    matrix={arm:{'cases':0,'false_positive':0,'false_negative':0} for arm in ('before','candidate')}
    examples=[]
    with pinned_engine() as (before,hashes):
        for case in fixture['cases']:
            details.append({'id':case['id'],'before':typed(before,case['prompt']),'candidate':typed(candidate,case['prompt'])})
        # A closing fence must use the same character, at least the opening
        # length, at most three leading spaces, and no non-whitespace suffix.
        # Positive controls keep directly written prose after a valid closer.
        for outer in (chr(96),'~'):
            for inner in (chr(96),'~'):
                for opening in range(3,8):
                    for closing in range(3,9):
                        for prefix in ('',' ','  ','   ','    ','\t',' \t'):
                            for suffix in ('','text','  '):
                                expected=(inner==outer and closing>=opening and prefix in ('',' ','  ','   ') and not suffix.strip())
                                prompt=outer*opening+'text\n'+prefix+inner*closing+suffix+'\nUse pnpm.\n'+outer*opening
                                for arm,module in (('before',before),('candidate',candidate)):
                                    actual=bool(typed(module,prompt))
                                    matrix[arm]['cases']+=1
                                    matrix[arm]['false_positive']+=int(actual and not expected)
                                    matrix[arm]['false_negative']+=int(expected and not actual)
                                    if actual!=expected and len(examples)<8:
                                        examples.append({'arm':arm,'opening':opening,'closing':closing,'same_character':inner==outer,'prefix':prefix,'suffix':suffix,'expected_typed':expected,'actual_typed':actual})
    report={'schema':1,'baseline_commit':BASE_COMMIT,'baseline_source_sha256':hashes,
            'fixture_canonical_sha256':hashlib.sha256(canonical).hexdigest(),
            'fixture_cases':len(details),
            'source_boundary_false_assignments':{arm:sum(len(row[arm]) for row in details) for arm in ('before','candidate')},
            'fence_matrix':matrix,'counterexamples':examples,'details':details,'provider_calls':0,
            'limitations':[fixture['kind'],'Fence geometry is an authored lexical property, not natural-language authority inference.','This is not full CommonMark conformance, action accuracy, model compliance or product advantage.']}
    output=ROOT/'research/2026-12-16/source_boundaries_results.json'
    output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps({key:report[key] for key in ('fixture_cases','source_boundary_false_assignments','fence_matrix','provider_calls')},indent=2))
    if report['source_boundary_false_assignments']['candidate'] or matrix['candidate']['false_positive'] or matrix['candidate']['false_negative']:
        raise SystemExit('Source-boundary counterexamples remain')

if __name__=='__main__':main()

