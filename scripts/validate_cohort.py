#!/usr/bin/env python3
"""E1.5: Validate synthetic cohort DB (ranges, types, provenance, invariants) and write reports/cohort_coverage.json."""
import argparse
import json
import random
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'src') not in sys.path:
    sys.path.insert(0, str(ROOT / 'src'))
from elig import oracle, prompts as P, sampling as S
from elig.common import load_spec
from elig.store.sqlite_store import SqliteFactStore


def validate_db(db_path: str | Path, out_report: str | Path = 'reports/cohort_coverage.json') -> dict:
    spec = load_spec(ROOT / 'spec')
    st = SqliteFactStore(db_path, data_kind='SYNTHETIC_DEMO', data_mode='demo')
    con = st.con
    errors = []

    # Check IDs & provenance
    sids = [r[0] for r in con.execute('SELECT student_id FROM student').fetchall()]
    bad_ids = [s for s in sids if not s.startswith('SYN-')]
    if bad_ids:
        errors.append(f'Non-SYN ids in demo DB: {bad_ids[:5]}')

    # Check NULL rate on v_facts
    tot, nulls = con.execute("SELECT COUNT(*), SUM(CASE WHEN value='null' THEN 1 ELSE 0 END) FROM v_facts").fetchone()
    obs_null = round((nulls or 0) / max(1, tot), 4)

    # Check numeric ranges
    bad_pct = con.execute('SELECT COUNT(*) FROM semester_record WHERE overall_attendance_pct < 0 OR overall_attendance_pct > 100').fetchone()[0]
    if bad_pct:
        errors.append(f'Out-of-range overall_attendance_pct: {bad_pct}')

    # Tabulate oracle coverage across all (student_id, semester, course_id)
    slots = con.execute('SELECT student_id, semester, course_id FROM course_record').fetchall()
    coverage = {cl['id']: {} for cl in spec['clauses']}
    for sid, sem, cid in slots:
        lk = st.lookup(sid, sem, cid)
        for cl in spec['clauses']:
            v = oracle.decide(spec, cl['id'], lk.facts, lk.found)['verdict']
            coverage[cl['id']][v] = coverage[cl['id']].get(v, 0) + 1

    # Determine achievable verdicts per clause via sampler
    rng = random.Random(2026)
    uncovered = []
    for cl in spec['clauses']:
        need = P.needed_fields(cl)
        achievable = set()
        for _ in range(300):
            achievable.add(oracle.decide(spec, cl['id'], S.sample_for_clause(rng, spec, cl, need))['verdict'])
        for v in sorted(achievable):
            if coverage[cl['id']].get(v, 0) < 1:
                uncovered.append({'clause': cl['id'], 'verdict': v})

    rep = {
        'db': str(db_path),
        'students': len(sids),
        'slots': len(slots),
        'observed_null_rate': obs_null,
        'valid': len(errors) == 0 and len(uncovered) == 0,
        'errors': errors,
        'uncovered_pairs': uncovered,
        'coverage': coverage,
    }
    out = Path(out_report)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=2), encoding='utf-8')
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', default='data/demo.db')
    ap.add_argument('--out', default='reports/cohort_coverage.json')
    a = ap.parse_args()
    rep = validate_db(a.db, a.out)
    print(f"valid={rep['valid']} students={rep['students']} slots={rep['slots']} uncovered={len(rep['uncovered_pairs'])}")
    sys.exit(0 if rep['valid'] else 1)


if __name__ == '__main__':
    main()
