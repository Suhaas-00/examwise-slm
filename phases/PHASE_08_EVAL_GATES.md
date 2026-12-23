# PHASE 08: Evaluation and Release Gates

> Agent-only file. Read `SKILL.md` first. Follow literally. This phase decides whether the SLM is good enough. You report the result; you never tune the gates, the cases or the scorer to pass (NN-10, NN-11).

| | |
|---|---|
| Depends on | Phase 07, Phase 03 |
| Produces | `src/elig/evaluate.py`, `scripts/eval_golden.py`, `tests/test_eval_harness.py`, `reports/eval_golden.json` |
| Needs from user | `GATES CONFIRMED` (D4); decision D6 if Q4 fails and Q8 passes; approval for each retrain loop; D9 if they choose to train unseen clauses |
| Exit gate | the real GGUF passes every gate AND the gates are `CONFIRMED` by the user |

## 1. Entry checks
```bash
python scripts/agent_state.py check 08
python scripts/agent_state.py start 08
```

## 2. What is measured (the shipped GGUF via llama-cpp, temperature 0, schema-constrained)

| Section | Source | Scoring |
|---|---|---|
| `decide_golden` | the user's `test.json`, 183 cases | per case: verdict exact, clause id echoed, no number or clause id in the explanation that is absent from the prompt. Cases in `decisions.yml` accepted/moved are listed and excluded |
| `decide_extra` | `test_extra.json decide_cases_extra` (38) | same |
| `extract` | `test_extra.json extract_cases` (23) | intent, student id, course, semester, topic and clause ids exact; reply present iff expected |
| `holdout_extract` | `data/holdout_extract.jsonl` (244 unseen phrasings) | same |
| `policy` | `test_extra.json policy_cases` (6) | clause set equal; must-contain strings present; no number absent from the prompt |
| `aggregate_e2e` | `test_extra.json e2e_cases` (15) through the real Pipeline and SQLite fixtures | kind and verdict; numbers and clause ids in every DECIDE/AGGREGATE explanation checked against that stage's prompt |

The report also prints `decide_golden_by_clause` so a failure shows which clauses fail. Proposed gates (`test_extra.json meta.gates`, status `PROPOSED_CONFIRM_AT_DECISION_D4`): `decide_golden`, `decide_extra`, `policy`, `aggregate_e2e` = 1.0; `extract`, `holdout_extract` >= 0.95; hallucinated numbers, hallucinated clause ids and invalid JSON = 0. They bind only when the user says `GATES CONFIRMED` (optionally with changed numbers: apply exactly those and set `status` to `CONFIRMED`). Until then a pass is reported as **PASS (gates unconfirmed)**. You do not edit `test_extra.json` yourself unless the user gives the numbers; it is a Phase 03 artifact, so say that phases 03-08 become stale and rerun them.

## 3. Steps

**S1. Create exactly these files.**

**`src/elig/evaluate.py`**

```python
"""Golden evaluation harness (Phase 08). Works with any model exposing generate(system, user, schema)."""
import json
import re
from . import prompts as P
from . import oracle
from .common import flatten, fixture_facts, policy_answer
from .runtime import Pipeline, connect, seed, parse, ModelOutputError

NUM = re.compile(r'-?\d+(?:\.\d+)?')
CID = re.compile(r'R\d{2}-[A-Z0-9-]+')
FIELDS = ('intent', 'student_id', 'course', 'semester', 'topic')


def numbers_ok(text, ctx):
    return set(NUM.findall(text)) <= set(NUM.findall(ctx))


def ids_ok(text, ctx):
    return set(CID.findall(text)) <= set(CID.findall(ctx))


def extract_ok(got, exp, reply_required):
    return (all(got.get(k) == exp[k] for k in FIELDS) and set(got.get('clause_ids') or []) == set(exp['clause_ids'])
            and ((got.get('reply') is not None) == reply_required))


def _try(model, system, user, schema):
    try:
        return parse(model.generate(system, user, schema), schema), False
    except ModelOutputError:
        return None, True


def run_eval(model, spec, gold, extra, holdout_rows):
    rep = {'invalid_json': 0, 'calls': 0, 'halluc_numbers': 0, 'halluc_clauses': 0, 'failures': []}
    sec, accepted = {}, set(spec['meta'].get('accepted_golden_disagreements') or [])
    moved, xmoved = set(spec['meta'].get('golden_moved_to_training') or []), set(spec['meta'].get('extra_moved_to_training') or [])

    def decide_case(cid, facts, found, expected):
        prompt = P.decide_prompt(spec, cid, facts, found)
        g, bad = _try(model, P.SYS_DECIDE, prompt, P.DECIDE_SCHEMA)
        rep['calls'] += 1; rep['invalid_json'] += bad
        if not g:
            return False
        good = g['verdict'] == expected and g['clause'] == cid
        if not numbers_ok(g['explanation'], prompt):
            rep['halluc_numbers'] += 1; good = False
        if not ids_ok(g['explanation'], prompt):
            rep['halluc_clauses'] += 1; good = False
        return good

    ok = n = 0
    by_clause, skipped = {}, []
    for i, c in enumerate(gold, 1):
        if i in moved:
            continue
        good = decide_case(c['expected_clause'], flatten(c['record']), True, c['expected_verdict'])
        if i in accepted:
            skipped.append(i); continue
        n += 1; ok += good
        a, b = by_clause.get(c['expected_clause'], (0, 0)); by_clause[c['expected_clause']] = (a + good, b + 1)
        if not good:
            rep['failures'].append(f'G-{i:03d}:{c["expected_clause"]}')
    sec['decide_golden'] = (ok, n); rep['accepted_golden_disagreements_skipped'] = skipped
    rep['golden_moved_to_training'] = sorted(moved); rep['extra_moved_to_training'] = sorted(xmoved)
    rep['decide_golden_by_clause'] = {k: f'{a}/{b}' for k, (a, b) in sorted(by_clause.items())}

    ok = 0
    for c in [x for x in extra['decide_cases_extra'] if x['id'] not in xmoved]:
        good = decide_case(c['clause'], flatten(c['record']), c['found'], c['expected_verdict'])
        ok += good
        if not good:
            rep['failures'].append(c['id'])
    sec['decide_extra'] = (ok, len(extra['decide_cases_extra']) - len(xmoved))

    ok = 0
    for c in extra['extract_cases']:
        user = P.extract_prompt(spec, c['question'])
        g, bad = _try(model, P.SYS_EXTRACT, user, P.EXTRACT_SCHEMA)
        rep['calls'] += 1; rep['invalid_json'] += bad
        if g and extract_ok(g, c['expect'], c['expect']['reply'] == 'required'):
            ok += 1
        else:
            rep['failures'].append(c['id'])
    sec['extract'] = (ok, len(extra['extract_cases']))

    ok = 0
    for h in holdout_rows:
        g, bad = _try(model, h['system'], h['user'], P.EXTRACT_SCHEMA)
        rep['calls'] += 1; rep['invalid_json'] += bad
        if g and extract_ok(g, h['expected'], h['expected']['reply'] is not None):
            ok += 1
        else:
            rep['failures'].append(h['id'])
    sec['holdout_extract'] = (ok, len(holdout_rows))

    ok = 0
    for c in extra['policy_cases']:
        prompt = P.policy_prompt(spec, c['clause_ids'], c['question'])
        g, bad = _try(model, P.SYS_POLICY, prompt, P.POLICY_SCHEMA)
        rep['calls'] += 1; rep['invalid_json'] += bad
        good = bool(g) and set(g['clauses']) == set(c['clause_ids']) and all(s.lower() in g['answer'].lower() for s in c['must_contain']) and numbers_ok(g['answer'], prompt)
        if g and not numbers_ok(g['answer'], prompt):
            rep['halluc_numbers'] += 1
        ok += good
        if not good:
            rep['failures'].append(c['id'])
    sec['policy'] = (ok, len(extra['policy_cases']))

    con = connect(); seed(con, extra['fixtures'])
    pipe = Pipeline(model, spec, con)
    ok = 0
    for c in extra['e2e_cases']:
        r = pipe.answer(c['question'])
        rep['calls'] += len(pipe.last_trace) or 1
        rep['invalid_json'] += r['kind'] == 'error'
        for t in pipe.last_trace:
            if t['task'] in ('DECIDE', 'AGGREGATE'):
                text = t['output']['explanation']
                if not numbers_ok(text, t['prompt']):
                    rep['halluc_numbers'] += 1
                if not ids_ok(text, t['prompt']):
                    rep['halluc_clauses'] += 1
        e = c['expect']
        good = r['kind'] == e['kind'] and (e['kind'] != 'verdict' or r['verdict'] == e['verdict'])
        ok += good
        if not good:
            rep['failures'].append(c['id'])
    sec['aggregate_e2e'] = (ok, len(extra['e2e_cases']))

    G = extra['meta']['gates']
    rate = lambda k: sec[k][0] / max(1, sec[k][1])
    n = max(1, rep['calls'])
    rep['sections'] = {k: f'{a}/{b}' for k, (a, b) in sec.items()}
    rep['rates'] = {k: round(rate(k), 4) for k in sec}
    rep['halluc_number_rate'], rep['halluc_clause_rate'], rep['invalid_json_rate'] = rep['halluc_numbers'] / n, rep['halluc_clauses'] / n, rep['invalid_json'] / n
    checks = {'decide_golden': rate('decide_golden') >= G['decide_golden_exact_min'], 'decide_extra': rate('decide_extra') >= G['decide_extra_exact_min'],
              'aggregate_e2e': rate('aggregate_e2e') >= G['aggregate_e2e_exact_min'], 'policy': rate('policy') >= G['policy_exact_min'],
              'extract': rate('extract') >= G['extract_exact_min'], 'holdout_extract': rate('holdout_extract') >= G['holdout_extract_exact_min'],
              'halluc_numbers': rep['halluc_number_rate'] <= G['hallucinated_number_rate_max'],
              'halluc_clauses': rep['halluc_clause_rate'] <= G['hallucinated_clause_rate_max'], 'invalid_json': rep['invalid_json_rate'] <= G['invalid_json_rate_max']}
    rep['gate_checks'] = checks
    rep['gates_confirmed_by_human'] = G['status'] == 'CONFIRMED'
    rep['passed'] = all(checks.values())
    return rep


class StubModel:
    """TEST DOUBLE ONLY: replays canned outputs so the harness itself can be tested. Never ships."""
    def __init__(self, table):
        self.table = table

    def generate(self, system, user, schema):
        return self.table.get((system, user), 'NOT JSON')


def stub_table(spec, gold, extra, holdout_rows):
    """A 'perfect' model w.r.t. the user's golden expectations (including any case where the oracle disagrees with the golden)."""
    T = {}
    reply = lambda e: 'x' if e == 'required' else None
    for i, c in enumerate(gold, 1):
        facts = flatten(c['record'])
        out = oracle.decide(spec, c['expected_clause'], facts)
        out['verdict'] = c['expected_verdict']
        T[(P.SYS_DECIDE, P.decide_prompt(spec, c['expected_clause'], facts, True))] = P.json_out(out)
    for c in extra['decide_cases_extra']:
        facts = flatten(c['record'])
        T[(P.SYS_DECIDE, P.decide_prompt(spec, c['clause'], facts, c['found']))] = P.json_out(oracle.decide(spec, c['clause'], facts, c['found']))
    for c in extra['extract_cases']:
        e = dict(c['expect']); e['reply'] = reply(e['reply'])
        T[(P.SYS_EXTRACT, P.extract_prompt(spec, c['question']))] = P.json_out(e)
    for h in holdout_rows:
        e = dict(h['expected'])
        T[(h['system'], h['user'])] = P.json_out(e)
    for c in extra['policy_cases']:
        T[(P.SYS_POLICY, P.policy_prompt(spec, c['clause_ids'], c['question']))] = P.json_out(policy_answer(spec, c['clause_ids']))
    for c in extra['e2e_cases']:
        x = dict(c['extract']); x['reply'] = reply(x['reply'])
        T[(P.SYS_EXTRACT, P.extract_prompt(spec, c['question']))] = P.json_out(x)
        if x['intent'] == 'policy_question':
            T[(P.SYS_POLICY, P.policy_prompt(spec, x['clause_ids'], c['question']))] = P.json_out(policy_answer(spec, x['clause_ids']))
        if x['intent'] == 'check_eligibility' and x['topic'] and x['reply'] is None:
            found, facts = fixture_facts(extra['fixtures'], x['student_id'], x['semester'], x['course'])
            res = []
            for cid in spec['topics'][x['topic']]['clauses']:
                d = oracle.decide(spec, cid, facts, found); res.append(d)
                T[(P.SYS_DECIDE, P.decide_prompt(spec, cid, facts, found))] = P.json_out(d)
            T[(P.SYS_AGGREGATE, P.aggregate_prompt(spec, x['topic'], res))] = P.json_out(oracle.aggregate(spec, x['topic'], res))
    return T
```

**`scripts/eval_golden.py`**

```python
#!/usr/bin/env python3
"""Phase 08: python scripts/eval_golden.py --backend gguf --gguf models/gguf/eligibility-slm.Q4_K_M.gguf --out reports/eval_golden.json
Exit code 1 if any gate fails. --backend stub is a harness self-test ONLY (never counts as a release evaluation)."""
import argparse, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig.common import load_spec, load_json
from elig.evaluate import run_eval, StubModel, stub_table

ap = argparse.ArgumentParser()
ap.add_argument('--backend', choices=['gguf', 'stub'], required=True)
ap.add_argument('--gguf'); ap.add_argument('--spec-dir', default='spec'); ap.add_argument('--data-dir', default='data')
ap.add_argument('--out', default='reports/eval_golden.json'); ap.add_argument('--n-ctx', type=int, default=4096)
a = ap.parse_args()
spec = load_spec(a.spec_dir); gold = load_json(Path(a.spec_dir) / 'test.json'); extra = load_json(Path(a.spec_dir) / 'test_extra.json')
hold = [json.loads(l) for l in open(Path(a.data_dir) / 'holdout_extract.jsonl', encoding='utf-8')]
if a.backend == 'stub':
    model = StubModel(stub_table(spec, gold, extra, hold))
else:
    from elig.runtime import LlamaCppModel
    model = LlamaCppModel(a.gguf, n_ctx=a.n_ctx)
rep = run_eval(model, spec, gold, extra, hold)
rep['backend'] = a.backend; rep['model_file'] = a.gguf
Path(a.out).parent.mkdir(parents=True, exist_ok=True)
json.dump(rep, open(a.out, 'w'), indent=2)
print(json.dumps({k: rep[k] for k in ('backend', 'sections', 'gate_checks', 'passed', 'gates_confirmed_by_human', 'failures')}, indent=2))
sys.exit(0 if rep['passed'] else 1)
```

**`tests/test_eval_harness.py`**

```python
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
```

**S2. Prove the harness before trusting it.**
```bash
pytest -q tests/test_eval_harness.py
python scripts/eval_golden.py --backend stub --out reports/eval_stub.json
```
The tests show that a golden-faithful replay passes all gates, and that a flipped verdict, an invented number or clause id, an invalid-JSON output, an unaccepted disagreement and unconfirmed gates are each caught, and that accepted and moved cases leave the gate. A stub run is a harness self-test and is never reported as a model result.

**S3. Real evaluation.**
```bash
python scripts/eval_golden.py --backend gguf --gguf models/gguf/eligibility-slm.Q4_K_M.gguf --out reports/eval_golden.json
```
Paste `sections`, `decide_golden_by_clause`, `gate_checks`, `passed` and `failures` verbatim.

**S4. If it passes:** ask for `GATES CONFIRMED` if not yet given, re-run S3 once the status is `CONFIRMED`, then `python scripts/agent_state.py complete 08`.

**S5. If it fails: triage, never patch.** Group `failures` by section and by clause, show three failing cases (prompt, expected, actual), then follow this ladder. Each rung is proposed and run only after approval. One loop is: change -> Phase 04 -> Colab (05) -> 06 -> 07 smoke -> 08. Each loop makes later phases stale.

| Symptom | Rung 1 | Rung 2 | Rung 3 |
|---|---|---|---|
| `decide_golden`/`decide_extra` fail on boundary values | more rows near thresholds: raise `--per-clause` by 50% and the `snap` probability in `sampling.py` | `EPOCHS` +1 | Q8_0 file (D6) |
| failures concentrate on a clause listed in `clauses_with_at_most_one_training_row` (R05-MSE-DEPUTATION, R06-MSE-HALLTICKET, R07-EXAM-DRESS, R12-ESE-HALLTICKET, R39-SUPP-APPLICATION, R40-SUPP-FINAL-PENULTIMATE, R41-SUPP-FINAL-ODD, R42-SUPP-FINAL-FAIL) | offer **D9**: the user moves named golden cases into training | `EPOCHS` +1 | larger base model (D2 again) |
| failures on `NOT_APPLICABLE` | raise the scope-mismatch share in `fit_scope` | `EPOCHS` +1 | Q8_0 |
| `aggregate_e2e` fails but every `decide_*` passes | raise `--per-topic` by 50% | `EPOCHS` +1 | Q8_0 |
| `extract`/`holdout_extract` fail | ask for more real phrasings (R7), add variants | `EPOCHS` +1 | larger base model |
| hallucinated numbers or clause ids | more epochs; verify explanation templates use only prompt numbers (a test exists) | Q8_0 | larger base model |
| invalid JSON | check `chat_format='chatml'`, `max_tokens`, `n_ctx` | Q8_0 | larger base model |
| Q4 fails but Q8 passes | ask **D6** | | |

After **two** failed loops stop and raise `E-SUIT-001`: summarise the failing sections with numbers, what each rung changed and its effect, and offer: (a) a larger base model such as Qwen2.5-3B (decision D2 for its license, longer Colab run), (b) the user relaxes a named gate in writing (recorded as an override and printed in the final report), (c) narrow the scope (for example drop policy answers or some topics), (d) abort. Do not choose for the user.

## 4. Checkpoints

| ID | Command | PASS when |
|---|---|---|
| CP-08-1 | `pytest -q tests/test_eval_harness.py` | 7 passed |
| CP-08-2 | `python scripts/eval_golden.py --backend stub ...` | exit 0 (self-test only) |
| CP-08-3 | `python scripts/eval_golden.py --backend gguf ...` | exit 0, every `gate_checks` value true |
| CP-08-4 | `reports/eval_golden.json` | `model_file` is the shipped GGUF and `gates_confirmed_by_human` is true |
| CP-08-5 | same | `invalid_json_rate` = 0, `halluc_number_rate` = 0, `halluc_clause_rate` = 0 |

## 5. Errors

| Code | Condition | Action |
|---|---|---|
| `E-GATE-EVAL` | any gate false | S5 ladder; report exact numbers |
| `E-GATE-HUMAN` | gates not confirmed | ask for `GATES CONFIRMED` |
| `E-SUIT-001` | two loops failed | see S5 |
| `E-POLICY-003` | you were about to edit a golden file, a gate or the scorer to pass | stop; NN-10 |

## 6. Exit
Phase report with the full eval output pasted and, for any failure, the case ids.
