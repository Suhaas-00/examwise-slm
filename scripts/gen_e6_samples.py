#!/usr/bin/env python3
"""Generate synthetic E6 ERP export sample + shadow comparison files (SYN-* only, zero real PII)."""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig import oracle
from elig.common import load_spec, flatten


SYN_COHORT = [
    {
        'student_id': 'SYN-1001', 'semester': '2026-ODD', 'course': 'CS301',
        'course_type': 'theory', 'programme_level': 'UG', 'programme_name': 'BTech',
        'batch_year': 2023, 'years_since_enrollment': 3,
        'course_attendance_percentage_last_working_day': 88,
        'overall_attendance_percentage_last_working_day': 91,
        'attendance_fine_paid_before_last_working_day': '',
        'medical_claimed': 'false', 'medical_certificate_from_hospital': '', 'medical_days_after_return': '',
        'cia_percentage': 72, 'ese_percentage': 68, 'course_aggregate_percentage': 70,
        'mse_hall_ticket_held': 'true', 'ese_hall_ticket_cleared_by_exam_office': 'true',
        'dress_code_compliance': 'true',
        'application_submitted_before_deadline': 'true', 'courses_in_cia_repeat': 0,
        'failed_ese_courses_count': 0, 'failed_final_semester_courses': 'false',
        'failed_trimester_number': '', 'final_year_odd_semester_backlog': 'false',
        'in_final_semester_with_penultimate_backlog': 'false',
        'previous_major_studio_passed': '', 'programme_aggregate_percentage': '',
        'semester_9_internship_passed': '',
        # Extra PII columns to prove ETL allow-list drops them (ET-03)
        'student_full_name': 'REDACTED_SYN_ONE', 'personal_email': 'syn1001@example.invalid',
    },
    {
        'student_id': 'SYN-1002', 'semester': '2026-ODD', 'course': 'CS302',
        'course_type': 'theory_and_practical', 'programme_level': 'UG', 'programme_name': 'BTech',
        'batch_year': 2023, 'years_since_enrollment': 3,
        'course_attendance_percentage_last_working_day': 70,
        'overall_attendance_percentage_last_working_day': 80,
        'attendance_fine_paid_before_last_working_day': 'true',
        'medical_claimed': 'false', 'medical_certificate_from_hospital': '', 'medical_days_after_return': '',
        'cia_percentage': 65, 'ese_percentage': 55, 'course_aggregate_percentage': 60,
        'mse_hall_ticket_held': 'true', 'ese_hall_ticket_cleared_by_exam_office': 'true',
        'dress_code_compliance': 'true',
        'application_submitted_before_deadline': 'true', 'courses_in_cia_repeat': 1,
        'failed_ese_courses_count': 0, 'failed_final_semester_courses': 'false',
        'failed_trimester_number': '', 'final_year_odd_semester_backlog': 'false',
        'in_final_semester_with_penultimate_backlog': 'false',
        'previous_major_studio_passed': '', 'programme_aggregate_percentage': '',
        'semester_9_internship_passed': '',
        'student_full_name': 'REDACTED_SYN_TWO', 'personal_email': 'syn1002@example.invalid',
    },
    {
        'student_id': 'SYN-1003', 'semester': '2026-ODD', 'course': 'CS303',
        'course_type': 'theory', 'programme_level': 'UG', 'programme_name': 'BTech',
        'batch_year': 2023, 'years_since_enrollment': 3,
        'course_attendance_percentage_last_working_day': 68,
        'overall_attendance_percentage_last_working_day': 79,
        'attendance_fine_paid_before_last_working_day': 'true',
        'medical_claimed': 'true', 'medical_certificate_from_hospital': 'true', 'medical_days_after_return': 6,
        'cia_percentage': 60, 'ese_percentage': '', 'course_aggregate_percentage': '',
        'mse_hall_ticket_held': 'true', 'ese_hall_ticket_cleared_by_exam_office': 'true',
        'dress_code_compliance': 'true',
        'application_submitted_before_deadline': 'true', 'courses_in_cia_repeat': 0,
        'failed_ese_courses_count': 1, 'failed_final_semester_courses': 'false',
        'failed_trimester_number': '', 'final_year_odd_semester_backlog': 'false',
        'in_final_semester_with_penultimate_backlog': 'false',
        'previous_major_studio_passed': '', 'programme_aggregate_percentage': '',
        'semester_9_internship_passed': '',
        'student_full_name': 'REDACTED_SYN_THREE', 'personal_email': 'syn1003@example.invalid',
    },
    {
        'student_id': 'SYN-1004', 'semester': '2026-ODD', 'course': 'CS304',
        'course_type': 'practical', 'programme_level': 'UG', 'programme_name': 'BTech',
        'batch_year': 2024, 'years_since_enrollment': 2,
        'course_attendance_percentage_last_working_day': 65,
        'overall_attendance_percentage_last_working_day': 70,
        'attendance_fine_paid_before_last_working_day': 'false',
        'medical_claimed': 'false', 'medical_certificate_from_hospital': '', 'medical_days_after_return': '',
        'cia_percentage': 50, 'ese_percentage': 42, 'course_aggregate_percentage': 46,
        'mse_hall_ticket_held': 'true', 'ese_hall_ticket_cleared_by_exam_office': 'false',
        'dress_code_compliance': 'true',
        'application_submitted_before_deadline': 'true', 'courses_in_cia_repeat': 0,
        'failed_ese_courses_count': 1, 'failed_final_semester_courses': 'false',
        'failed_trimester_number': '', 'final_year_odd_semester_backlog': 'false',
        'in_final_semester_with_penultimate_backlog': 'false',
        'previous_major_studio_passed': '', 'programme_aggregate_percentage': '',
        'semester_9_internship_passed': '',
        'student_full_name': 'REDACTED_SYN_FOUR', 'personal_email': 'syn1004@example.invalid',
    },
    {
        'student_id': 'SYN-1005', 'semester': '2026-ODD', 'course': 'PS201',
        'course_type': 'theory', 'programme_level': 'PG', 'programme_name': 'Psychology',
        'batch_year': 2024, 'years_since_enrollment': 2,
        'course_attendance_percentage_last_working_day': 90,
        'overall_attendance_percentage_last_working_day': 92,
        'attendance_fine_paid_before_last_working_day': '',
        'medical_claimed': 'false', 'medical_certificate_from_hospital': '', 'medical_days_after_return': '',
        'cia_percentage': 55, 'ese_percentage': 61, 'course_aggregate_percentage': 58,
        'mse_hall_ticket_held': 'true', 'ese_hall_ticket_cleared_by_exam_office': 'true',
        'dress_code_compliance': 'true',
        'application_submitted_before_deadline': 'true', 'courses_in_cia_repeat': 0,
        'failed_ese_courses_count': 0, 'failed_final_semester_courses': 'false',
        'failed_trimester_number': '', 'final_year_odd_semester_backlog': 'false',
        'in_final_semester_with_penultimate_backlog': 'false',
        'previous_major_studio_passed': '', 'programme_aggregate_percentage': 61,
        'semester_9_internship_passed': '',
        'student_full_name': 'REDACTED_SYN_FIVE', 'personal_email': 'syn1005@example.invalid',
    },
    {
        'student_id': 'SYN-1006', 'semester': '2026-ODD', 'course': 'AR501',
        'course_type': 'theory_and_practical', 'programme_level': 'UG', 'programme_name': 'Architecture',
        'batch_year': 2021, 'years_since_enrollment': 5,
        'course_attendance_percentage_last_working_day': 82,
        'overall_attendance_percentage_last_working_day': 86,
        'attendance_fine_paid_before_last_working_day': '',
        'medical_claimed': 'false', 'medical_certificate_from_hospital': '', 'medical_days_after_return': '',
        'cia_percentage': 62, 'ese_percentage': 58, 'course_aggregate_percentage': 60,
        'mse_hall_ticket_held': 'true', 'ese_hall_ticket_cleared_by_exam_office': 'true',
        'dress_code_compliance': 'true',
        'application_submitted_before_deadline': 'true', 'courses_in_cia_repeat': 0,
        'failed_ese_courses_count': 0, 'failed_final_semester_courses': 'false',
        'failed_trimester_number': '', 'final_year_odd_semester_backlog': 'false',
        'in_final_semester_with_penultimate_backlog': 'false',
        'previous_major_studio_passed': 'true', 'programme_aggregate_percentage': '',
        'semester_9_internship_passed': 'true',
        'student_full_name': 'REDACTED_SYN_SIX', 'personal_email': 'syn1006@example.invalid',
    },
]


def _coerce(v):
    if v == '' or v is None:
        return None
    if v == 'true':
        return True
    if v == 'false':
        return False
    return v


def _row_to_facts(r):
    rec = {
        'student': {
            'student_id': r['student_id'],
            'programme_level': r['programme_level'],
            'programme_name': r['programme_name'],
            'batch_year': _coerce(r['batch_year']),
            'years_since_enrollment': _coerce(r['years_since_enrollment']),
        },
        'semester_record': {
            'overall_attendance_percentage_last_working_day': _coerce(r['overall_attendance_percentage_last_working_day']),
            'attendance_fine_paid_before_last_working_day': _coerce(r['attendance_fine_paid_before_last_working_day']),
            'dress_code_compliance': _coerce(r['dress_code_compliance']),
            'ese_hall_ticket_cleared_by_exam_office': _coerce(r['ese_hall_ticket_cleared_by_exam_office']),
            'dues': {k: True for k in ('fees', 'library', 'hostel', 'fines', 'exam_fees', 'transport', 'lab')},
        },
        'course_record': {
            'course_attendance_percentage_last_working_day': _coerce(r['course_attendance_percentage_last_working_day']),
            'mse_hall_ticket_held': _coerce(r['mse_hall_ticket_held']),
            'cia_percentage': _coerce(r['cia_percentage']),
            'ese_percentage': _coerce(r['ese_percentage']),
            'course_aggregate_percentage': _coerce(r['course_aggregate_percentage']),
            'medical_case': {
                'claimed': _coerce(r['medical_claimed']),
                'certificate_from_hospital': _coerce(r['medical_certificate_from_hospital']),
                'days_after_return_to_college': _coerce(r['medical_days_after_return']),
            },
        },
    }
    return flatten(rec)


def main():
    out_csv = ROOT / 'data' / 'sample_erp_export.csv'
    out_staff = ROOT / 'data' / 'sample_staff_decisions.csv'
    out_bot = ROOT / 'data' / 'sample_bot_outputs.json'
    out_csv.parent.mkdir(parents=True, exist_ok=True)

    with open(out_csv, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(SYN_COHORT[0].keys()))
        w.writeheader()
        w.writerows(SYN_COHORT)

    spec = load_spec(ROOT / 'spec')
    staff_rows, bot_rows = [], []
    for r in SYN_COHORT:
        facts = _row_to_facts(r)
        for topic in ('mse_eligibility', 'ese_eligibility'):
            results = [oracle.decide(spec, cid, facts, True) for cid in spec['topics'][topic]['clauses']]
            agg = oracle.aggregate(spec, topic, results)
            bot_rows.append({
                'student_ref': r['student_id'],
                'topic': topic,
                'course': r['course'],
                'verdict': agg['verdict'],
                'clauses': agg['clauses'],
            })
            staff_verdict = agg['verdict']
            # Seed one deliberate triage disagreement on SYN-1002 ese_eligibility (fine paid clearing)
            if r['student_id'] == 'SYN-1002' and topic == 'ese_eligibility':
                staff_verdict = 'NOT_ELIGIBLE'
            staff_rows.append({
                'student_ref': r['student_id'],
                'exam': topic,
                'course': r['course'],
                'staff_decision': staff_verdict,
            })

    with open(out_staff, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['student_ref', 'exam', 'course', 'staff_decision'])
        w.writeheader()
        w.writerows(staff_rows)

    out_bot.write_text(json.dumps(bot_rows, indent=2) + '\n', encoding='utf-8')
    print(f'Wrote {out_csv}, {out_staff}, {out_bot} ({len(SYN_COHORT)} students, {len(bot_rows)} decisions)')


if __name__ == '__main__':
    main()
