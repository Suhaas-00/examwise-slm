"""CP-08 prerequisites: the harness must score a perfect model 100% AND fail bad models, and honour accepted disagreements."""
import copy, json
from conftest_paths import ROOT, SPEC, GOLD, EXTRA
from elig import oracle, prompts as P
from elig.common import flatten
from elig.evaluate import run_eval, StubModel, stub_table

HOLD = [json.loads(l) for l in open(ROOT / 'data' / 'holdout_extract.jsonl', encoding='utf-8')]


def table():
    return stub_table(SPEC, GOLD, EXTRA, HOLD)


def run(T, spec=SPEC, extra=EXTRA):
    return run_eval(StubModel(T), spec, GOLD, extra, HOLD)


def test_golden_faithful_stub_passes_all_gates():
    rep = run(table())
    assert rep['passed'] and rep['failures'] == []


def test_flipped_boundary_verdict_is_caught():
    T = table()
    c = GOLD[0]
    key = (P.SYS_DECIDE, P.decide_prompt(SPEC, c['expected_clause'], flatten(c['record']), True))
    d = json.loads(T[key]); d['verdict'] = 'ELIGIBLE' if d['verdict'] != 'ELIGIBLE' else 'NOT_ELIGIBLE'; T[key] = P.json_out(d)
    rep = run(T)
    assert not rep['passed'] and any(f.startswith('G-001') for f in rep['failures'])


def test_hallucinated_number_and_clause_are_detected():
    T = table()
    c = GOLD[0]
    key = (P.SYS_DECIDE, P.decide_prompt(SPEC, c['expected_clause'], flatten(c['record']), True))
    d = json.loads(T[key]); d['explanation'] += ' Minimum is 99 per R99-FAKE-CLAUSE.'; T[key] = P.json_out(d)
    rep = run(T)
    assert rep['halluc_numbers'] >= 1 and rep['halluc_clauses'] >= 1 and not rep['passed']


def test_invalid_json_is_counted_in_stages_and_pipeline():
    T = table()
    key = next(k for k in T if k[0] == P.SYS_AGGREGATE)
    T[key] = 'not json at all'
    rep = run(T)
    assert rep['invalid_json'] >= 1 and not rep['passed']


def test_oracle_faithful_model_fails_only_case_9_until_accepted():
    T = table()
    for c in GOLD:
        f = flatten(c['record']); T[(P.SYS_DECIDE, P.decide_prompt(SPEC, c['expected_clause'], f, True))] = P.json_out(oracle.decide(SPEC, c['expected_clause'], f))
    s0 = copy.deepcopy(SPEC); s0['meta']['accepted_golden_disagreements'] = []; s0['meta']['golden_moved_to_training'] = []
    rep = run(T, s0)
    assert rep['failures'] == ['G-009:R04-MSE-REPEAT-LIMIT'] and not rep['passed']
    s = copy.deepcopy(s0); s['meta']['accepted_golden_disagreements'] = [9]
    rep = run(T, s)
    assert rep['passed'] and rep['accepted_golden_disagreements_skipped'] == [9]


def test_gates_are_proposed_until_human_confirms():
    x = copy.deepcopy(EXTRA); x['meta']['gates']['status'] = 'PROPOSED_CONFIRM_AT_DECISION_D4'
    assert run(table(), SPEC, x)['gates_confirmed_by_human'] is False
    x['meta']['gates']['status'] = 'CONFIRMED'
    assert run(table(), SPEC, x)['gates_confirmed_by_human'] is True


def test_cases_moved_to_training_leave_the_gate_and_the_training_exclusion():
    import sys
    s = copy.deepcopy(SPEC); s['meta']['accepted_golden_disagreements'] = []
    idx = next(i for i, c in enumerate(GOLD, 1) if c['expected_clause'] == 'R35-SUPP-MAX-3')   # only golden produces this prompt
    s['meta']['golden_moved_to_training'] = [idx]
    rep = run(table(), s)
    assert rep['golden_moved_to_training'] == [idx] and rep['sections']['decide_golden'].endswith(str(len(GOLD) - 1))
    sys.path.insert(0, str(ROOT / 'scripts'))
    import importlib
    bd = importlib.import_module('build_dataset')
    s_none = copy.deepcopy(s); s_none['meta']['golden_moved_to_training'] = []
    assert len(bd.golden_prompts(s, GOLD, EXTRA)[1]) == len(bd.golden_prompts(s_none, GOLD, EXTRA)[1]) - 1
