"""E1.5: Synthetic cohort tests GN-01..GN-07 (tests first)."""
import hashlib
import importlib.util
import json
import sqlite3
from pathlib import Path
import conftest_paths
from conftest_paths import GOLD, EXTRA

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _db_canonical_hash(db_path: Path) -> str:
    con = sqlite3.connect(str(db_path))
    data = {}
    for tbl in ('data_source', 'student', 'course', 'semester_record', 'course_record', 'cia_component', 'rule_field_value'):
        data[tbl] = con.execute(f'SELECT * FROM {tbl} ORDER BY 1').fetchall()
    con.close()
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode('utf-8')).hexdigest()


def test_gn01_reproducible_same_seed_identical_hash(tmp_path):
    gen = _load('gen_synthetic_university')
    db1, db2 = tmp_path / 'a.db', tmp_path / 'b.db'
    gen.generate_cohort(seed=2026, n_students=60, out_path=db1, source_id='SYN_TEST')
    gen.generate_cohort(seed=2026, n_students=60, out_path=db2, source_id='SYN_TEST')
    assert _db_canonical_hash(db1) == _db_canonical_hash(db2)


def test_gn02_gn03_gn04_gn05_gn06_gn07_cohort_valid_and_covered(tmp_path):
    gen = _load('gen_synthetic_university')
    val = _load('validate_cohort')
    db = tmp_path / 'cohort.db'
    rep_path = tmp_path / 'coverage.json'
    meta = gen.generate_cohort(seed=2026, n_students=100, out_path=db, source_id='SYN_TEST')

    # GN-04: all SYN- ids, no overlap with T#### or S9xxx
    gold_ids = {c['record']['student']['student_id'] for c in GOLD if c['record'].get('student', {}).get('student_id')}
    fx_ids = {f['student_id'] for f in EXTRA['fixtures']}
    con = sqlite3.connect(str(db))
    sids = {r[0] for r in con.execute('SELECT student_id FROM student').fetchall()}
    con.close()
    assert all(s.startswith('SYN-') for s in sids)
    assert not (sids & (gold_ids | fx_ids))

    # GN-07: fake names and @example.invalid domain
    assert all(e.endswith('@example.invalid') for e in meta['emails'])
    assert len(meta['names']) == len(sids)

    # GN-02, GN-03, GN-05: validate_cohort passes & covers every clause x achievable verdict
    res = val.validate_db(db, out_report=rep_path)
    assert res['valid'] is True, res['errors']
    assert res['uncovered_pairs'] == [], res['uncovered_pairs']
    assert 0.0 <= res['observed_null_rate'] <= 1.0
