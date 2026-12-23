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
    print(f"Starting decide_golden ({len(gold)} cases)...", flush=True)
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
        if i % 25 == 0 or i == len(gold):
            print(f"  decide_golden: {i}/{len(gold)} done (score: {ok}/{n})", flush=True)
    sec['decide_golden'] = (ok, n); rep['accepted_golden_disagreements_skipped'] = skipped
    rep['golden_moved_to_training'] = sorted(moved); rep['extra_moved_to_training'] = sorted(xmoved)
    rep['decide_golden_by_clause'] = {k: f'{a}/{b}' for k, (a, b) in sorted(by_clause.items())}

    ok = 0
    decide_extra_cases = [x for x in extra['decide_cases_extra'] if x['id'] not in xmoved]
    print(f"Starting decide_extra ({len(decide_extra_cases)} cases)...", flush=True)
    for i, c in enumerate(decide_extra_cases, 1):
        good = decide_case(c['clause'], flatten(c['record']), c['found'], c['expected_verdict'])
        ok += good
        if not good:
            rep['failures'].append(c['id'])
        if i % 10 == 0 or i == len(decide_extra_cases):
            print(f"  decide_extra: {i}/{len(decide_extra_cases)} done (score: {ok}/{i})", flush=True)
    sec['decide_extra'] = (ok, len(extra['decide_cases_extra']) - len(xmoved))

    ok = 0
    print(f"Starting extract ({len(extra['extract_cases'])} cases)...", flush=True)
    for i, c in enumerate(extra['extract_cases'], 1):
        user = P.extract_prompt(spec, c['question'])
        g, bad = _try(model, P.SYS_EXTRACT, user, P.EXTRACT_SCHEMA)
        rep['calls'] += 1; rep['invalid_json'] += bad
        if g and extract_ok(g, c['expect'], c['expect']['reply'] == 'required'):
            ok += 1
        else:
            rep['failures'].append(c['id'])
        if i % 10 == 0 or i == len(extra['extract_cases']):
            print(f"  extract: {i}/{len(extra['extract_cases'])} done (score: {ok}/{i})", flush=True)
    sec['extract'] = (ok, len(extra['extract_cases']))

    ok = 0
    print(f"Starting holdout_extract ({len(holdout_rows)} cases)...", flush=True)
    for i, h in enumerate(holdout_rows, 1):
        g, bad = _try(model, h['system'], h['user'], P.EXTRACT_SCHEMA)
        rep['calls'] += 1; rep['invalid_json'] += bad
        if g and extract_ok(g, h['expected'], h['expected']['reply'] is not None):
            ok += 1
        else:
            rep['failures'].append(h['id'])
        if i % 50 == 0 or i == len(holdout_rows):
            print(f"  holdout_extract: {i}/{len(holdout_rows)} done (score: {ok}/{i})", flush=True)
    sec['holdout_extract'] = (ok, len(holdout_rows))

    ok = 0
    print(f"Starting policy ({len(extra['policy_cases'])} cases)...", flush=True)
    for i, c in enumerate(extra['policy_cases'], 1):
        prompt = P.policy_prompt(spec, c['clause_ids'], c['question'])
        g, bad = _try(model, P.SYS_POLICY, prompt, P.POLICY_SCHEMA)
        rep['calls'] += 1; rep['invalid_json'] += bad
        good = bool(g) and set(g['clauses']) == set(c['clause_ids']) and all(s.lower() in g['answer'].lower() for s in c['must_contain']) and numbers_ok(g['answer'], prompt)
        if g and not numbers_ok(g['answer'], prompt):
            rep['halluc_numbers'] += 1
        ok += good
        if not good:
            rep['failures'].append(c['id'])
        print(f"  policy: {i}/{len(extra['policy_cases'])} done (score: {ok}/{i})", flush=True)
    sec['policy'] = (ok, len(extra['policy_cases']))

    con = connect(); seed(con, extra['fixtures'])
    pipe = Pipeline(model, spec, con)
    ok = 0
    print(f"Starting aggregate_e2e ({len(extra['e2e_cases'])} cases)...", flush=True)
    for i, c in enumerate(extra['e2e_cases'], 1):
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
        print(f"  aggregate_e2e: {i}/{len(extra['e2e_cases'])} done (score: {ok}/{i})", flush=True)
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


def _bump_slice(bucket, key, ok):
    cur = bucket.setdefault(key, {'passed': 0, 'total': 0})
    cur['passed'] += int(ok)
    cur['total'] += 1


def _finalize_slices(bucket):
    return {
        k: {'passed': v['passed'], 'total': v['total'], 'rate': round(v['passed'] / max(1, v['total']), 4)}
        for k, v in sorted(bucket.items())
    }


def run_stage_attribution(model, spec, gold, extra):
    """E0.3: Teacher-forced DECIDE and AGGREGATE attribution + per-slice breakdown."""
    accepted = set(spec['meta'].get('accepted_golden_disagreements') or [])
    moved = set(spec['meta'].get('golden_moved_to_training') or [])
    xmoved = set(spec['meta'].get('extra_moved_to_training') or [])

    d_ok = d_n = 0
    d_fail, by_clause, by_verdict, by_prog, confusion = [], {}, {}, {}, {}

    def _run_decide(case_id, cid, facts, found, expected):
        nonlocal d_ok, d_n
        prompt = P.decide_prompt(spec, cid, facts, found)
        g, _ = _try(model, P.SYS_DECIDE, prompt, P.DECIDE_SCHEMA)
        got_v = g['verdict'] if g else 'INVALID_JSON'
        good = bool(g) and got_v == expected and g['clause'] == cid and numbers_ok(g['explanation'], prompt) and ids_ok(g['explanation'], prompt)
        d_n += 1
        d_ok += int(good)
        if not good:
            d_fail.append(case_id)
        _bump_slice(by_clause, cid, good)
        _bump_slice(by_verdict, expected, good)
        prog = facts.get('student.programme_name') or facts.get('student.programme_level') or 'unknown'
        _bump_slice(by_prog, str(prog), good)
        row = confusion.setdefault(expected, {})
        row[got_v] = row.get(got_v, 0) + 1

    for i, c in enumerate(gold, 1):
        if i in moved or i in accepted:
            continue
        _run_decide(f'G-{i:03d}:{c["expected_clause"]}', c['expected_clause'], flatten(c['record']), True, c['expected_verdict'])

    for c in extra['decide_cases_extra']:
        if c['id'] in xmoved:
            continue
        _run_decide(c['id'], c['clause'], flatten(c['record']), c['found'], c['expected_verdict'])

    a_ok = a_n = 0
    a_fail, by_topic = [], {}
    for c in extra['e2e_cases']:
        x = c['extract']
        if x['intent'] != 'check_eligibility' or not x.get('topic') or x.get('reply') == 'required':
            continue
        found, facts = fixture_facts(extra['fixtures'], x['student_id'], x['semester'], x['course'])
        res = [oracle.decide(spec, cid, facts, found) for cid in spec['topics'][x['topic']]['clauses']]
        prompt = P.aggregate_prompt(spec, x['topic'], res)
        g, _ = _try(model, P.SYS_AGGREGATE, prompt, P.AGGREGATE_SCHEMA)
        good = bool(g) and g['verdict'] == c['expect']['verdict'] and numbers_ok(g['explanation'], prompt) and ids_ok(g['explanation'], prompt)
        a_n += 1
        a_ok += int(good)
        if not good:
            a_fail.append(c['id'])
        _bump_slice(by_topic, x['topic'], good)

    return {
        'teacher_forced_decide': {
            'passed': d_ok, 'total': d_n, 'rate': round(d_ok / max(1, d_n), 4),
            'failures': d_fail,
            'by_clause': _finalize_slices(by_clause),
            'by_verdict': _finalize_slices(by_verdict),
            'by_programme': _finalize_slices(by_prog),
            'confusion_matrix': confusion,
        },
        'teacher_forced_aggregate': {
            'passed': a_ok, 'total': a_n, 'rate': round(a_ok / max(1, a_n), 4),
            'failures': a_fail,
            'by_topic': _finalize_slices(by_topic),
        },
    }
