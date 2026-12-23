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


def extract_question_text(user_prompt: str) -> str:
    m = re.search(r'<MESSAGE>\n(.*?)\n</MESSAGE>', user_prompt, re.DOTALL)
    if m:
        return m.group(1)
    m = re.search(r'<QUESTION>\n(.*?)\n</QUESTION>', user_prompt, re.DOTALL)
    return m.group(1) if m else user_prompt


def word_ngrams(text: str, n: int = 5) -> set:
    words = re.findall(r'[a-z0-9]+', text.lower())
    if len(words) < n:
        return {tuple(words)} if words else set()
    return {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}


def jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)


def find_near_duplicates(train_qs, eval_qs, threshold: float = 0.8, n: int = 5):
    eval_grams = [(q, word_ngrams(q, n)) for q in eval_qs]
    hits = []
    for tq in train_qs:
        tg = word_ngrams(tq, n)
        for eq, eg in eval_grams:
            sim = jaccard(tg, eg)
            if sim >= threshold:
                hits.append({'train': tq, 'eval': eq, 'jaccard': round(sim, 4)})
    return hits


def near_duplicate_distribution(train_qs, eval_qs, n: int = 5) -> dict:
    eval_grams = [word_ngrams(q, n) for q in eval_qs]
    maxes = []
    for tq in train_qs:
        tg = word_ngrams(tq, n)
        best = max((jaccard(tg, eg) for eg in eval_grams), default=0.0)
        maxes.append(best)
    maxes.sort()
    k = len(maxes)
    return {
        'train_count': len(train_qs),
        'eval_count': len(eval_qs),
        'max_jaccard': round(maxes[-1], 4) if maxes else 0.0,
        'p99_jaccard': round(maxes[int(0.99 * (k - 1))], 4) if maxes else 0.0,
        'p95_jaccard': round(maxes[int(0.95 * (k - 1))], 4) if maxes else 0.0,
        'above_0_8': sum(1 for x in maxes if x >= 0.8),
        'above_0_6': sum(1 for x in maxes if x >= 0.6),
    }


DEFAULT_BOOST_CLAUSES = (
    'R02-MSE-REPEAT-FEE,R04-MSE-REPEAT-LIMIT,R05-MSE-DEPUTATION,R19-70-30-CIA-40,'
    'R20-PSY-CIA-50,R21-PSY-PASS-BATCH,R28-ARCH-PASS,R34-ESE-FAIL-REPEAT-ESE-ONLY,'
    'R37-SUPP-2024-ELIG,R38-MAX-DURATION-7Y,R43-MBA-SUPP'
)


def _augment_extract_text(text: str, rng: random.Random) -> str:
    """Deterministic phrasing augmentation only (D-8: no LLM paraphrases)."""
    t = text
    r = rng.random()
    if r < 0.20:
        t = t.lower()
    elif r < 0.30 and t.endswith('?'):
        t = t[:-1]
    if rng.random() < 0.15:
        t = rng.choice(['Please tell me, ', 'Quick check: ', 'Hi, ']) + t
    elif rng.random() < 0.15 and not t.endswith('please'):
        t = t.rstrip('?.') + ' please'
    return t


def assert_no_near_duplicates(train_qs, eval_qs, threshold: float = 0.8, n: int = 5):
    hits = find_near_duplicates(train_qs, eval_qs, threshold=threshold, n=n)
    assert not hits, f'NEAR-DUPLICATE LEAKAGE ({len(hits)} pairs >= {threshold}): {hits[:3]}'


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
    ap.add_argument('--n-extract', type=int, default=3000); ap.add_argument('--per-clause', type=int, default=80)
    ap.add_argument('--per-topic', type=int, default=100); ap.add_argument('--holdout-per-variant', type=int, default=4)
    ap.add_argument('--val-fraction', type=float, default=0.05)
    ap.add_argument('--near-dup-threshold', type=float, default=0.80)
    ap.add_argument('--boost-clauses', default=DEFAULT_BOOST_CLAUSES)
    a = ap.parse_args()
    sd, od = Path(a.spec_dir), Path(a.out_dir); od.mkdir(parents=True, exist_ok=True)
    spec = load_spec(sd); q = load_json(sd / 'questions.json'); gold = load_json(sd / 'test.json'); extra = load_json(sd / 'test_extra.json')
    rng = random.Random(a.seed); fill = Fill(q, rng)
    g_ex, g_de, g_po, g_ag = golden_prompts(spec, gold, extra)
    tasks = {'extract': [], 'decide': [], 'aggregate': [], 'policy': []}
    seen = set()

    # ---- DECIDE: per clause, equal share per achievable verdict ----
    boost = {x.strip() for x in a.boost_clauses.split(',') if x.strip()}
    per_clause_counts = {}
    for cl in spec['clauses']:
        target_n = a.per_clause * 3 if cl['id'] in boost else a.per_clause
        need = P.needed_fields(cl)
        classes = set()
        prng = random.Random(a.seed + 11)
        for _ in range(500):
            classes.add(oracle.decide(spec, cl['id'], S.sample_for_clause(prng, spec, cl, need))['verdict'])
        quota, counts, tries = math.ceil(target_n / len(classes)), Counter(), 0
        while sum(counts.values()) < target_n and tries < target_n * 60:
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
    ev_qs_pre = [extract_question_text(u) for u in (g_ex | g_po)]
    gi = {g['id']: g for g in q['groups']}
    pol_group = {'intent': 'policy_question'}
    for msg, ids in policy_messages(q, 'train'):
        if a.near_dup_threshold is not None and find_near_duplicates([msg], ev_qs_pre, threshold=a.near_dup_threshold):
            continue
        user = P.policy_prompt(spec, ids, msg)
        if user not in g_po and user not in seen:
            seen.add(user); tasks['policy'].append(row(P.SYS_POLICY, user, policy_answer(spec, ids)))
        eu = P.extract_prompt(spec, msg)
        if eu not in g_ex and eu not in seen:
            seen.add(eu); tasks['extract'].append(row(P.SYS_EXTRACT, eu, make_extract(spec, q, pol_group, msg, fill, ids)[1]))
    for g in q['groups']:
        if g['intent'] == 'policy_question':
            for v in [x for x in g['variants'] if not x.get('holdout')]:
                if a.near_dup_threshold is not None and find_near_duplicates([v['text']], ev_qs_pre, threshold=a.near_dup_threshold):
                    continue
                ids = g['clause_ids']
                user = P.policy_prompt(spec, ids, v['text'])
                if user not in g_po and user not in seen:
                    seen.add(user); tasks['policy'].append(row(P.SYS_POLICY, user, policy_answer(spec, ids)))
                eu = P.extract_prompt(spec, v['text'])
                if eu not in g_ex and eu not in seen:
                    seen.add(eu); tasks['extract'].append(row(P.SYS_EXTRACT, eu, make_extract(spec, q, g, v['text'], fill)[1]))
    others = [(g, v) for g in q['groups'] for v in g['variants'] if not v.get('holdout')]
    pol_train = list(policy_messages(q, 'train'))
    tries = 0
    while len(tasks['extract']) < a.n_extract and tries < a.n_extract * 20:
        if pol_train and tries % 5 == 0:
            pmsg, pids = pol_train[(tries // 5) % len(pol_train)]
            msg, lab = make_extract(spec, q, pol_group, pmsg, fill, pids)
        else:
            g, v = others[tries % len(others)]
            msg, lab = make_extract(spec, q, g, v['text'], fill)
        tries += 1
        msg = _augment_extract_text(msg, rng)
        eu = P.extract_prompt(spec, msg)
        if eu in g_ex or eu in seen:
            continue
        if a.near_dup_threshold is not None and find_near_duplicates([msg], ev_qs_pre, threshold=a.near_dup_threshold):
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
                    if a.near_dup_threshold is not None and find_near_duplicates([msg], [extract_question_text(u) for u in seen if '<MESSAGE>' in u], threshold=a.near_dup_threshold):
                        continue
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
    if a.near_dup_threshold is not None:
        tr_qs = [extract_question_text(r['messages'][1]['content']) for r in train + val if r['messages'][0]['content'] in (P.SYS_EXTRACT, P.SYS_POLICY)]
        ev_qs = [extract_question_text(u) for u in ({h['user'] for h in hold} | g_ex | g_po)]
        assert_no_near_duplicates(tr_qs, ev_qs, threshold=a.near_dup_threshold)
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
