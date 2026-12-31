#!/usr/bin/env python3
"""Phase E7 (CP-E7-3): Binary clause non-regression checker comparing v1 and v2 evaluation reports."""
import argparse
import json
import sys
from pathlib import Path


def _parse_ratio(s: str) -> tuple[int, int]:
    a, b = s.split('/')
    return int(a), int(b)


def compare_evals(v1: dict, v2: dict) -> dict:
    v1_c = v1.get('decide_golden_by_clause') or {}
    v2_c = v2.get('decide_golden_by_clause') or {}
    regressions = []
    for cid, r1 in sorted(v1_c.items()):
        ok1, n1 = _parse_ratio(r1)
        r2 = v2_c.get(cid)
        if r2 is None:
            regressions.append({'clause': cid, 'v1': r1, 'v2': 'MISSING', 'delta': -ok1})
            continue
        ok2, n2 = _parse_ratio(r2)
        if ok2 < ok1:
            regressions.append({'clause': cid, 'v1': r1, 'v2': r2, 'delta': ok2 - ok1})
    return {
        'clauses_checked': len(v1_c),
        'regressions': regressions,
        'passed': len(regressions) == 0,
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--v1', default='reports/eval_golden.json')
    ap.add_argument('--v2', required=True)
    ap.add_argument('--out', default='reports/clause_nonregression.json')
    a = ap.parse_args(argv)
    rep = compare_evals(
        json.loads(Path(a.v1).read_text(encoding='utf-8')),
        json.loads(Path(a.v2).read_text(encoding='utf-8')),
    )
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(rep, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(rep, indent=2))
    return 0 if rep['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
