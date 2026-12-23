"""E1.2: Unit tests for MySqlFactStore (DECISION D-3: MySQL)."""
import pytest
import conftest_paths
from elig.store import ProvenanceError
from elig.store.mysql_store import MySqlFactStore


class _FakeCursor:
    def __init__(self, handler):
        self.handler = handler
        self._res = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=()):
        self._res = self.handler(sql, params)

    def fetchall(self):
        return self._res

    def fetchone(self):
        return self._res[0] if self._res else None


class _FakeMySqlConn:
    def __init__(self, handler):
        self.handler = handler

    def cursor(self):
        return _FakeCursor(self.handler)


def test_mysql_store_c4_refuses_demo_in_production():
    def h(sql, params):
        if 'FROM data_source' in sql:
            return [('SYNTHETIC_DEMO',)]
        if 'SELECT DISTINCT record_kind' in sql:
            return [('SYNTHETIC_DEMO',)]
        if 'SELECT student_id FROM student' in sql:
            return [('SYN-0001',)]
        return []

    with pytest.raises(ProvenanceError, match='production mode refused'):
        MySqlFactStore(conn=_FakeMySqlConn(h), data_kind='OFFICIAL', data_mode='production')


def test_mysql_store_lookup_preserves_null_false_zero_and_list():
    queries = []

    def h(sql, params):
        queries.append((sql, params))
        if 'FROM data_source' in sql or 'SELECT DISTINCT record_kind' in sql:
            return [('OFFICIAL',)]
        if 'SELECT student_id FROM student' in sql:
            return [('24BTECH001',)]
        if 'SELECT record_kind FROM student WHERE student_id=%s' in sql:
            return [('OFFICIAL',)] if params == ('24BTECH001',) else []
        if "AND course=''" in sql:
            return [
                ('student.years_since_enrollment', '0', '2026-01-01T00:00:00Z'),
                ('semester_record.dues.fees', 'false', '2026-01-01T00:00:00Z'),
                ('semester_record.dues.library', 'null', '2026-01-01T00:00:00Z'),
            ]
        if 'AND course=%s' in sql:
            return [('course_record.cia_percentage_each_component', '[55, 62]', '2026-01-02T00:00:00Z')]
        return []

    st = MySqlFactStore(conn=_FakeMySqlConn(h), data_kind='OFFICIAL', data_mode='production')
    assert st.lookup('MISSING', '2025-ODD', 'CS301').found is False

    lk = st.lookup('24BTECH001', '2025-ODD', 'CS301')
    assert lk.found is True
    assert lk.data_kind == 'OFFICIAL'
    assert lk.as_of == '2026-01-02T00:00:00Z'
    assert lk.facts['student.years_since_enrollment'] == 0 and lk.facts['student.years_since_enrollment'] is not False
    assert lk.facts['semester_record.dues.fees'] is False
    assert lk.facts['semester_record.dues.library'] is None
    assert lk.facts['course_record.cia_percentage_each_component'] == [55, 62]
    assert all('%s' in sql for sql, _ in queries if 'WHERE' in sql)
