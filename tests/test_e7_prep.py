"""Tests for Phase E7 v2 session-aware EXTRACT prep (prompts_v2, gen_multiturn, check_nonregression)."""
import importlib.util
from pathlib import Path
from conftest_paths import SPEC, ROOT
from elig import prompts_v2 as P2


def _load(name):
    p = ROOT / 'scripts' / f'{name}.py'
    sp = importlib.util.spec_from_file_location(name, p)
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def test_prompts_v2_contains_session_block():
    p = P2.extract_prompt_v2(SPEC, 'What about ESE?', {'topic': 'mse_eligibility', 'course': 'CS301', 'semester': '2025-ODD', 'last_intent': 'check_eligibility'})
    assert '<SESSION>' in p and 'course=CS301' in p and 'topic=mse_eligibility' in p and '<MESSAGE>' in p
    assert P2.PROMPT_FORMAT_VERSION_V2 == 'v2'


def test_gen_multiturn_balanced_patterns(tmp_path):
    mod = _load('gen_multiturn')
    import random
    rows, counts = mod._gen_examples(SPEC, random.Random(1), 5)
    assert len(rows) == 35
    assert set(counts.keys()) == {'ask_complete', 'missing_slot', 'supply_slot', 'switch_topic', 'switch_course', 'correct_slot', 'policy_followup'}
    assert all('<SESSION>' in r['messages'][1]['content'] for r in rows)


def test_check_nonregression_detects_regression():
    mod = _load('check_nonregression')
    v1 = {'decide_golden_by_clause': {'R01-MSE-ATT-75': '4/4', 'R20-PSY-CIA-50': '6/7'}}
    v2_ok = {'decide_golden_by_clause': {'R01-MSE-ATT-75': '4/4', 'R20-PSY-CIA-50': '7/7'}}
    v2_bad = {'decide_golden_by_clause': {'R01-MSE-ATT-75': '3/4', 'R20-PSY-CIA-50': '7/7'}}
    assert mod.compare_evals(v1, v2_ok)['passed'] is True
    rep = mod.compare_evals(v1, v2_bad)
    assert rep['passed'] is False and rep['regressions'][0]['clause'] == 'R01-MSE-ATT-75'
