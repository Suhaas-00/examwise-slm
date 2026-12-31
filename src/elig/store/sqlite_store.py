"""E1.2: Read-only runtime SqliteFactStore backed by the relational schema + v_facts view."""
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sqlite3
from typing import Any

from ..common import flatten
from .base import DataKind, DataMode, Lookup, ProvenanceError, canonical_facts_hash, check_data_mode

ROOT = Path(__file__).resolve().parents[3]


def _load_v_facts_sql() -> str:
    spec = importlib.util.spec_from_file_location('gen_v_facts', ROOT / 'scripts' / 'gen_v_facts.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.build_v_facts_sql(ROOT / 'spec')


class SqliteFactStore:
    def __init__(self, db_path: str | Path, data_kind: DataKind = 'SYNTHETIC_DEMO', data_mode: DataMode | None = None):
        self.db_path = Path(db_path).resolve()
        self.data_kind: DataKind = data_kind
        self.data_mode: DataMode = data_mode or ('demo' if data_kind == 'SYNTHETIC_DEMO' else 'production')
        uri = f'file:{self.db_path.as_posix()}?mode=ro'
        self.con = sqlite3.connect(uri, uri=True, check_same_thread=False)
        chk = self.con.execute('PRAGMA integrity_check').fetchone()
        if not chk or chk[0] != 'ok':
            raise RuntimeError(f'SQLite integrity_check failed: {chk}')
        self._guard_store()

    def _guard_store(self) -> None:
        src_kinds = {r[0] for r in self.con.execute('SELECT DISTINCT kind FROM data_source').fetchall()}
        row_kinds = {r[0] for r in self.con.execute('SELECT DISTINCT record_kind FROM student').fetchall()}
        ids = {r[0] for r in self.con.execute('SELECT student_id FROM student').fetchall()}
        check_data_mode(self.data_mode, src_kinds | row_kinds, ids)

    def lookup(self, student_id: str, semester: str, course: str | None) -> Lookup:
        row = self.con.execute('SELECT record_kind FROM student WHERE student_id=?', (student_id,)).fetchone()
        if row is None:
            return Lookup(found=False, facts={}, as_of=None, data_kind=self.data_kind, snapshot_sha256=canonical_facts_hash({}))
        check_data_mode(self.data_mode, {row[0]}, {student_id})

        facts: dict[str, Any] = {}
        as_of_vals: list[str] = []
        rows = self.con.execute(
            "SELECT path, value, as_of FROM v_facts WHERE student_id=? AND (semester='' OR semester=?) AND course=''",
            (student_id, semester),
        ).fetchall()
        for path, val, as_of in rows:
            facts[path] = json.loads(val)
            if as_of:
                as_of_vals.append(as_of)

        if course:
            crows = self.con.execute(
                'SELECT path, value, as_of FROM v_facts WHERE student_id=? AND semester=? AND course=?',
                (student_id, semester, course),
            ).fetchall()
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

    @classmethod
    def init_schema(cls, con: sqlite3.Connection) -> None:
        con.executescript((ROOT / 'spec' / 'schema_relational.sql').read_text(encoding='utf-8'))
        con.executescript(_load_v_facts_sql())

    @classmethod
    def bulk_load(
        cls,
        db_path: str | Path,
        fixtures: list[dict],
        data_kind: DataKind = 'SYNTHETIC_DEMO',
        source_id: str = 'SYN_FIXTURES',
        description: str = 'Bulk-loaded fixture records',
        loader: str = 'SqliteFactStore.bulk_load',
        content_sha256: str | None = None,
        loaded_at: str | None = None,
    ) -> None:
        now = loaded_at or datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        con = sqlite3.connect(str(db_path), check_same_thread=False)
        try:
            con.execute('PRAGMA journal_mode=WAL')
            con.execute('PRAGMA foreign_keys=ON')
            cls.init_schema(con)

            existing_kinds = {r[0] for r in con.execute('SELECT DISTINCT kind FROM data_source').fetchall()}
            if existing_kinds and existing_kinds != {data_kind}:
                raise ProvenanceError(f'Refusing mixed batch: existing {existing_kinds}, incoming {data_kind}')

            con.execute(
                'INSERT OR REPLACE INTO data_source (source_id, kind, description, loader, loaded_at, content_sha256) VALUES (?,?,?,?,?,?)',
                (source_id, data_kind, description, loader, now, content_sha256),
            )
            for fx in fixtures:
                sid = fx['student_id']
                sem = fx.get('semester') or ''
                cid = fx.get('course') or ''
                flat = flatten(fx.get('record') or {})
                as_of = fx.get('as_of') or now

                con.execute(
                    'INSERT OR REPLACE INTO student (student_id, record_kind, source_id, programme_level, programme_name, batch_year, years_since_enrollment, as_of) '
                    'VALUES (?,?,?,?,?,?,?,?)',
                    (
                        sid, data_kind, source_id,
                        flat.get('student.programme_level'),
                        flat.get('student.programme_name'),
                        flat.get('student.batch_year'),
                        flat.get('student.years_since_enrollment'),
                        as_of,
                    ),
                )
                if sem:
                    con.execute(
                        'INSERT OR REPLACE INTO semester_record (student_id, semester, overall_attendance_pct, attendance_fine_paid_before_last_working_day, dues_fees, dues_library, dues_hostel, '
                        'dues_fines, dues_exam_fees, dues_transport, dues_lab, dress_code_compliance, ese_hall_ticket_cleared_by_exam_office, '
                        'semester_aggregate_pct, year1_backlog_count, year1_and_year2_backlog_count, as_of) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (
                            sid, sem,
                            flat.get('semester_record.overall_attendance_percentage_last_working_day'),
                            _b(flat.get('semester_record.attendance_fine_paid_before_last_working_day')),
                            _b(flat.get('semester_record.dues.fees')),
                            _b(flat.get('semester_record.dues.library')),
                            _b(flat.get('semester_record.dues.hostel')),
                            _b(flat.get('semester_record.dues.fines')),
                            _b(flat.get('semester_record.dues.exam_fees')),
                            _b(flat.get('semester_record.dues.transport')),
                            _b(flat.get('semester_record.dues.lab')),
                            _b(flat.get('semester_record.dress_code_compliance')),
                            _b(flat.get('semester_record.ese_hall_ticket_cleared_by_exam_office')),
                            flat.get('semester_record.semester_aggregate_percentage'),
                            flat.get('semester_record.year1_backlog_count'),
                            flat.get('semester_record.year1_and_year2_backlog_count'),
                            as_of,
                        ),
                    )
                if sem and cid:
                    con.execute(
                        'INSERT OR IGNORE INTO course (course_id, name, course_type) VALUES (?,?,?)',
                        (cid, fx.get('course_name') or cid, fx.get('course_type')),
                    )
                    con.execute(
                        'INSERT OR REPLACE INTO course_record (student_id, semester, course_id, course_attendance_pct, mse_hall_ticket_held, '
                        'repeat_mse_attempts_used, repeat_mse_fee_paid, deputation_with_prior_information, cia_pct, practical_component_pct, '
                        'practical_ese_pct, ese_pct, course_aggregate_pct, attempts_used_including_first, '
                        'medical_claimed, medical_certificate_from_hospital, medical_days_after_return, as_of) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (
                            sid, sem, cid,
                            flat.get('course_record.course_attendance_percentage_last_working_day'),
                            _b(flat.get('course_record.mse_hall_ticket_held')),
                            flat.get('course_record.repeat_mse_attempts_used'),
                            _b(flat.get('course_record.repeat_mse_fee_paid_per_course_per_attempt')),
                            _b(flat.get('course_record.deputation_with_prior_information')),
                            flat.get('course_record.cia_percentage'),
                            flat.get('course_record.practical_component_percentage'),
                            flat.get('course_record.practical_ese_percentage'),
                            flat.get('course_record.ese_percentage'),
                            flat.get('course_record.course_aggregate_percentage'),
                            flat.get('course_record.attempts_used_including_first_per_course'),
                            _b(flat.get('course_record.medical_case.claimed')),
                            _b(flat.get('course_record.medical_case.certificate_from_hospital')),
                            flat.get('course_record.medical_case.days_after_return_to_college'),
                            as_of,
                        ),
                    )
                    con.execute('DELETE FROM cia_component WHERE student_id=? AND semester=? AND course_id=?', (sid, sem, cid))
                    comps = flat.get('course_record.cia_percentage_each_component')
                    if isinstance(comps, list):
                        for idx, val in enumerate(comps, 1):
                            con.execute(
                                'INSERT INTO cia_component (student_id, semester, course_id, component_no, pct) VALUES (?,?,?,?,?)',
                                (sid, sem, cid, idx, val),
                            )
                for path, val in flat.items():
                    if path.startswith('rule_fields.'):
                        con.execute(
                            'INSERT OR REPLACE INTO rule_field_value (student_id, semester, path, value, as_of) VALUES (?,?,?,?,?)',
                            (sid, sem, path, json.dumps(val), as_of),
                        )
            con.commit()
        finally:
            con.close()

    @classmethod
    def create_from_fixtures(cls, db_path: str | Path, fixtures: list[dict], data_kind: DataKind = 'SYNTHETIC_DEMO', source_id: str = 'SYN_FIXTURES') -> None:
        cls.bulk_load(db_path, fixtures, data_kind=data_kind, source_id=source_id)


def _b(v: Any) -> int | None:
    if v is None:
        return None
    return 1 if v else 0
