"""E6: ETL, quality gate, rollback, shadow_compare, and oracle_replay tests ET-01..ET-07 (tests first)."""
import importlib.util
import json
import sqlite3
from pathlib import Path
import pytest

import conftest_paths  # noqa: F401
from conftest_paths import ROOT


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_csv(path: Path, rows: list[dict]):
    import csv
    cols = list(rows[0].keys())
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def _base_rows(n=10):
    return [
        {
            'student_id': f'S{1000 + i}',
            'semester': '2025-ODD',
            'course': 'CS301',
            'course_attendance_percentage_last_working_day': '85',
            'overall_attendance_percentage_last_working_day': '88',
            'cia_percentage': '70',
        }
        for i in range(n)
    ]


def test_et_01_06_reject_bad_percentage_and_duplicate_pk_leaving_previous_live(tmp_path):
    etl = _load('etl_erp')
    db = tmp_path / 'official.db'
    c1 = tmp_path / 'export1.csv'
    _write_csv(c1, _base_rows(4))
    res1 = etl.run_etl(c1, db, ROOT / 'config' / 'etl_mapping.yml', allow_unverified_test=True)
    assert res1['status'] == 'OK'

    # ET-01: percentage 101 rejected; previous snapshot intact
    bad_rows = _base_rows(4)
    bad_rows[0]['course_attendance_percentage_last_working_day'] = '101'
    c2 = tmp_path / 'export_bad_pct.csv'
    _write_csv(c2, bad_rows)
    res2 = etl.run_etl(c2, db, ROOT / 'config' / 'etl_mapping.yml', allow_unverified_test=True)
    assert res2['status'] == 'REJECTED'
    assert 'range' in ' '.join(res2['errors']).lower()
    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(*) FROM facts WHERE val = '101'").fetchone()[0] == 0
    con.close()

    # ET-06: duplicate primary key rejected
    dup_rows = _base_rows(3) + [_base_rows(1)[0]]
    c3 = tmp_path / 'export_dup.csv'
    _write_csv(c3, dup_rows)
    res3 = etl.run_etl(c3, db, ROOT / 'config' / 'etl_mapping.yml', allow_unverified_test=True)
    assert res3['status'] == 'REJECTED'
    assert 'duplicate' in ' '.join(res3['errors']).lower()


def test_et_02_03_07_null_jump_extra_cols_and_row_drop_flagged(tmp_path):
    etl = _load('etl_erp')
    db = tmp_path / 'official.db'
    c1 = tmp_path / 'export1.csv'
    _write_csv(c1, _base_rows(10))
    assert etl.run_etl(c1, db, ROOT / 'config' / 'etl_mapping.yml', allow_unverified_test=True)['status'] == 'OK'

    # ET-02 (NULL jump), ET-03 (extra column dropped), ET-07 (row drop from 10 to 2)
    rows2 = _base_rows(2)
    for r in rows2:
        r['cia_percentage'] = ''
        r['secret_extra_col'] = 'ignored'
    c2 = tmp_path / 'export2.csv'
    _write_csv(c2, rows2)
    res2 = etl.run_etl(c2, db, ROOT / 'config' / 'etl_mapping.yml', allow_unverified_test=True)
    assert res2['status'] == 'OK'
    assert 'secret_extra_col' in res2['dropped_columns']
    flags_txt = ' '.join(res2['flags']).lower()
    assert 'null' in flags_txt
    assert 'row_count' in flags_txt


def test_et_04_05_mid_load_failure_and_rollback(tmp_path):
    etl = _load('etl_erp')
    db = tmp_path / 'official.db'
    c1 = tmp_path / 'export1.csv'
    _write_csv(c1, _base_rows(3))
    assert etl.run_etl(c1, db, ROOT / 'config' / 'etl_mapping.yml', allow_unverified_test=True)['status'] == 'OK'

    # ET-04: simulated crash mid-load leaves previous snapshot intact
    c2 = tmp_path / 'export2.csv'
    _write_csv(c2, _base_rows(5))
    with pytest.raises(RuntimeError):
        etl.run_etl(c2, db, ROOT / 'config' / 'etl_mapping.yml', allow_unverified_test=True, _crash_before_swap=True)
    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(DISTINCT student_id) FROM facts").fetchone()[0] == 3
    con.close()

    # Load 5 rows cleanly, then ET-05 rollback restores 3-student snapshot
    assert etl.run_etl(c2, db, ROOT / 'config' / 'etl_mapping.yml', allow_unverified_test=True)['status'] == 'OK'
    etl.rollback_etl(db)
    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(DISTINCT student_id) FROM facts").fetchone()[0] == 3
    con.close()


def test_privacy_gate_refuses_official_load_without_privacy_signed(tmp_path):
    etl = _load('etl_erp')
    db = tmp_path / 'official.db'
    c1 = tmp_path / 'export1.csv'
    unsigned = tmp_path / 'decisions_unsigned.yml'
    unsigned.write_text('accepted_golden_disagreements: [9]\n', encoding='utf-8')
    _write_csv(c1, _base_rows(2))
    res = etl.run_etl(c1, db, ROOT / 'config' / 'etl_mapping.yml', allow_unverified_test=False, decisions_path=unsigned)
    assert res['status'] == 'BLOCKED'
    assert 'PRIVACY SIGNED' in ' '.join(res['errors'])


def test_shadow_compare_and_oracle_replay(tmp_path):
    sh = _load('shadow_compare')
    staff_csv = tmp_path / 'staff.csv'
    _write_csv(staff_csv, [
        {'student_ref': 'SYN-0001', 'exam': 'mse_eligibility', 'course': 'CS301', 'staff_decision': 'ELIGIBLE'},
        {'student_ref': 'SYN-0002', 'exam': 'mse_eligibility', 'course': 'CS301', 'staff_decision': 'ELIGIBLE'},
    ])
    bot_out = [
        {'student_ref': 'SYN-0001', 'topic': 'mse_eligibility', 'course': 'CS301', 'verdict': 'ELIGIBLE', 'clauses': ['R01-MSE-ATT-75']},
        {'student_ref': 'SYN-0002', 'topic': 'mse_eligibility', 'course': 'CS301', 'verdict': 'NOT_ELIGIBLE', 'clauses': ['R01-MSE-ATT-75']},
    ]
    rep = sh.compare_decisions(staff_csv, bot_out)
    assert rep['total'] == 2
    assert rep['agreed'] == 1
    assert len(rep['disagreements']) == 1

    orp = _load('oracle_replay')
    out_rep = orp.replay_db(ROOT / 'data' / 'demo.db', ROOT / 'spec', limit=5)
    assert out_rep['students_replayed'] == 5
    assert 'by_clause' in out_rep
