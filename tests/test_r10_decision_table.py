"""Unit tests for executable R10-ESE-ATT-SHORTAGE-FINE decision table and ESE shortage clearing."""
import pytest
from conftest_paths import SPEC
from elig import oracle, prompts as P
from elig.evaluate import numbers_ok, ids_ok

O = 'semester_record.overall_attendance_percentage_last_working_day'
C = 'course_record.course_attendance_percentage_last_working_day'
F = 'semester_record.attendance_fine_paid_before_last_working_day'
MC = 'course_record.medical_case.claimed'
MH = 'course_record.medical_case.certificate_from_hospital'
MD = 'course_record.medical_case.days_after_return_to_college'


@pytest.mark.parametrize('o,c,mc,mh,md,f,expected', [
    # Worked examples from proposals/R10_decision_table_DRAFT.md
    (90, 80, False, None, None, None, 'NOT_APPLICABLE'),
    (80, 80, False, None, None, True, 'ELIGIBLE'),
    (80, 80, False, None, None, False, 'NOT_ELIGIBLE'),
    (90, 70, False, None, None, True, 'ELIGIBLE'),
    (74, 80, False, None, None, True, 'NOT_ELIGIBLE'),
    (80, 70, True, True, 5, True, 'NOT_ELIGIBLE'),    # valid medical -> supplementary even if fine paid
    (80, 70, True, True, 10, False, 'NOT_ELIGIBLE'),  # boundary: day 10 is valid medical
    (80, 70, True, True, 12, True, 'ELIGIBLE'),       # late certificate -> fine allowed
    (80, 70, True, False, 3, False, 'NOT_ELIGIBLE'),  # non-hospital cert, unpaid fine
    (80, 70, True, False, 3, True, 'ELIGIBLE'),       # non-hospital cert, fine paid
    (70, 70, True, True, 4, False, 'NOT_ELIGIBLE'),   # valid medical also applies when O < 75
    (None, 80, False, None, None, True, 'INSUFFICIENT_RECORD'),
    (80, 70, None, None, None, True, 'INSUFFICIENT_RECORD'),
    (80, 70, True, None, 5, True, 'INSUFFICIENT_RECORD'),
    (80, 70, False, None, None, None, 'INSUFFICIENT_RECORD'),
])
def test_r10_worked_examples(o, c, mc, mh, md, f, expected):
    facts = {O: o, C: c, MC: mc, MH: mh, MD: md, F: f}
    res = oracle.decide(SPEC, 'R10-ESE-ATT-SHORTAGE-FINE', facts, True)
    assert res['verdict'] == expected, res
    prompt = P.decide_prompt(SPEC, 'R10-ESE-ATT-SHORTAGE-FINE', facts, True)
    assert numbers_ok(res['explanation'], prompt), (res['explanation'], prompt)
    assert ids_ok(res['explanation'], prompt)


def test_r10_clears_r08_and_r09_shortage_in_ese_topic():
    facts = {
        'student.programme_level': 'UG',
        'student.programme_name': 'BTech',
        'semester_record.dress_code_compliance': True,
        O: 80,
        C: 70,
        MC: False,
        F: True,
        'semester_record.dues.fees': True,
        'semester_record.dues.library': True,
        'semester_record.dues.hostel': True,
        'semester_record.dues.fines': True,
        'semester_record.dues.exam_fees': True,
        'semester_record.dues.transport': True,
        'semester_record.dues.lab': True,
        'semester_record.ese_hall_ticket_cleared_by_exam_office': True,
    }
    results = [oracle.decide(SPEC, cid, facts, True) for cid in SPEC['topics']['ese_eligibility']['clauses']]
    by_id = {r['clause']: r['verdict'] for r in results}
    assert by_id['R08-ESE-ATT-OVERALL-85'] == 'NOT_ELIGIBLE'
    assert by_id['R09-ESE-ATT-PER-COURSE-75'] == 'NOT_ELIGIBLE'
    assert by_id['R10-ESE-ATT-SHORTAGE-FINE'] == 'ELIGIBLE'
    agg = oracle.aggregate(SPEC, 'ese_eligibility', results)
    assert agg['verdict'] == 'ELIGIBLE', agg
    assert 'Cleared by R10-ESE-ATT-SHORTAGE-FINE' in agg['explanation']


def test_r10_does_not_clear_other_failures():
    facts = {
        'student.programme_level': 'UG',
        'student.programme_name': 'BTech',
        'semester_record.dress_code_compliance': False,
        O: 80,
        C: 70,
        MC: False,
        F: True,
        'semester_record.dues.fees': True,
        'semester_record.dues.library': True,
        'semester_record.dues.hostel': True,
        'semester_record.dues.fines': True,
        'semester_record.dues.exam_fees': True,
        'semester_record.dues.transport': True,
        'semester_record.dues.lab': True,
        'semester_record.ese_hall_ticket_cleared_by_exam_office': True,
    }
    results = [oracle.decide(SPEC, cid, facts, True) for cid in SPEC['topics']['ese_eligibility']['clauses']]
    agg = oracle.aggregate(SPEC, 'ese_eligibility', results)
    assert agg['verdict'] == 'NOT_ELIGIBLE'
    assert 'R07-EXAM-DRESS' in agg['clauses']
