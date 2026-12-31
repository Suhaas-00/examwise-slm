#!/usr/bin/env python3
"""E1.3: Generate the SQLite v_facts VIEW from spec/rules.compiled.yml field registry so paths cannot drift."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'src') not in sys.path:
    sys.path.insert(0, str(ROOT / 'src'))
from elig.common import load_spec

COLUMN_MAP = {
    'student.student_id': ('student', 'student_id', 'str'),
    'student.programme_level': ('student', 'programme_level', 'str'),
    'student.programme_name': ('student', 'programme_name', 'str'),
    'student.batch_year': ('student', 'batch_year', 'num'),
    'student.years_since_enrollment': ('student', 'years_since_enrollment', 'num'),
    'semester_record.overall_attendance_percentage_last_working_day': ('semester_record', 'overall_attendance_pct', 'num'),
    'semester_record.attendance_fine_paid_before_last_working_day': ('semester_record', 'attendance_fine_paid_before_last_working_day', 'bool'),
    'semester_record.dues.fees': ('semester_record', 'dues_fees', 'bool'),
    'semester_record.dues.library': ('semester_record', 'dues_library', 'bool'),
    'semester_record.dues.hostel': ('semester_record', 'dues_hostel', 'bool'),
    'semester_record.dues.fines': ('semester_record', 'dues_fines', 'bool'),
    'semester_record.dues.exam_fees': ('semester_record', 'dues_exam_fees', 'bool'),
    'semester_record.dues.transport': ('semester_record', 'dues_transport', 'bool'),
    'semester_record.dues.lab': ('semester_record', 'dues_lab', 'bool'),
    'semester_record.dress_code_compliance': ('semester_record', 'dress_code_compliance', 'bool'),
    'semester_record.ese_hall_ticket_cleared_by_exam_office': ('semester_record', 'ese_hall_ticket_cleared_by_exam_office', 'bool'),
    'semester_record.semester_aggregate_percentage': ('semester_record', 'semester_aggregate_pct', 'num'),
    'semester_record.year1_backlog_count': ('semester_record', 'year1_backlog_count', 'num'),
    'semester_record.year1_and_year2_backlog_count': ('semester_record', 'year1_and_year2_backlog_count', 'num'),
    'course_record.course_attendance_percentage_last_working_day': ('course_record', 'course_attendance_pct', 'num'),
    'course_record.mse_hall_ticket_held': ('course_record', 'mse_hall_ticket_held', 'bool'),
    'course_record.repeat_mse_attempts_used': ('course_record', 'repeat_mse_attempts_used', 'num'),
    'course_record.repeat_mse_fee_paid_per_course_per_attempt': ('course_record', 'repeat_mse_fee_paid', 'bool'),
    'course_record.deputation_with_prior_information': ('course_record', 'deputation_with_prior_information', 'bool'),
    'course_record.cia_percentage': ('course_record', 'cia_pct', 'num'),
    'course_record.practical_component_percentage': ('course_record', 'practical_component_pct', 'num'),
    'course_record.practical_ese_percentage': ('course_record', 'practical_ese_pct', 'num'),
    'course_record.ese_percentage': ('course_record', 'ese_pct', 'num'),
    'course_record.course_aggregate_percentage': ('course_record', 'course_aggregate_pct', 'num'),
    'course_record.attempts_used_including_first_per_course': ('course_record', 'attempts_used_including_first', 'num'),
    'course_record.medical_case.claimed': ('course_record', 'medical_claimed', 'bool'),
    'course_record.medical_case.certificate_from_hospital': ('course_record', 'medical_certificate_from_hospital', 'bool'),
    'course_record.medical_case.days_after_return_to_college': ('course_record', 'medical_days_after_return', 'num'),
}


def _json_expr(col: str, kind: str) -> str:
    if kind == 'bool':
        return f"CASE WHEN {col} IS NULL THEN 'null' WHEN {col} = 0 THEN 'false' ELSE 'true' END"
    return f"CASE WHEN {col} IS NULL THEN 'null' ELSE json_quote({col}) END"


def build_v_facts_sql(spec_dir=None) -> str:
    spec = load_spec(spec_dir or (ROOT / 'spec'))
    selects = []
    for path in sorted(spec['fields'].keys()):
        if path == 'course_record.cia_percentage_each_component':
            selects.append(
                "SELECT cr.student_id, cr.semester, cr.course_id AS course, "
                "'course_record.cia_percentage_each_component' AS path, "
                "COALESCE((SELECT CASE WHEN COUNT(c.pct)=0 THEN 'null' ELSE json_group_array(c.pct) END "
                "FROM (SELECT pct FROM cia_component c WHERE c.student_id=cr.student_id AND c.semester=cr.semester AND c.course_id=cr.course_id ORDER BY c.component_no) c), 'null') AS value, "
                "cr.as_of "
                "FROM course_record cr"
            )
            continue
        if path.startswith('rule_fields.'):
            continue
        table, col, kind = COLUMN_MAP[path]
        sem_expr = "''" if table == 'student' else 'semester'
        course_expr = 'course_id' if table == 'course_record' else "''"
        selects.append(
            f"SELECT student_id, {sem_expr} AS semester, {course_expr} AS course, "
            f"'{path}' AS path, {_json_expr(col, kind)} AS value, as_of FROM {table}"
        )
    selects.append("SELECT student_id, semester, '' AS course, path, value, as_of FROM rule_field_value")
    return "DROP VIEW IF EXISTS v_facts;\nCREATE VIEW v_facts AS\n" + "\nUNION ALL\n".join(selects) + ";\n"


if __name__ == '__main__':
    print(build_v_facts_sql())
