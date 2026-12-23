#!/usr/bin/env python3
"""GB-0: Prompt parity snapshot. Hashes every prompt builder's output over the fixed sample.
Usage:
  python scripts/prompt_snapshot.py --record [--out spec/golden/prompt_snapshot.json]
  python scripts/prompt_snapshot.py --check  [--out spec/golden/prompt_snapshot.json]
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig import prompts as P
from elig.common import flatten, load_spec

DEFAULT_OUT = ROOT / 'spec' / 'golden' / 'prompt_snapshot.json'


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def compute_hashes() -> dict:
    spec = load_spec(ROOT / 'spec')
    gold = json.loads((ROOT / 'spec' / 'test.json').read_text(encoding='utf-8'))
    extra = json.loads((ROOT / 'spec' / 'test_extra.json').read_text(encoding='utf-8'))
    hashes = {
        'sys:EXTRACT': _sha(P.SYS_EXTRACT),
        'sys:DECIDE': _sha(P.SYS_DECIDE),
        'sys:AGGREGATE': _sha(P.SYS_AGGREGATE),
        'sys:POLICY': _sha(P.SYS_POLICY),
    }
    for i, c in enumerate(gold, 1):
        hashes[f'decide:G-{i:03d}'] = _sha(P.decide_prompt(spec, c['expected_clause'], flatten(c['record']), True))
    for c in extra['extract_cases']:
        hashes[f"extract:{c['id']}"] = _sha(P.extract_prompt(spec, c['question']))
    for c in extra['policy_cases']:
        hashes[f"policy:{c['id']}"] = _sha(P.policy_prompt(spec, c['clause_ids'], c['question']))
    for tid, t in sorted(spec['topics'].items()):
        dummy = [{'clause': cid, 'verdict': 'ELIGIBLE', 'missing': [], 'explanation': 'ok'} for cid in t['clauses']]
        hashes[f'aggregate:{tid}'] = _sha(P.aggregate_prompt(spec, tid, dummy))
    return hashes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--record', action='store_true')
    g.add_argument('--check', action='store_true')
    ap.add_argument('--out', default=str(DEFAULT_OUT))
    a = ap.parse_args(argv)
    out = Path(a.out)
    cur = compute_hashes()
    if a.record:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({'schema': 1, 'count': len(cur), 'hashes': cur}, indent=2), encoding='utf-8')
        print(f'recorded {len(cur)} prompt hashes to {out}')
        return 0
    if not out.exists():
        print(f'MISSING snapshot: {out}')
        return 1
    saved = json.loads(out.read_text(encoding='utf-8'))['hashes']
    changed = [k for k in sorted(set(saved) | set(cur)) if saved.get(k) != cur.get(k)]
    if changed:
        print(f'PROMPT SNAPSHOT MISMATCH ({len(changed)} keys changed):')
        for k in changed[:20]:
            print(f'  {k}: saved={str(saved.get(k))[:12]} cur={str(cur.get(k))[:12]}')
        return 1
    print(f'PROMPT SNAPSHOT OK ({len(cur)} hashes identical)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
