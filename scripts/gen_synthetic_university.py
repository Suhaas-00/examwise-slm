#!/usr/bin/env python3
"""E1.5: Reproducible synthetic university cohort generator (SYNTHETIC_DEMO only)."""
import argparse
import hashlib
import json
import random
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'src') not in sys.path:
    sys.path.insert(0, str(ROOT / 'src'))
from elig import oracle, prompts as P, sampling as S
from elig.common import load_spec, flatten
from elig.store.sqlite_store import SqliteFactStore, _b

PROGRAMMES = [
    ('UG', 'BTech'), ('UG', 'Architecture'), ('UG', 'BA'), ('UG', 'BSc'), ('UG', 'BCom'), ('UG', 'BBA'),
    ('PG', 'MBA'), ('PG', 'MCA'), ('PG', 'MSc(CS)'), ('PG', 'MSc(DS)'), ('PG', 'Psychology'), ('PG', 'MSc Chemistry'), ('PG', 'MCom'),
]
COURSES = [
    ('CS301', 'Algorithms', 'theory'),
    ('CS302', 'Database Systems', 'theory_and_practical'),
    ('PS110', 'Research Methods', 'theory'),
    ('AR201', 'Architectural Studio', 'practical'),
    ('MB204', 'Corporate Finance', 'theory'),
    ('BT101', 'Engineering Physics', 'theory_and_practical'),
]
FAKE_FIRST = ['Asha', 'Rohan', 'Meera', 'Vikram', 'Neha', 'Karthik', 'Divya', 'Arjun', 'Priya', 'Siddharth']
FAKE_LAST = ['Nair', 'Sharma', 'Patel', 'Rao', 'Iyer', 'Verma', 'Menon', 'Kulkarni', 'Das', 'Joshi']


def _unflatten_into(rec: dict, flat: dict) -> None:
    for k, v in flat.items():
        parts = k.split('.')
        cur = rec
        for p in parts[:-1]:
            cur = cur.setdefault(p, {})
        cur[parts[-1]] = v


def generate_cohort(seed: int, n_students: int, out_path: str | Path, source_id: str = 'SYN_DEMO_2026_01', null_rate: float = 0.12) -> dict:
    rng = random.Random(seed)
    spec = load_spec(ROOT / 'spec')
    as_of = '2026-01-01T00:00:00Z'
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()

    # Build scenario packs for every clause x achievable verdict
    scenario_records = []
    for cl in spec['clauses']:
        need = P.needed_fields(cl)
        seen_v = set()
        for _ in range(300):
            f = S.sample_for_clause(rng, spec, cl, need)
            v = oracle.decide(spec, cl['id'], f)['verdict']
            if v not in seen_v:
                seen_v.add(v)
                scenario_records.append(f)

    fixtures = []
    names = []
    emails = []
    for i in range(1, n_students + 1):
        sid = f'SYN-{i:04d}'
        fn = FAKE_FIRST[(i - 1) % len(FAKE_FIRST)]
        ln = FAKE_LAST[((i - 1) // len(FAKE_FIRST)) % len(FAKE_LAST)]
        names.append(f'{fn} {ln}')
        emails.append(f'{fn.lower()}.{ln.lower()}.{i}@example.invalid')
        lvl, prog = PROGRAMMES[(i - 1) % len(PROGRAMMES)]
        batch = rng.choice([2021, 2022, 2023, 2024, 2025])
        base_student = {
            'student_id': sid,
            'programme_level': lvl,
            'programme_name': prog,
            'batch_year': batch,
            'years_since_enrollment': 2026 - batch,
        }
        # Default layered semester + course records
        for sem in ('2025-ODD', '2025-EVEN'):
            cid, cname, ctype = COURSES[(i + (0 if sem == '2025-ODD' else 1)) % len(COURSES)]
            ov_att = None if rng.random() < null_rate else rng.choice([68, 75, 82, 85, 91])
            c_att = None if rng.random() < null_rate else rng.choice([65, 74, 75, 84, 92])
            cia = None if rng.random() < null_rate else rng.choice([35, 45, 50, 68, 82])
            rec = {
                'student': dict(base_student),
                'semester_record': {
                    'overall_attendance_percentage_last_working_day': ov_att,
                    'dues': {d: (None if rng.random() < null_rate else rng.choice([True, False])) for d in ('fees', 'library', 'hostel', 'fines', 'exam_fees', 'transport', 'lab')},
                    'dress_code_compliance': None if rng.random() < null_rate else True,
                    'ese_hall_ticket_cleared_by_exam_office': None if rng.random() < null_rate else True,
                    'semester_aggregate_percentage': None if rng.random() < null_rate else rng.choice([42, 55, 68]),
                    'year1_backlog_count': rng.choice([0, 1, 2]),
                    'year1_and_year2_backlog_count': rng.choice([0, 2, 5]),
                },
                'course_record': {
                    'course_attendance_percentage_last_working_day': c_att,
                    'mse_hall_ticket_held': None if rng.random() < null_rate else True,
                    'repeat_mse_attempts_used': rng.choice([0, 1, 2]),
                    'repeat_mse_fee_paid_per_course_per_attempt': True,
                    'deputation_with_prior_information': False,
                    'cia_percentage': cia,
                    'cia_percentage_each_component': [55, 62] if cia is not None else None,
                    'practical_component_percentage': 60 if 'practical' in ctype else None,
                    'practical_ese_percentage': 58 if 'practical' in ctype else None,
                    'ese_percentage': rng.choice([35, 45, 60, 75]),
                    'course_aggregate_percentage': rng.choice([38, 45, 62, 78]),
                    'attempts_used_including_first_per_course': rng.choice([1, 2, 3]),
                },
            }
            fixtures.append({'student_id': sid, 'semester': sem, 'course': cid, 'course_name': cname, 'course_type': ctype, 'record': rec, 'as_of': as_of})

    # Overlay scenario packs onto distinct (student, semester, course) slots so every clause x verdict is covered
    for idx, sf in enumerate(scenario_records):
        stu_idx = (idx % n_students) + 1
        sid = f'SYN-{stu_idx:04d}'
        sem = f'2024-S{(idx // n_students) + 1}'
        cid, cname, ctype = COURSES[idx % len(COURSES)]
        rec = {'student': {'student_id': sid}, 'semester_record': {}, 'course_record': {}}
        _unflatten_into(rec, sf)
        rec['student']['student_id'] = sid
        if 'years_since_enrollment' in rec['student'] and rec['student']['years_since_enrollment'] is not None and rec['student']['years_since_enrollment'] < 0:
            rec['student']['years_since_enrollment'] = 0
        fixtures.append({'student_id': sid, 'semester': sem, 'course': cid, 'course_name': cname, 'course_type': ctype, 'record': rec, 'as_of': as_of})

    SqliteFactStore.bulk_load(
        out, fixtures, data_kind='SYNTHETIC_DEMO', source_id=source_id,
        description=f'Synthetic cohort seed={seed} n={n_students} (placeholder course IDs)',
        loader='scripts/gen_synthetic_university.py',
        loaded_at=as_of,
    )
    return {'students': n_students, 'records': len(fixtures), 'names': names, 'emails': emails, 'out': str(out)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seed', type=int, default=2026)
    ap.add_argument('--students', type=int, default=120)
    ap.add_argument('--out', default='data/demo.db')
    ap.add_argument('--source-id', default='SYN_DEMO_2026_01')
    ap.add_argument('--null-rate', type=float, default=0.12)
    a = ap.parse_args()
    meta = generate_cohort(a.seed, a.students, a.out, a.source_id, a.null_rate)
    print(json.dumps({k: v for k, v in meta.items() if k not in ('names', 'emails')}, indent=2))


if __name__ == '__main__':
    main()
