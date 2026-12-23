#!/usr/bin/env python3
"""Phase 03: cross-check the user's golden test.json (and the extra cases) against the oracle. Writes reports/golden_crosscheck.json.
Exit 1 if any disagreement is not listed in rules.compiled.yml meta.accepted_golden_disagreements (user-signed)."""
import hashlib, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig import oracle
from elig.common import load_spec, load_json, flatten

spec = load_spec(ROOT / 'spec'); gold = load_json(ROOT / 'spec' / 'test.json'); extra = load_json(ROOT / 'spec' / 'test_extra.json')
accepted = set(spec['meta'].get('accepted_golden_disagreements') or [])
sha = lambda p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
dis = []
for i, c in enumerate(gold, 1):
    got = oracle.decide(spec, c['expected_clause'], flatten(c['record']))
    if got['verdict'] != c['expected_verdict']:
        dis.append({'case': i, 'clause': c['expected_clause'], 'golden': c['expected_verdict'], 'compiled_rules_say': got['verdict'],
                    'golden_reason': c['reason'], 'oracle_explanation': got['explanation'], 'accepted': i in accepted})
xdis = [c['id'] for c in extra['decide_cases_extra'] if oracle.decide(spec, c['clause'], flatten(c['record']), c['found'])['verdict'] != c['expected_verdict']]
unresolved = [d for d in dis if not d['accepted']]
rep = {'golden_cases': len(gold), 'golden_disagreements': dis, 'extra_cases': len(extra['decide_cases_extra']), 'extra_disagreements': xdis,
       'sha256': {n: sha(f'spec/{n}') for n in ('rules.yml', 'rules.compiled.yml', 'test.json', 'test_extra.json', 'decisions.yml')},
       'result': 'AGREE' if not unresolved and not xdis else 'DISAGREE'}
Path(ROOT / 'reports').mkdir(exist_ok=True); json.dump(rep, open(ROOT / 'reports' / 'golden_crosscheck.json', 'w'), indent=2)
print(f"golden {len(gold) - len(dis)}/{len(gold)} agree; unresolved disagreements: {[d['case'] for d in unresolved]}; extra disagreements: {xdis}; result {rep['result']}")
for d in unresolved:
    print(f"  case {d['case']} {d['clause']}: golden={d['golden']} compiled={d['compiled_rules_say']}\n    golden says: {d['golden_reason']}\n    compiled says: {d['oracle_explanation']}")
sys.exit(0 if rep['result'] == 'AGREE' else 1)
