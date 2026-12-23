"""CP-03: the user's golden test.json and the extra cases must agree with the compiled rules (independent cross-check)."""
from conftest_paths import SPEC, GOLD, EXTRA
from elig import oracle
from elig.common import flatten, fixture_facts
from elig.runtime import connect, seed, lookup


def disagreements():
    return {i for i, c in enumerate(GOLD, 1) if oracle.decide(SPEC, c['expected_clause'], flatten(c['record']))['verdict'] != c['expected_verdict']}


def test_no_new_disagreements_beyond_the_documented_case_9():
    assert disagreements() <= {9}, disagreements()


def test_no_unresolved_golden_disagreements():
    """RED until the user arbitrates (FLAGS.md F-01): fix test.json case 9, or add 9 to spec/decisions.yml accepted_golden_disagreements."""
    accepted = set(SPEC['meta'].get('accepted_golden_disagreements') or [])
    assert disagreements() - accepted == set(), f'unresolved golden disagreements: {sorted(disagreements() - accepted)}'


def test_extra_decide_cases_agree():
    bad = [c['id'] for c in EXTRA['decide_cases_extra'] if oracle.decide(SPEC, c['clause'], flatten(c['record']), c['found'])['verdict'] != c['expected_verdict']]
    assert not bad, bad


def test_e2e_expectations_match_oracle_aggregation():
    for c in EXTRA['e2e_cases']:
        x, e = c['extract'], c['expect']
        if e['kind'] != 'verdict':
            continue
        found, facts = fixture_facts(EXTRA['fixtures'], x['student_id'], x['semester'], x['course'])
        res = [oracle.decide(SPEC, cid, facts, found) for cid in SPEC['topics'][x['topic']]['clauses']]
        assert oracle.aggregate(SPEC, x['topic'], res)['verdict'] == e['verdict'], c['id']


def test_sqlite_lookup_matches_fixture_facts():
    con = connect(); seed(con, EXTRA['fixtures'])
    for c in EXTRA['e2e_cases']:
        x = c['extract']
        if x['intent'] != 'check_eligibility' or not x['student_id']:
            continue
        f1, a = fixture_facts(EXTRA['fixtures'], x['student_id'], x['semester'], x['course'])
        f2, b = lookup(con, x['student_id'], x['semester'], x['course'])
        assert f1 == f2 and {k: v for k, v in a.items() if v is not None} == {k: v for k, v in b.items() if v is not None}, c['id']
