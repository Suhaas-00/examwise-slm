"""E1.4: Provenance controls C1-C8 tests (PV-01..PV-08)."""
import json
import sqlite3
import pytest
import conftest_paths
from conftest_paths import GOLD, EXTRA
from elig.store import ProvenanceError, check_data_mode
from elig.store.sqlite_store import SqliteFactStore


def test_pv01_c1_check_constraint_rejects_mismatched_ids(tmp_path):
    db = tmp_path / 'c1.db'
    con = sqlite3.connect(str(db))
    con.execute('PRAGMA foreign_keys=ON')
    SqliteFactStore.init_schema(con)
    con.execute("INSERT INTO data_source VALUES ('SYN_1','SYNTHETIC_DEMO','d','l','2026-01-01','h')")
    con.execute("INSERT INTO data_source VALUES ('OFF_1','OFFICIAL','d','l','2026-01-01','h')")
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO student (student_id, record_kind, source_id, as_of) VALUES ('S1234','SYNTHETIC_DEMO','SYN_1','2026-01-01')")
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO student (student_id, record_kind, source_id, as_of) VALUES ('SYN-1','OFFICIAL','OFF_1','2026-01-01')")
    con.close()


def test_pv02_c2_fk_rejects_student_without_data_source(tmp_path):
    db = tmp_path / 'c2.db'
    con = sqlite3.connect(str(db))
    con.execute('PRAGMA foreign_keys=ON')
    SqliteFactStore.init_schema(con)
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO student (student_id, record_kind, source_id, as_of) VALUES ('SYN-0001','SYNTHETIC_DEMO','MISSING_SRC','2026-01-01')")
    con.close()


def test_pv03_c4_production_refuses_demo_store(tmp_path):
    db = tmp_path / 'demo.db'
    SqliteFactStore.create_from_fixtures(db, [{'student_id': 'SYN-0001', 'semester': '2025-ODD', 'course': 'CS301', 'record': {'student': {'programme_level': 'UG'}}}], data_kind='SYNTHETIC_DEMO', source_id='SYN_1')
    with pytest.raises(ProvenanceError, match='production mode refused'):
        SqliteFactStore(db, data_kind='OFFICIAL', data_mode='production')


def test_pv04_c4_demo_refuses_official_store(tmp_path):
    db = tmp_path / 'official.db'
    SqliteFactStore.create_from_fixtures(db, [{'student_id': '24BTECH001', 'semester': '2025-ODD', 'course': 'CS301', 'record': {'student': {'programme_level': 'UG'}}}], data_kind='OFFICIAL', source_id='OFF_1')
    with pytest.raises(ProvenanceError, match='demo mode refused'):
        SqliteFactStore(db, data_kind='SYNTHETIC_DEMO', data_mode='demo')


def test_pv05_c5_lookup_carries_data_kind(tmp_path):
    db = tmp_path / 'demo.db'
    SqliteFactStore.create_from_fixtures(db, [{'student_id': 'SYN-0001', 'semester': '2025-ODD', 'course': 'CS301', 'record': {'student': {'programme_level': 'UG'}}}])
    st = SqliteFactStore(db, data_kind='SYNTHETIC_DEMO')
    assert st.lookup('SYN-0001', '2025-ODD', 'CS301').data_kind == 'SYNTHETIC_DEMO'


def test_pv06_c6_mixed_batch_refused(tmp_path):
    db = tmp_path / 'mix.db'
    SqliteFactStore.bulk_load(db, [{'student_id': 'SYN-0001', 'semester': '2025-ODD', 'course': 'CS301', 'record': {}}], data_kind='SYNTHETIC_DEMO', source_id='SYN_1')
    with pytest.raises(ProvenanceError, match='Refusing mixed batch'):
        SqliteFactStore.bulk_load(db, [{'student_id': '24BTECH001', 'semester': '2025-ODD', 'course': 'CS301', 'record': {}}], data_kind='OFFICIAL', source_id='OFF_1')


def test_pv07_c7_check_data_mode_rejects_unknown_mode():
    with pytest.raises(ProvenanceError):
        check_data_mode('staging', {'SYNTHETIC_DEMO'})


def test_pv08_c8_no_golden_or_fixture_overlap_in_synthetic_ids():
    gold_ids = {c['record']['student']['student_id'] for c in GOLD if c['record'].get('student', {}).get('student_id')}
    fx_ids = {f['student_id'] for f in EXTRA['fixtures']}
    assert not any(sid.startswith('SYN-') for sid in gold_ids | fx_ids)
