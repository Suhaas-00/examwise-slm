"""CP-01: spec validation passes on the shipped spec and CATCHES corrupted specs."""
import copy
from conftest_paths import SPEC, QUESTIONS, SCHEMA, GOLD, EXTRA, ROOT
from elig.validate import validate_rules, validate_questions, validate_tests, run_all


def codes(errs):
    return {c for c, _ in errs}


def test_shipped_spec_is_valid_and_flags_are_reported():
    errs, flags = run_all(ROOT / 'spec')
    assert errs == [], errs
    assert flags and all(len(f) == 2 and f[0].startswith('F-') for f in flags)


def test_verification_gate_blocks_unverified_compiled_rules():
    s = copy.deepcopy(SPEC); s['meta']['verified'] = False           # independent of whether the user has signed off yet
    assert 'E-GATE-VERIFY' in codes(validate_rules(s, SCHEMA, require_verified=True)[0])
    s['meta'].update({'verified': True, 'verified_by': 'A. Human', 'verified_on': '2026-01-01'})
    assert validate_rules(s, SCHEMA, require_verified=True)[0] == []
    s['meta']['verified_by'] = None
    assert 'E-GATE-VERIFY' in codes(validate_rules(s, SCHEMA, require_verified=True)[0])


def test_threshold_not_in_source_text_is_caught():
    s = copy.deepcopy(SPEC)
    s['clauses_by_id']['R01-MSE-ATT-75']['checks'][0]['v'] = 76
    assert 'E-INCONS-NUMBER' in codes(validate_rules(s, SCHEMA)[0])


def test_uncovered_rules_clause_is_caught():
    s = copy.deepcopy(SPEC)
    del s['not_compiled']['R17-SUPP-ATT']
    assert 'E-INCONS-COVERAGE' in codes(validate_rules(s, SCHEMA)[0])


def test_clause_in_no_topic_and_unknown_field_are_caught():
    s = copy.deepcopy(SPEC)
    s['topics']['promotion']['clauses'].remove('R51-YEAR2-TO-YEAR4')
    assert 'E-INCONS-COVERAGE' in codes(validate_rules(s, SCHEMA)[0])
    s = copy.deepcopy(SPEC)
    s['clauses_by_id']['R06-MSE-HALLTICKET']['checks'][0]['f'] = 'course_record.nope'
    assert 'E-INCONS-FIELD' in codes(validate_rules(s, SCHEMA)[0])


def test_schema_source_mismatch_is_caught():
    s = copy.deepcopy(SPEC)
    sc = copy.deepcopy(SCHEMA)
    del sc['record_schema']['rule_fields']['application_submitted_before_deadline']
    assert 'E-INCONS-SCHEMA' in codes(validate_rules(s, sc)[0])


def test_question_problems_are_caught():
    q = copy.deepcopy(QUESTIONS)
    del q['clause_phrases']['R01-MSE-ATT-75']
    assert 'E-DATA-018' in codes(validate_questions(q, SPEC))
    q = copy.deepcopy(QUESTIONS)
    q['groups'][0]['variants'][0]['text'] += ' {bogus}'
    q['groups'][0]['variants'].append({'text': q['groups'][0]['variants'][1]['text']})
    assert 'E-DATA-017' in codes(validate_questions(q, SPEC))


def test_questions_duplicate_of_test_json_is_rejected():
    import tempfile, shutil
    with tempfile.TemporaryDirectory() as d:
        for n in ('rules.yml', 'rules.compiled.yml', 'record_schema.json', 'test.json', 'test_extra.json'):
            shutil.copy(ROOT / 'spec' / n, d)
        shutil.copy(ROOT / 'spec' / 'test.json', f'{d}/questions.json')
        assert 'E-DATA-DUP' in codes(run_all(d)[0])


def test_golden_with_unknown_field_is_caught():
    g = copy.deepcopy(GOLD)
    g[0]['record']['course_record']['mystery'] = 1
    assert 'E-INCONS-GOLDEN-FIELD' in codes(validate_tests(g, EXTRA, SPEC, SCHEMA)[0])
