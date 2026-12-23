# PHASE 03: Golden Benchmark Lock and Arbitration

> Agent-only file. Read `SKILL.md` first. Follow literally.

| | |
|---|---|
| Depends on | Phase 02 |
| Produces | `scripts/crosscheck_golden.py`, `tests/test_oracle_golden.py`, `spec/decisions.yml` (decisions), `reports/golden_crosscheck.json`; locks `spec/test.json` and `spec/test_extra.json` |
| Needs from user | arbitration of any disagreement (**F-01: case 9**); `GOLDEN VERIFIED by <name> on <date>` for `test_extra.json`; optionally `MOVE GOLDEN TO TRAINING` (D9); decision D3 re-confirmation |
| Exit gate | cross-check `AGREE` (every disagreement accepted or fixed by the user) and sign-off recorded |

## 1. Entry checks
```bash
python scripts/agent_state.py check 03
python scripts/agent_state.py start 03
```

## 2. The rule that makes this benchmark worth anything
The user's `test.json` is the primary golden set and is **read-only for you** (NN-10). Its expected values came from the user, not from the oracle. The oracle is only an independent cross-check: where the two disagree, a human decides which one is right. You never pick a side, and you never edit the golden to match the oracle.

## 3. Steps

**S1. Create the cross-check and its test.**

**`scripts/crosscheck_golden.py`**

```python
#!/usr/bin/env python3
"""Phase 03: cross-check the user's golden test.json (and the extra cases) against the oracle. Writes reports/golden_crosscheck.json.
Exit 1 if any disagreement is not listed in rules.compiled.yml meta.accepted_golden_disagreements (user-signed)."""
import hashlib, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig import oracle
from elig.common import load_spec, load_json, flatten

spec = load_spec(ROOT / 'spec'); gold = load_json(ROOT / 'spec' / 'test.json'); extra = load_json(ROOT / 'spec' / 'test_extra.json')
accepted = set(spec['meta'].get('accepted_golden_disagreements') or [])
sha = lambda p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
dis = []
for i, c in enumerate(gold, 1):
    got = oracle.decide(spec, c['expected_clause'], flatten(c['record']))
    if got['verdict'] != c['expected_verdict']:
        dis.append({'case': i, 'clause': c['expected_clause'], 'golden': c['expected_verdict'], 'compiled_rules_say': got['verdict'],
                    'golden_reason': c['reason'], 'oracle_explanation': got['explanation'], 'accepted': i in accepted})
xdis = [c['id'] for c in extra['decide_cases_extra'] if oracle.decide(spec, c['clause'], flatten(c['record']), c['found'])['verdict'] != c['expected_verdict']]
unresolved = [d for d in dis if not d['accepted']]
rep = {'golden_cases': len(gold), 'golden_disagreements': dis, 'extra_cases': len(extra['decide_cases_extra']), 'extra_disagreements': xdis,
       'sha256': {n: sha(f'spec/{n}') for n in ('rules.yml', 'rules.compiled.yml', 'test.json', 'test_extra.json', 'decisions.yml')},
       'result': 'AGREE' if not unresolved and not xdis else 'DISAGREE'}
Path(ROOT / 'reports').mkdir(exist_ok=True); json.dump(rep, open(ROOT / 'reports' / 'golden_crosscheck.json', 'w'), indent=2)
print(f"golden {len(gold) - len(dis)}/{len(gold)} agree; unresolved disagreements: {[d['case'] for d in unresolved]}; extra disagreements: {xdis}; result {rep['result']}")
for d in unresolved:
    print(f"  case {d['case']} {d['clause']}: golden={d['golden']} compiled={d['compiled_rules_say']}\n    golden says: {d['golden_reason']}\n    compiled says: {d['oracle_explanation']}")
sys.exit(0 if rep['result'] == 'AGREE' else 1)
```

**`tests/test_oracle_golden.py`**

```python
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
```

**S2. Run the cross-check.**
```bash
python scripts/crosscheck_golden.py
pytest -q tests/test_oracle_golden.py
```
**Expected in the shipped state:** golden 182 of 183 agree; one unresolved disagreement, case 9 (`R04-MSE-REPEAT-LIMIT`): the golden says `INSUFFICIENT_RECORD` because "programme_duration is not in the record schema", while `rules.yml` R04 carries a human override (UG limit 3, PG limit 1, decided by `programme_level` alone). `test_no_unresolved_golden_disagreements` is therefore RED, and that is correct. Any *other* disagreement, or any extra-case disagreement, is new: raise `E-INCONS-GOLDEN` with both texts.

**S3. Arbitrate (F-01).** Raise `E-INCONS-GOLDEN` (not a silent fix), print the evidence from the cross-check report, and offer:
- **(A)** the user edits case 9 in their own `test.json` to `ELIGIBLE`; you then re-run S2 (the hash of `test.json` changes; that is expected and signed by them).
- **(B)** the user replies `ACCEPT GOLDEN DISAGREEMENT 9: <reason>`: add `9` to `accepted_golden_disagreements` in `spec/decisions.yml` and append `{sentence: "<their exact words>", date: ...}` to `evidence`. The case stays visible in reports but leaves the gate.
- **(C)** the user says the rule is different: ask for the intended R04 logic and go back to Phase 01 S5.

**S4. Extra cases and fixtures.** `spec/test_extra.json` is the kit's own benchmark (38 clause cases, 23 extraction, 6 policy, 15 end-to-end, 9 fixture students) written for what the user's golden does not cover: R09, R11, R12, R32; scope mismatch (`NOT_APPLICABLE`); R21 batch 2023 and later; R02 trigger false; a failing check next to a missing field; blocked R19. Print the coverage table (clause, your cases, extra cases) from `spec/COMPILATION_REPORT.md`. Ask for `GOLDEN VERIFIED by <name> on <date>`; then write `golden_verified_by` and `golden_verified_on` in `spec/decisions.yml` with the sentence under `evidence`. In draft mode any name is accepted, but write it down.

**S5. Decision D9 (optional).** If the user wants clauses with almost no training rows trained (FLAGS.md F-13), they reply `MOVE GOLDEN TO TRAINING <n,m>: <reason>`: add the numbers to `golden_moved_to_training` (or ids to `extra_moved_to_training`) in `decisions.yml`. Explain the cost: those cases no longer test the model. A prompt that an end-to-end fixture also produces stays excluded.

**S6. Confirm D3.** Remind the user that `failure_first` is a kit decision and what it changes; if they now choose `missing_first`, go back to Phase 01.

**S7. Complete.**
```bash
python scripts/crosscheck_golden.py     # must exit 0 now
pytest -q tests/test_oracle_golden.py   # 5 passed
python scripts/agent_state.py complete 03
```

## 4. Tests (`tests/test_oracle_golden.py`)
No new disagreement beyond case 9 can exist; **no unresolved disagreement** (red until arbitrated); the extra decide cases all agree; every end-to-end verdict equals the oracle's topic aggregation over the fixtures; the SQLite lookup returns exactly the facts the fixture merge returns.

## 5. Checkpoints

| ID | Command | PASS when |
|---|---|---|
| CP-03-1 | `pytest -q tests/test_oracle_golden.py` | 5 passed (after arbitration) |
| CP-03-2 | `python scripts/crosscheck_golden.py` | `result AGREE`, exit 0 |
| CP-03-3 | `cat spec/decisions.yml` | arbitration recorded with the user's exact sentence, or case 9 fixed in `test.json` by the user |
| CP-03-4 | `grep golden_verified_by spec/decisions.yml` | a name and date |
| CP-03-5 | `python scripts/validate_spec.py ...` | `SPEC OK` |

## 6. Errors

| Code | Condition | Action |
|---|---|---|
| `E-INCONS-GOLDEN` | the oracle and a golden case disagree | S3: show both, ask |
| `E-GATE-HUMAN` | no `GOLDEN VERIFIED` sentence | ask; never self-sign |
| `E-POLICY-003` | you were about to edit `test.json`, a gate or the oracle to make a case pass | stop; NN-10 |

## 7. Exit
Phase report with the cross-check output pasted.
