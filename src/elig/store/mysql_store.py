"""E1.2: MySqlFactStore (DECISION D-3: MySQL) implementing FactStore protocol."""
import json
from typing import Any, Callable

from .base import DataKind, DataMode, Lookup, canonical_facts_hash, check_data_mode


class MySqlFactStore:
    """Read-only runtime FactStore backed by MySQL v_facts view (parameterized %s queries only)."""

    def __init__(
        self,
        host: str = 'localhost',
        port: int = 3306,
        user: str = 'elig_ro',
        password: str = '',
        database: str = 'eligibility',
        data_kind: DataKind = 'OFFICIAL',
        data_mode: DataMode | None = None,
        conn: Any = None,
    ):
        self.data_kind: DataKind = data_kind
        self.data_mode: DataMode = data_mode or ('demo' if data_kind == 'SYNTHETIC_DEMO' else 'production')
        if conn is not None:
            self.con = conn
        else:
            import pymysql
            self.con = pymysql.connect(host=host, port=port, user=user, password=password, database=database, autocommit=True)
        self._guard_store()

    def _fetchall(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self.con.cursor() as cur:
            cur.execute(sql, params)
            return list(cur.fetchall())

    def _fetchone(self, sql: str, params: tuple = ()) -> tuple | None:
        with self.con.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()

    def _guard_store(self) -> None:
        src_kinds = {r[0] for r in self._fetchall('SELECT DISTINCT kind FROM data_source')}
        row_kinds = {r[0] for r in self._fetchall('SELECT DISTINCT record_kind FROM student')}
        ids = {r[0] for r in self._fetchall('SELECT student_id FROM student')}
        check_data_mode(self.data_mode, src_kinds | row_kinds, ids)

    def lookup(self, student_id: str, semester: str, course: str | None) -> Lookup:
        row = self._fetchone('SELECT record_kind FROM student WHERE student_id=%s', (student_id,))
        if row is None:
            return Lookup(found=False, facts={}, as_of=None, data_kind=self.data_kind, snapshot_sha256=canonical_facts_hash({}))
        check_data_mode(self.data_mode, {row[0]}, {student_id})

        facts: dict[str, Any] = {}
        as_of_vals: list[str] = []
        rows = self._fetchall(
            "SELECT path, value, as_of FROM v_facts WHERE student_id=%s AND (semester='' OR semester=%s) AND course=''",
            (student_id, semester),
        )
        for path, val, as_of in rows:
            facts[path] = json.loads(val)
            if as_of:
                as_of_vals.append(as_of)

        if course:
            crows = self._fetchall(
                'SELECT path, value, as_of FROM v_facts WHERE student_id=%s AND semester=%s AND course=%s',
                (student_id, semester, course),
            )
            for path, val, as_of in crows:
                facts[path] = json.loads(val)
                if as_of:
                    as_of_vals.append(as_of)

        return Lookup(
            found=True,
            facts=facts,
            as_of=max(as_of_vals) if as_of_vals else None,
            data_kind=self.data_kind,
            snapshot_sha256=canonical_facts_hash(facts),
        )
