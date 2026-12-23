"""E1.1: FactStore contract test suite SC-01..SC-12 and VF-01 (tests first)."""
import hashlib
import json
from pathlib import Path
import pytest
import conftest_paths
from conftest_paths import EXTRA
from elig.common import fixture_facts, flatten
from elig.runtime import connect, seed, lookup


def _canonical_hash(facts: dict) -> str:
    return hashlib.sha256(json.dumps(facts, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


class LegacyLookupStore:
    """Thin wrapper around legacy runtime.connect/seed/lookup to verify the contract."""
    def __init__(self, fixtures, data_kind='SYNTHETIC_DEMO'):
        self.data_kind = data_kind
        self.con = connect(':memory:')
        seed(self.con, fixtures)

    def lookup(self, student_id, semester, course):
        found, facts = lookup(self.con, student_id, semester, course)
        return type('LookupResult', (), {
            'found': found,
            'facts': facts,
            'as_of': None,
            'data_kind': self.data_kind,
            'snapshot_sha256': _canonical_hash(facts),
        })()


def _factories():
    facs = [('legacy', lambda fx, tmp_path: LegacyLookupStore(fx))]
    try:
        from elig.store.sqlite_store import SqliteFactStore
        def _mk_sqlite(fx, tmp_path):
            db = tmp_path / 'contract.db'
            SqliteFactStore.create_from_fixtures(db, fx, data_kind='SYNTHETIC_DEMO', source_id='TEST_SRC')
            return SqliteFactStore(db, data_kind='SYNTHETIC_DEMO')
        facs.append(('sqlite_store', _mk_sqlite))
    except ImportError:
        pass
    return facs


@pytest.fixture(params=_factories(), ids=lambda x: x[0])
def store_maker(request, tmp_path):
    name, fn = request.param
    return name, (lambda fx: fn(fx, tmp_path))


def test_sc01_absent_and_null_both_none(store_maker):
    _, make = store_maker
    st = make([{'student_id': 'SYN-0001', 'semester': '2025-ODD', 'course': 'CS301',
                'record': {'student': {'programme_level': 'UG'}, 'semester_record': {'dues': {'fees': None}}, 'course_record': {}}}])
    lk = st.lookup('SYN-0001', '2025-ODD', 'CS301')
    assert lk.found is True
    assert lk.facts.get('semester_record.dues.fees') is None
    assert lk.facts.get('semester_record.dues.library') is None


def test_sc02_unknown_student(store_maker):
    _, make = store_maker
    st = make(EXTRA['fixtures'])
    lk = st.lookup('SYN-9999', '2025-ODD', 'CS301')
    assert lk.found is False and lk.facts == {}


def test_sc03_student_level_fact_across_semesters(store_maker):
    _, make = store_maker
    st = make([{'student_id': 'SYN-0001', 'semester': '2025-ODD', 'course': 'CS301',
                'record': {'student': {'programme_level': 'UG'}, 'semester_record': {}, 'course_record': {}}}])
    assert st.lookup('SYN-0001', '2025-EVEN', 'CS301').facts['student.programme_level'] == 'UG'


def test_sc04_course_level_fact_isolated(store_maker):
    _, make = store_maker
    st = make([{'student_id': 'SYN-0001', 'semester': '2025-ODD', 'course': 'CS301',
                'record': {'student': {'programme_level': 'UG'}, 'semester_record': {},
                           'course_record': {'course_attendance_percentage_last_working_day': 82}}}])
    assert st.lookup('SYN-0001', '2025-ODD', 'CS301').facts['course_record.course_attendance_percentage_last_working_day'] == 82
    assert 'course_record.course_attendance_percentage_last_working_day' not in st.lookup('SYN-0001', '2025-ODD', 'CS302').facts


def test_sc05_semester_level_fact_isolated(store_maker):
    _, make = store_maker
    st = make([{'student_id': 'SYN-0001', 'semester': '2025-ODD', 'course': 'CS301',
                'record': {'student': {'programme_level': 'UG'},
                           'semester_record': {'overall_attendance_percentage_last_working_day': 88}, 'course_record': {}}}])
    assert st.lookup('SYN-0001', '2025-ODD', 'CS301').facts['semester_record.overall_attendance_percentage_last_working_day'] == 88
    assert 'semester_record.overall_attendance_percentage_last_working_day' not in st.lookup('SYN-0001', '2025-EVEN', 'CS301').facts


def test_sc06_sc07_list_roundtrip_and_empty_list_none(store_maker):
    _, make = store_maker
    st = make([
        {'student_id': 'SYN-0001', 'semester': '2025-ODD', 'course': 'CS301',
         'record': {'student': {}, 'semester_record': {}, 'course_record': {'cia_percentage_each_component': [55, 62]}}},
        {'student_id': 'SYN-0002', 'semester': '2025-ODD', 'course': 'CS301',
         'record': {'student': {}, 'semester_record': {}, 'course_record': {'cia_percentage_each_component': []}}},
    ])
    assert st.lookup('SYN-0001', '2025-ODD', 'CS301').facts['course_record.cia_percentage_each_component'] == [55, 62]
    assert st.lookup('SYN-0002', '2025-ODD', 'CS301').facts.get('course_record.cia_percentage_each_component') is None


def test_sc08_sc09_false_and_zero_preserved(store_maker):
    _, make = store_maker
    st = make([{'student_id': 'SYN-0001', 'semester': '2025-ODD', 'course': 'CS301',
                'record': {'student': {'years_since_enrollment': 0},
                           'semester_record': {'dues': {'fees': False}}, 'course_record': {}}}])
    facts = st.lookup('SYN-0001', '2025-ODD', 'CS301').facts
    assert facts['semester_record.dues.fees'] is False
    assert facts['student.years_since_enrollment'] == 0 and facts['student.years_since_enrollment'] is not False


def test_sc10_data_kind_matches_store(store_maker):
    _, make = store_maker
    st = make(EXTRA['fixtures'])
    assert st.data_kind == 'SYNTHETIC_DEMO'
    assert st.lookup('S9001', '2025-ODD', 'CS301').data_kind == 'SYNTHETIC_DEMO'


def test_sc11_readonly_connection_rejects_write(store_maker):
    name, make = store_maker
    if name == 'legacy':
        pytest.skip('legacy :memory: wrapper has no read-only mode')
    st = make(EXTRA['fixtures'])
    with pytest.raises(Exception):
        st.con.execute("INSERT INTO data_source VALUES ('X','SYNTHETIC_DEMO','x','x','2026-01-01','x')")


def test_sc12_snapshot_sha256_deterministic_and_sensitive(store_maker):
    _, make = store_maker
    st1 = make([{'student_id': 'SYN-0001', 'semester': '2025-ODD', 'course': 'CS301',
                 'record': {'student': {'programme_level': 'UG'}, 'semester_record': {}, 'course_record': {}}}])
    h1 = st1.lookup('SYN-0001', '2025-ODD', 'CS301').snapshot_sha256
    h2 = st1.lookup('SYN-0001', '2025-ODD', 'CS301').snapshot_sha256
    assert h1 == h2
    st2 = make([{'student_id': 'SYN-0001', 'semester': '2025-ODD', 'course': 'CS301',
                 'record': {'student': {'programme_level': 'PG'}, 'semester_record': {}, 'course_record': {}}}])
    assert st2.lookup('SYN-0001', '2025-ODD', 'CS301').snapshot_sha256 != h1


def test_vf01_fixture_parity_with_legacy_lookup(store_maker):
    _, make = store_maker
    st = make(EXTRA['fixtures'])
    for fx in EXTRA['fixtures']:
        expected_found, expected_facts = fixture_facts(EXTRA['fixtures'], fx['student_id'], fx['semester'], fx['course'])
        lk = st.lookup(fx['student_id'], fx['semester'], fx['course'])
        assert lk.found == expected_found
        for k, v in expected_facts.items():
            if v is not None:
                assert lk.facts.get(k) == v, f"{fx['student_id']} {k}: {lk.facts.get(k)} != {v}"
