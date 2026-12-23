"""E0.3: Stage-attributed evaluation tests (tests first)."""
import json
from conftest_paths import ROOT, SPEC, GOLD, EXTRA
from elig import oracle, prompts as P
from elig.common import flatten, fixture_facts
from elig.evaluate import StubModel, stub_table, run_stage_attribution

HOLD = [json.loads(l) for l in open(ROOT / 'data' / 'holdout_extract.jsonl', encoding='utf-8')]


def test_perfect_stub_scores_100_on_all_stages():
    T = stub_table(SPEC, GOLD, EXTRA, HOLD)
    rep = run_stage_attribution(StubModel(T), SPEC, GOLD, EXTRA)
    assert rep['teacher_forced_decide']['rate'] == 1.0
    assert rep['teacher_forced_aggregate']['rate'] == 1.0
    assert rep['teacher_forced_decide']['failures'] == []
    assert rep['teacher_forced_aggregate']['failures'] == []
    assert 'confusion_matrix' in rep['teacher_forced_decide']


def test_flipped_decide_attributed_to_decide_not_aggregate():
    T = stub_table(SPEC, GOLD, EXTRA, HOLD)
    c = GOLD[0]
    key = (P.SYS_DECIDE, P.decide_prompt(SPEC, c['expected_clause'], flatten(c['record']), True))
    d = json.loads(T[key])
    d['verdict'] = 'ELIGIBLE' if d['verdict'] != 'ELIGIBLE' else 'NOT_ELIGIBLE'
    T[key] = P.json_out(d)

    rep = run_stage_attribution(StubModel(T), SPEC, GOLD, EXTRA)
    assert rep['teacher_forced_decide']['rate'] < 1.0
    assert any(f.startswith('G-001:') for f in rep['teacher_forced_decide']['failures'])
    assert rep['teacher_forced_aggregate']['rate'] == 1.0


def test_corrupted_aggregate_attributed_to_aggregate_not_decide():
    T = stub_table(SPEC, GOLD, EXTRA, HOLD)
    c = next(x for x in EXTRA['e2e_cases'] if x['extract']['intent'] == 'check_eligibility' and x['extract']['reply'] != 'required')
    x = c['extract']
    found, facts = fixture_facts(EXTRA['fixtures'], x['student_id'], x['semester'], x['course'])
    res = [oracle.decide(SPEC, cid, facts, found) for cid in SPEC['topics'][x['topic']]['clauses']]
    key = (P.SYS_AGGREGATE, P.aggregate_prompt(SPEC, x['topic'], res))
    a = json.loads(T[key])
    a['verdict'] = 'ELIGIBLE' if a['verdict'] != 'ELIGIBLE' else 'NOT_ELIGIBLE'
    T[key] = P.json_out(a)

    rep = run_stage_attribution(StubModel(T), SPEC, GOLD, EXTRA)
    assert rep['teacher_forced_aggregate']['rate'] < 1.0
    assert c['id'] in rep['teacher_forced_aggregate']['failures']
    assert rep['teacher_forced_decide']['rate'] == 1.0
