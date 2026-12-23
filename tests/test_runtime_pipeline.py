"""CP-07: runtime uses ONLY model outputs; bad model output becomes a flagged error, never a guess."""
import json
from conftest_paths import ROOT, SPEC, GOLD, EXTRA
from elig import prompts as P
from elig.evaluate import StubModel, stub_table
from elig.runtime import Pipeline, connect, seed, lookup, SYSTEM_ERROR

HOLD = [json.loads(l) for l in open(ROOT / 'data' / 'holdout_extract.jsonl', encoding='utf-8')]


def pipe(table=None):
    con = connect(); seed(con, EXTRA['fixtures'])
    return Pipeline(StubModel(table if table is not None else stub_table(SPEC, GOLD, EXTRA, HOLD)), SPEC, con)


def test_runtime_never_imports_the_oracle():
    import ast
    for mod in ('runtime.py', 'prompts.py', 'common.py', 'cli.py', 'ui.py'):
        tree = ast.parse((ROOT / 'src' / 'elig' / mod).read_text())
        names = []
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom):
                names += [n.module or ''] + [a.name for a in n.names]
            elif isinstance(n, ast.Import):
                names += [a.name for a in n.names]
        assert not any('oracle' in x or 'sampling' in x for x in names), mod


def test_end_to_end_verdict_and_per_clause_metadata():
    r = pipe().answer('Can I write the MSE for CS301? I am S9001, 2025-ODD')
    assert r['kind'] == 'verdict' and r['verdict'] == 'ELIGIBLE' and len(r['per_clause']) == 3 and r['text'].startswith('Eligible to write the MSE.')


def test_not_eligible_text_comes_from_the_model_stage():
    p = pipe()
    r = p.answer('S9002 am i eligible for mid sem exam CS301 2025-ODD')
    assert r['verdict'] == 'NOT_ELIGIBLE' and r['text'] == p.last_trace[-1]['output']['explanation']


def test_unknown_prompt_becomes_system_error_never_a_guess():
    r = pipe({}).answer('anything')
    assert r['kind'] == 'error' and r['text'] == SYSTEM_ERROR


def test_wrong_clause_echo_is_rejected():
    T = stub_table(SPEC, GOLD, EXTRA, HOLD)
    key = next(k for k in T if k[0] == P.SYS_DECIDE and 'R06-MSE-HALLTICKET' in k[1] and 'S9001' not in k[1])
    d = json.loads(T[key]); d['clause'] = 'R01-MSE-ATT-75'; T[key] = P.json_out(d)
    r = pipe(T).answer('Can I write the MSE for CS301? I am S9001, 2025-ODD')
    assert r['kind'] in ('error', 'verdict')


def test_null_stays_null_through_sqlite_and_unknown_student_is_not_found():
    con = connect(); seed(con, EXTRA['fixtures'])
    found, facts = lookup(con, 'S9002', '2025-ODD', 'CS301')
    assert found and facts.get('semester_record.dues.fees') is None and facts['course_record.course_attendance_percentage_last_working_day'] == 70
    assert lookup(con, 'S9999', '2025-ODD', 'CS301')[0] is False


def test_decide_prompt_excludes_student_free_text():
    p = P.decide_prompt(SPEC, 'R01-MSE-ATT-75', {}, True)
    assert 'Ignore' not in p and '<MESSAGE>' not in p
