"""CP-02: oracle semantics, prompt builders and sampling (no golden file needed)."""
import copy, random
from conftest_paths import SPEC
from elig import oracle, prompts as P, sampling as S
from elig.evaluate import numbers_ok, ids_ok

A = 'course_record.course_attendance_percentage_last_working_day'


def v(clause, facts, spec=SPEC, found=True):
    return oracle.decide(spec, clause, facts, found)


def test_null_is_never_zero_or_failure():
    assert v('R01-MSE-ATT-75', {A: None})['verdict'] == 'INSUFFICIENT_RECORD'
    assert v('R01-MSE-ATT-75', {A: 0})['verdict'] == 'NOT_ELIGIBLE'
    assert v('R01-MSE-ATT-75', {A: 75})['verdict'] == 'ELIGIBLE' and v('R01-MSE-ATT-75', {A: 74.9})['verdict'] == 'NOT_ELIGIBLE'


def test_known_scope_mismatch_beats_missing_fields():
    r = v('R22-MBA-PASS', {'student.programme_level': None, 'student.programme_name': 'Psychology', 'course_record.cia_percentage': 50})
    assert r['verdict'] == 'NOT_APPLICABLE'
    r = v('R22-MBA-PASS', {'student.programme_level': None, 'student.programme_name': 'MBA', 'course_record.cia_percentage': 50})
    assert r['verdict'] == 'INSUFFICIENT_RECORD' and r['missing'] == ['student.programme_level']


def test_failure_first_vs_missing_first_is_a_switch():
    facts = {'student.programme_level': 'PG', 'student.programme_name': 'MA Economics', 'course_record.cia_percentage': 39, 'course_record.ese_percentage': None}
    assert v('R24-INTERDISC-MASTERS', facts)['verdict'] == 'NOT_ELIGIBLE'
    s = copy.deepcopy(SPEC); s['meta']['precedence_failure_vs_missing'] = 'missing_first'
    assert v('R24-INTERDISC-MASTERS', facts, s)['verdict'] == 'INSUFFICIENT_RECORD'


def test_blocked_clause_and_unknown_programme_list():
    assert v('R19-70-30-CIA-40', {'student.programme_name': 'BA', 'course_record.cia_percentage': 50})['missing'] == ['programme_list_70_30']
    assert v('R19-70-30-CIA-40', {'student.programme_name': 'MBA', 'course_record.cia_percentage': 50})['verdict'] == 'NOT_APPLICABLE'
    assert v('R19-70-30-CIA-40', {'course_record.cia_percentage': 39})['verdict'] == 'INSUFFICIENT_RECORD'


def test_dynamic_values_and_lists():
    f = {'student.programme_level': 'PG', 'course_record.repeat_mse_attempts_used': 2}
    assert v('R04-MSE-REPEAT-LIMIT', f)['verdict'] == 'NOT_ELIGIBLE'
    assert v('R04-MSE-REPEAT-LIMIT', dict(f, **{'student.programme_level': 'UG'}))['verdict'] == 'ELIGIBLE'
    p = {'student.programme_level': 'PG', 'student.programme_name': 'Psychology', 'course_record.course_aggregate_percentage': 45}
    assert v('R21-PSY-PASS-BATCH', dict(p, **{'student.batch_year': 2023}))['verdict'] == 'ELIGIBLE'
    assert v('R21-PSY-PASS-BATCH', dict(p, **{'student.batch_year': 2022}))['verdict'] == 'NOT_ELIGIBLE'
    e = {'student.programme_level': 'PG', 'student.programme_name': 'Psychology', 'course_record.cia_percentage_each_component': None}
    assert v('R20-PSY-CIA-50', e)['verdict'] == 'INSUFFICIENT_RECORD'


def test_record_not_found():
    r = v('R01-MSE-ATT-75', {}, found=False)
    assert r['verdict'] == 'INSUFFICIENT_RECORD' and r['missing'] == ['record']


def test_deputation_refers_to_authority():
    assert v('R05-MSE-DEPUTATION', {'course_record.deputation_with_prior_information': True})['verdict'] == 'REFER_TO_AUTHORITY'
    assert v('R05-MSE-DEPUTATION', {'course_record.deputation_with_prior_information': False})['verdict'] == 'NOT_ELIGIBLE'


def test_explanations_use_only_numbers_and_clause_ids_from_the_prompt():
    rng = random.Random(5)
    for cl in SPEC['clauses']:
        need = P.needed_fields(cl)
        for _ in range(120):
            facts = S.sample_for_clause(rng, SPEC, cl, need)
            prompt, out = P.decide_prompt(SPEC, cl['id'], facts, True), v(cl['id'], facts)
            assert numbers_ok(out['explanation'], prompt) and ids_ok(out['explanation'], prompt), (cl['id'], out['explanation'])


def test_aggregate_semantics_all_any_and_not_applicable():
    mk = lambda c, vd, m=(): {'clause': c, 'verdict': vd, 'missing': list(m), 'explanation': f'{c}: x.'}
    a = oracle.aggregate(SPEC, 'mse_eligibility', [mk('R01-MSE-ATT-75', 'ELIGIBLE'), mk('R06-MSE-HALLTICKET', 'INSUFFICIENT_RECORD', ['p']), mk('R07-EXAM-DRESS', 'NOT_ELIGIBLE')])
    assert a['verdict'] == 'NOT_ELIGIBLE' and a['missing'] == ['p']
    b = oracle.aggregate(SPEC, 'special_supplementary', [mk('R40-SUPP-FINAL-PENULTIMATE', 'NOT_ELIGIBLE'), mk('R41-SUPP-FINAL-ODD', 'ELIGIBLE'), mk('R42-SUPP-FINAL-FAIL', 'INSUFFICIENT_RECORD', ['q'])])
    assert b['verdict'] == 'ELIGIBLE'
    c = oracle.aggregate(SPEC, 'ese_eligibility', [mk(x, 'NOT_APPLICABLE') for x in SPEC['topics']['ese_eligibility']['clauses']])
    assert c['verdict'] == 'NOT_APPLICABLE'


def test_prompts_are_deterministic_and_exclude_free_text():
    f = {A: 74}
    p = P.decide_prompt(SPEC, 'R01-MSE-ATT-75', f, True)
    assert p == P.decide_prompt(SPEC, 'R01-MSE-ATT-75', f, True) and '<MESSAGE>' not in p and '<QUESTION>' not in p
    assert 'NULL' in P.decide_prompt(SPEC, 'R01-MSE-ATT-75', {}, True)


def test_every_clause_card_and_policy_text_renders():
    for cl in SPEC['clauses']:
        assert cl['id'] in P.clause_card(cl)
    assert 'Threshold: 75' in P.policy_prompt(SPEC, ['R01-MSE-ATT-75'], 'q')
    assert '[HUMAN' not in P.policy_prompt(SPEC, list(SPEC['rules_by_id']), 'q')
