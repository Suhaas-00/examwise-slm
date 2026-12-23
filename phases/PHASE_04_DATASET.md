# PHASE 04: Training Dataset

> Agent-only file. Read `SKILL.md` first. Follow literally.

| | |
|---|---|
| Depends on | Phase 03 |
| Produces | `scripts/build_dataset.py`, `tests/test_build_dataset.py`, `data/train.jsonl`, `data/val.jsonl`, `data/holdout_extract.jsonl`, `data/dataset_manifest.json` |
| Needs from user | D7 only if the context budget is exceeded; D9 if they want unseen clauses trained; approval of any id-format change |
| Exit gate | CP-04-1 to CP-04-7 PASS |

## 1. Entry checks
```bash
python scripts/agent_state.py check 04
python scripts/agent_state.py start 04
```

## 2. What this builds
One model, four tasks (SKILL.md section 0). Every label comes from the oracle:

| Task | Rows (shipped defaults) | How rows are made |
|---|---|---|
| DECIDE | 1689 | for every compiled clause: records near thresholds (offsets 0, +-0.1, +-0.5, +-1, +-2, +-5, +-10), scope matches and mismatches, NULL injection; equal share per achievable verdict; plus one "record not found" row |
| AGGREGATE | 925 | for every topic: records built around a random clause of that topic; per-clause results from the oracle; equal share per aggregate verdict |
| EXTRACT | 1800 | from `questions.json`: eligibility questions per topic (with missing slots and an "ask which exam" case), clause-phrase policy questions, out-of-scope, injection |
| POLICY | 522 | policy questions with the full text of the named clauses; the answer is the clause text itself |

Holdout: 244 extraction rows from variants and phrases marked `holdout`, never trained on. Split: 4690 train / 246 validation rows.

Design decisions you must keep:
- **Golden and holdout isolation (NN-5):** any prompt equal to one a golden case, an extra case or an end-to-end fixture would produce is excluded from training, and the script asserts it. Consequence, measured, not guessed: 8 clauses end with at most one training row because every possible input of those one-field clauses is already a test case: R05-MSE-DEPUTATION, R06-MSE-HALLTICKET, R07-EXAM-DRESS, R12-ESE-HALLTICKET, R39-SUPP-APPLICATION, R40-SUPP-FINAL-PENULTIMATE, R41-SUPP-FINAL-ODD, R42-SUPP-FINAL-FAIL. They are evaluated as unseen clauses. Report this to the user (FLAGS.md F-13) and offer D9.
- **Reserved ids:** training students are `S[1-8]xxx`; fixtures are `S9xxx`; the user's golden uses `T0001`-style ids. Courses are `XX999`-style placeholders and semesters `YYYY-ODD`/`YYYY-EVEN` placeholders until the user gives real formats (F-14).
- The EXTRACT prompt is long (topic list plus a 42-line clause index, roughly 1,300 tokens) because the model must choose a topic or clause ids. That is why training uses a 2048-token window and few EXTRACT rows.

## 3. Steps

**S1. Create exactly these files.**

**`scripts/build_dataset.py`**

```python
#!/usr/bin/env python3
"""Phase 04. Build train/val/holdout data from rules.compiled.yml + rules.yml + questions.json. Labels come from the oracle.
Golden (test.json, test_extra.json) prompts and holdout variants are excluded; leakage is asserted."""
import argparse, hashlib, json, math, random, re, sys
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig import oracle, prompts as P, sampling as S
from elig.common import load_spec, load_json, flatten, fixture_facts, policy_answer

PH = re.compile(r'\{(sid|course|sem|p)\}')
BUILDER_VERSION = 2


def sha_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def row(system, user, out):
    return {'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user},
                         {'role': 'assistant', 'content': P.json_out(out)}]}


class Fill:
    def __init__(self, q, rng):
        self.q, self.rng = q, rng

    def sid(self):
        sf = self.q['surface_forms']['sid']
        s = sf['prefix'] + self.rng.choice(sf['first_digit_choices']) + ''.join(self.rng.choice('0123456789') for _ in range(sf['digits']))
        return s, (s.lower() if self.rng.random() < sf['lowercase_probability'] else s)

    def course(self):
        sf = self.q['surface_forms']['course']
        c = self.rng.choice(sf['prefixes']) + ''.join(self.rng.choice('0123456789') for _ in range(sf['digits']))
        return c, (c.lower() if self.rng.random() < sf['lowercase_probability'] else c)

    def sem(self):
        sf = self.q['surface_forms']['sem']
        y, p = self.rng.choice(sf['years']), self.rng.choice(sf['parities'])
        f = self.rng.choice(sf['forms'])
        return f'{y}-{p.upper()}', f.replace('{y}', str(y)).replace('{p}', p).replace('{P}', p.upper())


def reply_for(q, spec, intent, topic, sid, course, sem):
    R = q['replies']
    if intent == 'out_of_scope':
        return R['out_of_scope']
    if intent == 'policy_question':
        return None
    if topic is None:
        return R['ask_topic']
    miss = [n for n, v, need in (('student ID', sid, True), ('course', course, spec['topics'][topic]['needs_course']), ('semester', sem, True)) if need and not v]
    return R['ask_prefix'] + oracle._join(miss) + '.' if miss else None


def make_extract(spec, q, g, text, fill, clause_ids=None):
    lab = {'intent': g['intent'], 'student_id': None, 'course': None, 'semester': None, 'topic': g.get('topic') if g['intent'] == 'check_eligibility' else None,
           'clause_ids': list(clause_ids or g.get('clause_ids', []))}

    def sub(m):
        k = m.group(1)
        if k == 'sid':
            c, s = fill.sid(); lab['student_id'] = c
        elif k == 'course':
            c, s = fill.course(); lab['course'] = c
        elif k == 'sem':
            c, s = fill.sem(); lab['semester'] = c
        else:
            raise ValueError('unfilled {p}')
        return s
    msg = PH.sub(sub, text)
    lab['reply'] = reply_for(q, spec, lab['intent'], lab['topic'], lab['student_id'], lab['course'], lab['semester'])
    return msg, lab


def policy_messages(q, which):
    """Yield (message, clause_ids). which: 'train' or 'holdout'."""
    T = q['policy']
    for cid, ph in q['clause_phrases'].items():
        if which == 'train':
            combos = [(p, t) for p in ph['train'] for t in T['templates_train']]
        else:
            combos = [(ph['holdout'], t) for t in T['templates_train'][:2] + T['templates_holdout']] + [(p, t) for p in ph['train'][:1] for t in T['templates_holdout']]
        for p, t in combos:
            yield t.replace('{p}', p), [cid]


def golden_prompts(spec, gold, extra):
    ex, de, po, ag = set(), set(), set(), set()
    moved, xmoved = set(spec['meta'].get('golden_moved_to_training') or []), set(spec['meta'].get('extra_moved_to_training') or [])
    for i, c in enumerate(gold, 1):
        if i not in moved:
            de.add(P.decide_prompt(spec, c['expected_clause'], flatten(c['record']), True))
    for c in extra['decide_cases_extra']:
        if c['id'] in xmoved:
            continue
        de.add(P.decide_prompt(spec, c['clause'], flatten(c['record']), c['found']))
    for c in extra['extract_cases']:
        ex.add(P.extract_prompt(spec, c['question']))
    for c in extra['e2e_cases']:
        ex.add(P.extract_prompt(spec, c['question']))
        x = c['extract']
        if x['intent'] == 'check_eligibility' and x['topic'] and x['reply'] == 'none':
            found, facts = fixture_facts(extra['fixtures'], x['student_id'], x['semester'], x['course'])
            res = [oracle.decide(spec, cid, facts, found) for cid in spec['topics'][x['topic']]['clauses']]
            for cid in spec['topics'][x['topic']]['clauses']:
                de.add(P.decide_prompt(spec, cid, facts, found))
            ag.add(P.aggregate_prompt(spec, x['topic'], res))
    for c in extra['policy_cases']:
        po.add(P.policy_prompt(spec, c['clause_ids'], c['question']))
    return ex, de, po, ag


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--spec-dir', default='spec'); ap.add_argument('--out-dir', default='data'); ap.add_argument('--seed', type=int, default=1234)
    ap.add_argument('--n-extract', type=int, default=1800); ap.add_argument('--per-clause', type=int, default=80)
    ap.add_argument('--per-topic', type=int, default=100); ap.add_argument('--holdout-per-variant', type=int, default=4)
    ap.add_argument('--val-fraction', type=float, default=0.05)
    a = ap.parse_args()
    sd, od = Path(a.spec_dir), Path(a.out_dir); od.mkdir(parents=True, exist_ok=True)
    spec = load_spec(sd); q = load_json(sd / 'questions.json'); gold = load_json(sd / 'test.json'); extra = load_json(sd / 'test_extra.json')
    rng = random.Random(a.seed); fill = Fill(q, rng)
    g_ex, g_de, g_po, g_ag = golden_prompts(spec, gold, extra)
    tasks = {'extract': [], 'decide': [], 'aggregate': [], 'policy': []}
    seen = set()

    # ---- DECIDE: per clause, equal share per achievable verdict ----
    per_clause_counts = {}
    for cl in spec['clauses']:
        need = P.needed_fields(cl)
        classes = set()
        prng = random.Random(a.seed + 11)
        for _ in range(500):
            classes.add(oracle.decide(spec, cl['id'], S.sample_for_clause(prng, spec, cl, need))['verdict'])
        quota, counts, tries = math.ceil(a.per_clause / len(classes)), Counter(), 0
        while sum(counts.values()) < a.per_clause and tries < a.per_clause * 60:
            tries += 1
            facts = S.sample_for_clause(rng, spec, cl, need)
            user = P.decide_prompt(spec, cl['id'], facts, True)
            out = oracle.decide(spec, cl['id'], facts)
            if user in g_de or user in seen or counts[out['verdict']] >= quota:
                continue
            counts[out['verdict']] += 1; seen.add(user); tasks['decide'].append(row(P.SYS_DECIDE, user, out))
        nf = P.decide_prompt(spec, cl['id'], {}, False)
        if nf not in g_de and nf not in seen:
            seen.add(nf); tasks['decide'].append(row(P.SYS_DECIDE, nf, oracle.decide(spec, cl['id'], {}, False)))
        per_clause_counts[cl['id']] = dict(counts)

    # ---- AGGREGATE: per topic ----
    agg_counts = {}
    for tid, t in spec['topics'].items():
        prng = random.Random(a.seed + 13)
        classes = set()
        for _ in range(400):
            anchor = spec['clauses_by_id'][prng.choice(t['clauses'])]
            f = S.sample_for_clause(prng, spec, anchor, P.needed_fields(anchor))
            classes.add(oracle.aggregate(spec, tid, [oracle.decide(spec, c, f) for c in t['clauses']])['verdict'])
        quota, counts, tries = math.ceil(a.per_topic / len(classes)), Counter(), 0
        while sum(counts.values()) < a.per_topic and tries < a.per_topic * 60:
            tries += 1
            found = rng.random() > 0.03
            anchor = spec['clauses_by_id'][rng.choice(t['clauses'])]
            facts = S.sample_for_clause(rng, spec, anchor, P.needed_fields(anchor)) if found else {}
            if found and rng.random() < 0.5:
                other = spec['clauses_by_id'][rng.choice(t['clauses'])]
                S.snap(rng, spec, other, facts)
            res = [oracle.decide(spec, c, facts, found) for c in t['clauses']]
            out = oracle.aggregate(spec, tid, res)
            user = P.aggregate_prompt(spec, tid, res)
            if user in g_ag or user in seen or counts[out['verdict']] >= quota:
                continue
            counts[out['verdict']] += 1; seen.add(user); tasks['aggregate'].append(row(P.SYS_AGGREGATE, user, out))
        agg_counts[tid] = dict(counts)

    # ---- POLICY + EXTRACT ----
    gi = {g['id']: g for g in q['groups']}
    pol_group = {'intent': 'policy_question'}
    for msg, ids in policy_messages(q, 'train'):
        user = P.policy_prompt(spec, ids, msg)
        if user not in g_po and user not in seen:
            seen.add(user); tasks['policy'].append(row(P.SYS_POLICY, user, policy_answer(spec, ids)))
        eu = P.extract_prompt(spec, msg)
        if eu not in g_ex and eu not in seen:
            seen.add(eu); tasks['extract'].append(row(P.SYS_EXTRACT, eu, make_extract(spec, q, pol_group, msg, fill, ids)[1]))
    for g in q['groups']:
        if g['intent'] == 'policy_question':
            for v in [x for x in g['variants'] if not x.get('holdout')]:
                ids = g['clause_ids']
                user = P.policy_prompt(spec, ids, v['text'])
                if user not in g_po and user not in seen:
                    seen.add(user); tasks['policy'].append(row(P.SYS_POLICY, user, policy_answer(spec, ids)))
                eu = P.extract_prompt(spec, v['text'])
                if eu not in g_ex and eu not in seen:
                    seen.add(eu); tasks['extract'].append(row(P.SYS_EXTRACT, eu, make_extract(spec, q, g, v['text'], fill)[1]))
    others = [(g, v) for g in q['groups'] if g['intent'] != 'policy_question' for v in g['variants'] if not v.get('holdout')]
    tries = 0
    while len(tasks['extract']) < a.n_extract and tries < a.n_extract * 20:
        g, v = others[tries % len(others)]; tries += 1
        msg, lab = make_extract(spec, q, g, v['text'], fill)
        eu = P.extract_prompt(spec, msg)
        if eu in g_ex or eu in seen:
            continue
        seen.add(eu); tasks['extract'].append(row(P.SYS_EXTRACT, eu, lab))

    # ---- holdout extraction rows ----
    hold, hrng = [], random.Random(a.seed + 1); hfill = Fill(q, hrng)
    for g in q['groups']:
        if g['intent'] == 'policy_question' and 'clause_ids' not in g:
            continue
        for v in [x for x in g['variants'] if x.get('holdout')]:
            for k in range(a.holdout_per_variant):
                msg, lab = make_extract(spec, q, g, v['text'], hfill)
                eu = P.extract_prompt(spec, msg)
                if eu not in seen and eu not in g_ex:
                    hold.append({'id': f"H-{g['id']}-{k}", 'system': P.SYS_EXTRACT, 'user': eu, 'expected': lab})
    hpol = list(policy_messages(q, 'holdout'))
    hrng.shuffle(hpol)
    for i, (msg, ids) in enumerate(hpol[:120]):
        eu = P.extract_prompt(spec, msg)
        if eu not in seen and eu not in g_ex:
            hold.append({'id': f'H-POL-{i}', 'system': P.SYS_EXTRACT, 'user': eu, 'expected': make_extract(spec, q, pol_group, msg, hfill, ids)[1]})

    train, val = [], []
    for name, rows in tasks.items():
        rng.shuffle(rows); n = max(1, int(len(rows) * a.val_fraction)); val += rows[:n]; train += rows[n:]
    rng.shuffle(train); rng.shuffle(val)
    users = {r['messages'][1]['content'] for r in train + val}
    assert not (users & (g_ex | g_de | g_po | g_ag)), 'LEAKAGE: golden prompt in training data'
    assert not ({h['user'] for h in hold} & users), 'LEAKAGE: holdout prompt in training data'
    for fn, rows in (('train.jsonl', train), ('val.jsonl', val)):
        with open(od / fn, 'w', encoding='utf-8') as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
    with open(od / 'holdout_extract.jsonl', 'w', encoding='utf-8') as f:
        for h in hold:
            f.write(json.dumps(h, ensure_ascii=False) + '\n')
    sizes = {k: max((len(r['messages'][1]['content']) + len(r['messages'][2]['content']) for r in v), default=0) for k, v in tasks.items()}
    manifest = {'builder_version': BUILDER_VERSION, 'seed': a.seed, 'counts': {k: len(v) for k, v in tasks.items()}, 'train_rows': len(train), 'val_rows': len(val),
                'holdout_rows': len(hold), 'decide_verdicts': dict(Counter(json.loads(r['messages'][2]['content'])['verdict'] for r in tasks['decide'])),
                'aggregate_verdicts': dict(Counter(json.loads(r['messages'][2]['content'])['verdict'] for r in tasks['aggregate'])),
                'decide_clauses_covered': len(per_clause_counts), 'max_chars_by_task': sizes, 'approx_max_tokens_chars_div_3': max(sizes.values()) // 3,
                'sha256': {n: sha_file(sd / n) for n in ('rules.yml', 'rules.compiled.yml', 'record_schema.json', 'questions.json', 'test.json', 'test_extra.json', 'decisions.yml')},
                'leakage_check': 'PASSED'}
    manifest['sha256'].update({n: sha_file(od / n) for n in ('train.jsonl', 'val.jsonl', 'holdout_extract.jsonl')})
    manifest['decide_rows_per_clause'] = {k: sum(v.values()) for k, v in per_clause_counts.items()}
    train_ids = Counter(re.search(r'<CLAUSE id=(\S+)', r['messages'][1]['content']).group(1) for r in train + val if r['messages'][0]['content'] == P.SYS_DECIDE)
    zero = [cl['id'] for cl in spec['clauses'] if train_ids[cl['id']] <= 1]
    manifest['clauses_with_at_most_one_training_row'] = zero
    manifest['decide_training_rows_per_clause'] = {cl['id']: train_ids[cl['id']] for cl in spec['clauses']}
    if zero:
        manifest['info_golden_exhausts_input_space'] = ('These clauses have (almost) no training rows because every possible input is already a golden case and golden prompts are never trained on (NN-5). '
                                                         'They are measured as UNSEEN-clause generalisation. See FLAGS.md F-13 / decision D9.')
    json.dump(manifest, open(od / 'dataset_manifest.json', 'w'), indent=2)
    print(json.dumps(manifest, indent=2))


if __name__ == '__main__':
    main()
```

**`tests/test_build_dataset.py`**

```python
"""CP-04: dataset is reproducible, leakage-free, covers every clause, and labels follow the reply rules."""
import json, subprocess, sys, tempfile
from pathlib import Path
from conftest_paths import ROOT, SPEC, GOLD, EXTRA, QUESTIONS
from elig import prompts as P
from elig.common import flatten


def build(out, seed='1234'):
    subprocess.run([sys.executable, str(ROOT / 'scripts' / 'build_dataset.py'), '--spec-dir', str(ROOT / 'spec'), '--out-dir', out, '--seed', seed,
                    '--n-extract', '700', '--per-clause', '30', '--per-topic', '30'], check=True, capture_output=True, cwd=ROOT)
    return json.load(open(Path(out) / 'dataset_manifest.json'))


def rows(path):
    return [json.loads(l) for l in open(path, encoding='utf-8')]


def test_reproducible_leakage_free_and_covers_all_clauses():
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        m1, m2 = build(a), build(b)
        assert m1['sha256']['train.jsonl'] == m2['sha256']['train.jsonl']
        assert m1['leakage_check'] == 'PASSED'
        assert m1['decide_clauses_covered'] == len(SPEC['clauses']) and isinstance(m1['clauses_with_at_most_one_training_row'], list)
        moved = set(SPEC['meta'].get('golden_moved_to_training') or [])   # cases the user explicitly allowed into training
        golden = {P.decide_prompt(SPEC, c['expected_clause'], flatten(c['record']), True) for i, c in enumerate(GOLD, 1) if i not in moved}
        golden |= {P.extract_prompt(SPEC, c['question']) for c in EXTRA['extract_cases']}
        for fn in ('train.jsonl', 'val.jsonl'):
            assert not ({r['messages'][1]['content'] for r in rows(Path(a) / fn)} & golden)


def test_all_five_verdicts_and_all_four_tasks_present():
    with tempfile.TemporaryDirectory() as a:
        m = build(a)
        assert set(m['decide_verdicts']) == {'ELIGIBLE', 'NOT_ELIGIBLE', 'INSUFFICIENT_RECORD', 'NOT_APPLICABLE'}
        assert 'REFER_TO_AUTHORITY' in m['aggregate_verdicts'] and all(m['counts'][t] > 0 for t in ('extract', 'decide', 'aggregate', 'policy'))


def test_no_holdout_text_in_training():
    with tempfile.TemporaryDirectory() as a:
        build(a)
        blob = open(Path(a) / 'train.jsonl').read() + open(Path(a) / 'val.jsonl').read()
        for g in QUESTIONS['groups']:
            for v in g['variants']:
                if v.get('holdout') and '{' not in v['text']:
                    assert v['text'] not in blob, v['text']


def test_extract_labels_follow_reply_rule():
    with tempfile.TemporaryDirectory() as a:
        build(a)
        for r in rows(Path(a) / 'train.jsonl'):
            if r['messages'][0]['content'] != P.SYS_EXTRACT:
                continue
            o = json.loads(r['messages'][2]['content'])
            if o['intent'] == 'out_of_scope':
                assert o['reply'] and o['topic'] is None
            if o['intent'] == 'policy_question':
                assert o['reply'] is None and o['clause_ids'] and o['topic'] is None
            if o['intent'] == 'check_eligibility' and o['reply'] is None:
                t = SPEC['topics'][o['topic']]
                assert o['student_id'] and o['semester'] and (o['course'] or not t['needs_course'])


def test_longest_answer_fits_the_generation_budget():
    from elig.runtime import MAX_NEW_TOKENS
    with tempfile.TemporaryDirectory() as a:
        build(a)
        longest = max(len(r['messages'][2]['content']) for fn in ('train.jsonl', 'val.jsonl') for r in rows(Path(a) / fn))
        assert longest // 3 < MAX_NEW_TOKENS, f'longest answer ~{longest // 3} tokens would be truncated at {MAX_NEW_TOKENS}'
```

**S2. If real id/course/semester formats were given (F-14):** update `surface_forms` in `spec/questions.json` and `Fill.sid/course/sem` in `build_dataset.py`; tell the user which files changed; re-run Phase 01's validator and Phase 03's cross-check afterwards.

**S3. Build.**
```bash
python scripts/build_dataset.py --out-dir data
```
Defaults: `--n-extract 1800 --per-clause 80 --per-topic 100 --holdout-per-variant 4 --val-fraction 0.05 --seed 1234`. Change them only through the Phase 08 ladder.

**S4. Read the manifest to the user.** Print `counts`, `decide_verdicts`, `aggregate_verdicts`, `clauses_with_at_most_one_training_row`, `decide_training_rows_per_clause` (lowest ten), `approx_max_tokens_chars_div_3`, `info_golden_exhausts_input_space`. If a single-boolean topic has few distinct prompts (for example `mse_deputation`), that is inherent, not an error.

**S5. Context budget.** The estimate is characters divided by 3. The Colab notebook measures with the real tokenizer and asserts every example fits `MAX_LEN = 2048`. If either is exceeded: `E-DATA-CTX`, decision **D7**: shorten clause texts (recommended; the user decides which text) or add retrieval (changes the stack; needs written approval).

**S6. Tests and complete.**
```bash
pytest -q tests/test_build_dataset.py
python scripts/agent_state.py complete 04
```

## 4. Tests
`tests/test_build_dataset.py`: building twice with the same seed gives identical `train.jsonl`; leakage check passes; every compiled clause is covered; all five verdicts appear across DECIDE (REFER appears in AGGREGATE); no non-templated holdout text appears in training; EXTRACT labels follow the reply rules (refusal for out-of-scope, no reply only when every required slot is present, policy rows name clause ids).

## 5. Checkpoints

| ID | Command | PASS when |
|---|---|---|
| CP-04-1 | `pytest -q tests/test_build_dataset.py` | 5 passed |
| CP-04-2 | `python -c "import json;m=json.load(open('data/dataset_manifest.json'));print(m['leakage_check'])"` | `PASSED` |
| CP-04-3 | same manifest | `decide_clauses_covered` equals the number of compiled clauses (38) |
| CP-04-4 | same manifest | `approx_max_tokens_chars_div_3` <= 2048 |
| CP-04-5 | two builds, `sha256sum data/train.jsonl` | identical |
| CP-04-6 | `wc -l data/holdout_extract.jsonl` | > 0 |
| CP-04-7 | your phase report | the zero-row clause list and F-13 are stated to the user |

## 6. Errors

| Code | Condition | Action |
|---|---|---|
| `E-DATA-CTX` | token estimate above budget | ask D7 |
| `E-STATE-STALE` | a spec file, `prompts.py`, `oracle.py` or `sampling.py` changed | redo from the first stale phase |
| `LEAKAGE` assertion | golden or holdout prompt in training | stop; never delete the assertion |
| `E-DATA-BAL` | `balance_warning` present (a clause with fewer than 3 distinct situations) | report the clause, ask |

## 7. Exit
Phase report with the manifest counts and the four sha256 values (12 chars). Tell the user which files to upload to Drive next (the `data/` directory).
