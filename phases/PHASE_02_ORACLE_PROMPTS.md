# PHASE 02: Oracle, Shared Prompts and Sampling

> Agent-only file. Read `SKILL.md` first. Follow literally.

| | |
|---|---|
| Depends on | Phase 01 |
| Produces | `src/elig/oracle.py`, `src/elig/prompts.py`, `src/elig/sampling.py`, `tests/test_core_unit.py` |
| Needs from user | nothing (unless Phase 01 changed the compiled DSL: then extend the files consistently and tell the user) |
| Exit gate | CP-02-1 to CP-02-4 PASS |

## 1. Entry checks
```bash
python scripts/agent_state.py check 02
python scripts/agent_state.py start 02
```

## 2. Why this phase exists
- `oracle.py` is the deterministic labeler: it produces the correct answer for every training row and is the independent cross-check of the golden set. **It never runs at runtime (NN-4).**
- `prompts.py` is the single source of the exact text the model sees (the clause card, the record block, the aggregate block, the policy block, the extract block). The dataset builder and the runtime both use it, which removes train/serve skew.
- `sampling.py` generates synthetic records near thresholds, with scope matches and mismatches, with NULLs. It is build-time only.

## 3. Steps

**S1. Create exactly these files.**

**`src/elig/oracle.py`**

```python
"""Deterministic oracle.

USED ONLY to (1) label training data and (2) cross-check the golden set. NEVER imported at runtime.
"""
import operator
from .common import fmt, short, cond_fields

OPS = {'>=': operator.ge, '<=': operator.le, '<': operator.lt, '>': operator.gt, '==': operator.eq}
OPW_OK = {'>=': 'is at least', '<=': 'is at most', '<': 'is below', '>': 'is above'}
OPW_FAIL = {'>=': 'is below the required', '<=': 'is above the allowed', '<': 'is not below', '>': 'is not above'}
VERDICT_ORDER = ('ELIGIBLE', 'NOT_ELIGIBLE', 'INSUFFICIENT_RECORD', 'REFER_TO_AUTHORITY', 'NOT_APPLICABLE')


def _uniq(items):
    out = []
    for i in items:
        if i not in out:
            out.append(i)
    return out


def resolve_v(v, facts):
    """-> (known, value). Dynamic values need their source field."""
    if isinstance(v, dict) and 'map_from' in v:
        x = facts.get(v['map_from'])
        return (x in v['cases']), v['cases'].get(x)
    if isinstance(v, dict) and 'cmp_from' in v:
        x = facts.get(v['cmp_from'])
        if x is None:
            return False, None
        return True, (v['then'] if OPS[v['op']](x, v['pivot']) else v['else'])
    return True, v


def eval_cond(c, facts):
    """-> (known, result, missing_paths)."""
    missing = [p for p in cond_fields(c) if facts.get(p) is None]
    known_v, thr = resolve_v(c['v'], facts)
    if not known_v and not missing:
        missing = [cond_fields(c)[1]]  # value could not be resolved from its source field
    if missing:
        return False, None, missing
    val = facts[c['f']]
    if c['op'] == 'in':
        return True, val in c['v'], []
    if c['op'] == 'not_in':
        return True, val not in c['v'], []
    if c['op'] == 'all>=':
        return True, all(x >= thr for x in val), []
    return True, OPS[c['op']](val, thr), []


def _ok_part(c, facts):
    s, val = short(c['f']), facts[c['f']]
    _, thr = resolve_v(c['v'], facts)
    if c['op'] in OPW_OK:
        return f"{s} {fmt(val)} {OPW_OK[c['op']]} {fmt(thr)}"
    if c['op'] == 'all>=':
        return f"every value of {s} is at least {fmt(thr)}"
    return f"{s} is {fmt(val)}"


def _fail_part(c, facts):
    s, val = short(c['f']), facts[c['f']]
    _, thr = resolve_v(c['v'], facts)
    if c['op'] in OPW_FAIL:
        return f"{s} {fmt(val)} {OPW_FAIL[c['op']]} {fmt(thr)}"
    if c['op'] == 'all>=':
        return f"a value of {s} is below the required {fmt(thr)}"
    if c['op'] == 'in':
        return f"{s} is {fmt(val)}, not in {fmt(c['v'])}"
    return f"{s} is {fmt(val)}, required {fmt(c['v'])}"


def _res(cid, verdict, text, missing=None):
    return {'clause': cid, 'verdict': verdict, 'missing': missing or [], 'explanation': text}


def decide(spec, clause_id, facts, found=True):
    """facts: {dotted path: value or None}. Returns {clause, verdict, missing, explanation}."""
    cl = spec['clauses_by_id'][clause_id]
    cid = cl['id']
    if not found:
        return _res(cid, 'INSUFFICIENT_RECORD', f'{cid}: cannot decide, no record found.', ['record'])
    mism, smiss = None, []
    for c in cl.get('scope', []):
        known, ok, m = eval_cond(c, facts)
        if known and not ok and mism is None:
            mism = c
        if not known:
            smiss = _uniq(smiss + m)
    if mism is not None:
        return _res(cid, 'NOT_APPLICABLE', f"{cid}: does not apply to this student, {short(mism['f'])} is {fmt(facts[mism['f']])}.")
    if smiss:
        return _res(cid, 'INSUFFICIENT_RECORD', f"{cid}: cannot decide, missing {', '.join(short(p) for p in smiss)}.", smiss)
    if cl.get('blocked'):
        k = cl['blocked']['key']
        return _res(cid, 'INSUFFICIENT_RECORD', f'{cid}: cannot decide, it needs {k}.', [k])
    trig = cl.get('trigger', [])
    tres = [(c,) + eval_cond(c, facts) for c in trig]
    tfail = [c for c, known, ok, m in tres if known and not ok]
    tmiss = _uniq([p for c, known, ok, m in tres if not known for p in m])
    if tfail:
        return _res(cid, 'NOT_ELIGIBLE', f"{cid}: route not available. " + '; '.join(_fail_part(c, facts) for c in tfail) + '.')
    if tmiss:
        return _res(cid, 'INSUFFICIENT_RECORD', f"{cid}: cannot decide, missing {', '.join(short(p) for p in tmiss)}.", tmiss)
    cres = [(c,) + eval_cond(c, facts) for c in cl['checks']]
    fails = [c for c, known, ok, m in cres if known and not ok]
    miss = _uniq([p for c, known, ok, m in cres if not known for p in m])
    failure_first = spec['meta']['precedence_failure_vs_missing'] == 'failure_first'
    if fails and (failure_first or not miss):
        word = 'route not available' if cl['kind'] == 'route' else 'requirement not met'
        text = f"{cid}: {word}. " + '; '.join(_fail_part(c, facts) for c in fails) + '.'
        if cl.get('see_also'):
            text += f" See {cl['see_also']}."
        return _res(cid, 'NOT_ELIGIBLE', text)
    if miss:
        return _res(cid, 'INSUFFICIENT_RECORD', f"{cid}: cannot decide, missing {', '.join(short(p) for p in miss)}.", miss)
    parts = '; '.join(_ok_part(c, facts) for c in trig + cl['checks'])
    if cl.get('pass_verdict') == 'REFER_TO_AUTHORITY':
        return _res(cid, 'REFER_TO_AUTHORITY', f"{cid}: decision rests with the {cl['authority']}. {parts}.")
    return _res(cid, 'ELIGIBLE', f'{cid}: requirement met. {parts}.')


def _join(items):
    items = list(items)
    return ''.join(items) if len(items) <= 1 else ', '.join(items[:-1]) + ' and ' + items[-1]


def aggregate(spec, topic_id, results):
    """results: ordered per-clause decide() dicts. Returns {verdict, clauses, missing, referral, explanation}."""
    t = spec['topics'][topic_id]
    app = [r for r in results if r['verdict'] != 'NOT_APPLICABLE']
    if not app:
        return {'verdict': 'NOT_APPLICABLE', 'clauses': [], 'missing': [], 'referral': [],
                'explanation': 'No rule in this topic applies to this student.'}
    order = spec['meta']['aggregate_precedence_all' if t['combine'] == 'all' else 'aggregate_precedence_any']
    verdict = next(v for v in order if any(r['verdict'] == v for r in app))
    by = lambda v: [r for r in app if r['verdict'] == v]
    ids = [r['clause'] for r in by(verdict)]
    missing = _uniq([m for r in by('INSUFFICIENT_RECORD') for m in r['missing']])
    referral = [r['clause'] for r in by('REFER_TO_AUTHORITY')]
    if verdict == 'ELIGIBLE':
        text = f"{t['phrases']['ELIGIBLE']} Checked: {', '.join(ids)}."
    elif verdict == 'NOT_ELIGIBLE':
        text = t['phrases']['NOT_ELIGIBLE'] + ' ' + ' '.join(r['explanation'] for r in by('NOT_ELIGIBLE'))
        if by('INSUFFICIENT_RECORD'):
            text += ' Could not check: ' + ', '.join(r['clause'] for r in by('INSUFFICIENT_RECORD')) + '.'
    elif verdict == 'INSUFFICIENT_RECORD':
        text = 'Cannot decide. ' + ' '.join(r['explanation'] for r in by('INSUFFICIENT_RECORD'))
    else:
        text = 'Refer to authority. ' + ' '.join(r['explanation'] for r in by('REFER_TO_AUTHORITY'))
    return {'verdict': verdict, 'clauses': ids, 'missing': missing, 'referral': referral, 'explanation': text}
```

**`src/elig/prompts.py`**

```python
"""Prompt + schema builders. SHARED by the dataset builder and the runtime (train/serve parity).
Any change here changes the training data: re-run Phase 04 onward. This module never imports the oracle."""
import json
from .common import cond_text, clause_text, clause_title, cond_fields, fmt

SYS_EXTRACT = 'TASK=EXTRACT. Read the student message and reply with JSON only.'
SYS_DECIDE = 'TASK=DECIDE. Apply the clause to the record and reply with JSON only.'
SYS_AGGREGATE = 'TASK=AGGREGATE. Combine the clause results for the topic and reply with JSON only.'
SYS_POLICY = 'TASK=POLICY. Answer only from the clauses given and reply with JSON only.'
VERDICTS = ['ELIGIBLE', 'NOT_ELIGIBLE', 'INSUFFICIENT_RECORD', 'REFER_TO_AUTHORITY', 'NOT_APPLICABLE']
_S = {'type': ['string', 'null']}
_A = {'type': 'array', 'items': {'type': 'string'}}

EXTRACT_SCHEMA = {'type': 'object', 'required': ['intent', 'student_id', 'course', 'semester', 'topic', 'clause_ids', 'reply'],
    'properties': {'intent': {'enum': ['check_eligibility', 'policy_question', 'out_of_scope']}, 'student_id': _S, 'course': _S,
                   'semester': _S, 'topic': _S, 'clause_ids': _A, 'reply': _S}}
DECIDE_SCHEMA = {'type': 'object', 'required': ['clause', 'verdict', 'missing', 'explanation'],
    'properties': {'clause': {'type': 'string'}, 'verdict': {'enum': VERDICTS}, 'missing': _A, 'explanation': {'type': 'string'}}}
AGGREGATE_SCHEMA = {'type': 'object', 'required': ['verdict', 'clauses', 'missing', 'referral', 'explanation'],
    'properties': {'verdict': {'enum': VERDICTS}, 'clauses': _A, 'missing': _A, 'referral': _A, 'explanation': {'type': 'string'}}}
POLICY_SCHEMA = {'type': 'object', 'required': ['answer', 'clauses'],
    'properties': {'answer': {'type': 'string'}, 'clauses': _A}}


def json_out(d):
    return json.dumps(d, ensure_ascii=False, separators=(',', ':'))


def all_clause_ids(spec):
    return [r['clause_id'] for r in spec['rules_raw']]


def extract_prompt(spec, question):
    topics = '\n'.join(f"{k} | {t['title']} | needs_course={fmt(t['needs_course'])}" for k, t in spec['topics'].items())
    index = '\n'.join(f'{cid} | {clause_title(spec, cid)}' for cid in all_clause_ids(spec))
    return f'<TOPICS>\n{topics}\n</TOPICS>\n<CLAUSES>\n{index}\n</CLAUSES>\n<MESSAGE>\n{question}\n</MESSAGE>'


def clause_card(cl):
    lines = [f"<CLAUSE id={cl['id']} kind={cl['kind']}>"]
    if cl.get('blocked'):
        lines.append(f"blocked: needs {cl['blocked']['key']}")
    lines += [f'scope: {cond_text(c)}' for c in cl.get('scope', [])]
    lines += [f'trigger: {cond_text(c)}' for c in cl.get('trigger', [])]
    lines += [f'check: {cond_text(c)}' for c in cl['checks']]
    if cl.get('pass_verdict'):
        lines.append(f"if met: {cl['pass_verdict']} authority={cl['authority']}")
    if cl.get('see_also'):
        lines.append(f"see_also: {cl['see_also']}")
    lines.append('</CLAUSE>')
    return '\n'.join(lines)


def needed_fields(cl):
    out = []
    for c in cl.get('scope', []) + cl.get('trigger', []) + cl['checks']:
        for p in cond_fields(c):
            if p not in out:
                out.append(p)
    return out


def decide_prompt(spec, clause_id, facts, found=True):
    """NOTE: the student's free text is deliberately NOT part of this prompt (injection hardening)."""
    cl = spec['clauses_by_id'][clause_id]
    body = '' if not found else '\n'.join(f'{p}={fmt(facts.get(p))}' for p in needed_fields(cl)) + '\n'
    return clause_card(cl) + f'\n<RECORD found={"true" if found else "false"}>\n' + body + '</RECORD>'


def aggregate_prompt(spec, topic_id, results):
    t = spec['topics'][topic_id]
    rows = '\n'.join(f"{r['clause']} | {r['verdict']} | missing={','.join(r['missing']) or '-'} | {r['explanation']}" for r in results)
    return (f"<TOPIC id={topic_id} combine={t['combine']}>{t['title']}</TOPIC>\n<PHRASES>\n"
            f"ELIGIBLE: {t['phrases']['ELIGIBLE']}\nNOT_ELIGIBLE: {t['phrases']['NOT_ELIGIBLE']}\n</PHRASES>\n<RESULTS>\n{rows}\n</RESULTS>")


def policy_prompt(spec, clause_ids, question):
    body = '\n'.join(f"{cid}: {clause_text(spec['rules_by_id'][cid])}" for cid in clause_ids)
    return f'<CLAUSES>\n{body}\n</CLAUSES>\n<QUESTION>\n{question}\n</QUESTION>'
```

**`src/elig/sampling.py`**

```python
"""Synthetic record sampling for training data (build time only; never imported at runtime)."""
from .oracle import resolve_v

NAMED = None
OTHER_UG = ['BA', 'BSc', 'BCom', 'BBA']
OTHER_PG = ['MSc Chemistry', 'MCom']
DELTAS = [0, 0, 0, 1, -1, 1, -1, 2, -2, 5, -5, 10, -10, 0.5, -0.5, 0.1, -0.1]


def programmes(spec):
    g = spec['programme_groups']
    return ([('UG', 'BTech'), ('UG', 'Architecture')] + [('UG', n) for n in OTHER_UG] + [('PG', 'MBA'), ('PG', 'Psychology')]
            + [('PG', n) for n in g['TRIMESTER_PG'] + g['INTERDISC'] + OTHER_PG])


def pct(rng):
    v = rng.randint(0, 100)
    return v if rng.random() < 0.75 else min(100, v + 0.5)


def gen_field(rng, path, meta):
    leaf = path.split('.')[-1]
    if meta['type'] == 'boolean':
        return rng.random() < 0.75
    if meta['type'] == 'list':
        return [pct(rng) for _ in range(rng.choice([2, 3, 4]))]
    if 'batch_year' in leaf:
        return rng.randint(2019, 2025)
    if 'years_since' in leaf:
        return rng.choice([0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 7, 7.5, 8, 9])
    if 'percentage' in leaf:
        return pct(rng)
    if 'failed_trimester_number' in leaf:
        return rng.randint(1, 6)
    if 'backlog_count' in leaf:
        return rng.choice([0, 0, 0, 1, 2, 3])
    return rng.randint(0, 5)


def sample_facts(rng, spec, null_p=0.08):
    progs = programmes(spec)
    lvl, name = rng.choice(progs)
    facts = {p: gen_field(rng, p, m) for p, m in spec['fields'].items()}
    facts['student.programme_level'], facts['student.programme_name'] = lvl, name
    for p in facts:
        if rng.random() < null_p:
            facts[p] = None
    return facts


def _num(rng, path, thr):
    v = thr + rng.choice(DELTAS)
    if 'percentage' in path:
        v = min(100, max(0, v))
    elif 'years_since' not in path:
        v = max(0, round(v))
    return int(v) if float(v).is_integer() else round(v, 1)


def snap(rng, spec, cl, facts, p=0.7):
    for c in cl.get('trigger', []) + cl['checks']:
        f, op = c['f'], c['op']
        if op in ('>=', '<=', '<', '>'):
            known, thr = resolve_v(c['v'], facts)
            if known and thr is not None and rng.random() < p:
                facts[f] = _num(rng, f, thr)
        elif op == 'all>=':
            thr = c['v']
            if rng.random() < p:
                facts[f] = [_num(rng, f, thr) if rng.random() < 0.34 else min(100, thr + rng.choice([0, 1, 5, 10])) for _ in range(3)]
        elif op == '==' and rng.random() < p:
            facts[f] = (rng.choice([0, 0, 1, 2]) if isinstance(c['v'], int) and not isinstance(c['v'], bool) else rng.random() < 0.5)


def fit_scope(rng, spec, cl, facts, p_match=0.7):
    named = {n for g in spec['programme_groups'].values() for n in g}
    lv = {n: l for l, n in programmes(spec)}
    if rng.random() < p_match:
        for c in cl.get('scope', []):
            f, op, v = c['f'], c['op'], c['v']
            if op == '==':
                facts[f] = v
            elif op == 'in':
                facts[f] = rng.choice(v)
            elif op == 'not_in':
                facts[f] = rng.choice(sorted(named)) if rng.random() < 0.5 else rng.choice(['BA', 'BSc', 'BCom', 'BBA', 'MSc Chemistry', 'MCom'])
            elif op == '<=':
                facts[f] = rng.randint(v - 5, v)
            elif op == '>=':
                facts[f] = rng.randint(v, v + 3)
        n = facts.get('student.programme_name')
        if n in lv and not any(c['f'] == 'student.programme_level' for c in cl.get('scope', [])) and rng.random() < 0.9:
            facts['student.programme_level'] = lv[n]


def inject_nulls(rng, cl, facts, needed):
    r = rng.random()
    if r < 0.30:
        facts[rng.choice(needed)] = None
    elif r < 0.36 and len(needed) > 1:
        for p in rng.sample(needed, 2):
            facts[p] = None


def sample_for_clause(rng, spec, cl, needed):
    facts = sample_facts(rng, spec)
    fit_scope(rng, spec, cl, facts)
    snap(rng, spec, cl, facts)
    inject_nulls(rng, cl, facts, needed)
    return facts
```

**`tests/test_core_unit.py`**

```python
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
```

**S2. Semantics you must preserve (the oracle's contract).**
1. Order inside one clause: record not found, then scope mismatch (`NOT_APPLICABLE`), then missing scope fields, then `blocked`, then trigger, then checks.
2. A *known* scope mismatch beats a missing scope field. A missing scope field of a matching scope gives `INSUFFICIENT_RECORD` (the user's golden cases 42-43).
3. NULL and absent are the same: missing. `0` is a real value. An empty list counts as NULL.
4. `failure_first` (default D3): a known failing check beats missing fields; `missing_first` reverses it.
5. Route clauses whose trigger is known false return `NOT_ELIGIBLE` even if the check fields are missing.
6. `REFER_TO_AUTHORITY` only for a clause with `pass_verdict`.
7. Aggregation per topic: `combine: all` precedence `aggregate_precedence_all`, `combine: any` precedence `aggregate_precedence_any`; `NOT_APPLICABLE` clauses are ignored; all-`NOT_APPLICABLE` gives `NOT_APPLICABLE`.
8. Explanations use only numbers and clause ids that appear in the prompt (a test enforces it over thousands of random inputs).

**S3. Print one clause card and one aggregate prompt (CP-02-2).**
```bash
python - <<'PY'
import sys; sys.path.insert(0, 'src')
from elig import prompts as P
from elig.common import load_spec
s = load_spec('spec')
print(P.decide_prompt(s, 'R21-PSY-PASS-BATCH', {'student.programme_level': 'PG', 'student.programme_name': 'Psychology',
      'student.batch_year': 2022, 'course_record.course_aggregate_percentage': 49}, True))
PY
```

**S4. Run tests and complete.**
```bash
pytest -q tests/test_spec.py tests/test_core_unit.py
python scripts/agent_state.py complete 02
```

## 4. Tests (`tests/test_core_unit.py`)
Null is never zero or a failure; a known scope mismatch beats missing fields; `failure_first` and `missing_first` are a real switch; the blocked R19 behaves as specified; dynamic values (programme level, batch) and empty lists; record not found; deputation refers to the authority; explanations contain no number or clause id absent from the prompt (random samples for every clause); aggregation semantics for `all`, `any` and all-`NOT_APPLICABLE`; prompts are deterministic and exclude free text; every clause card and policy text renders.

## 5. Checkpoints

| ID | Command | PASS when |
|---|---|---|
| CP-02-1 | `pytest -q tests/test_core_unit.py` | 11 passed |
| CP-02-2 | the command in S3 | output shows `<CLAUSE id=R21-PSY-PASS-BATCH kind=pass>`, `scope:` and `check:` lines, `student.batch_year=2022` and a `<RECORD found=true>` block |
| CP-02-3 | `grep -n "oracle\|sampling" src/elig/prompts.py src/elig/common.py` | no import lines |
| CP-02-4 | `pytest -q tests/test_spec.py tests/test_core_unit.py` | all pass |

## 6. Errors

| Code | Condition | Action |
|---|---|---|
| `E-INCONS-*` | a test shows the oracle disagreeing with a clause you can read in `rules.yml` | stop, show the clause and the assertion |
| `E-STATE-STALE` | a Phase 01 artifact changed | redo Phase 01 first |

## 7. Exit
Phase report.
