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


def _decide_table(cl, facts):
    """Evaluate a declarative first-match decision table clause (e.g. R10).
    Checks missing fields lazily per row so non-applicable branches don't demand irrelevant inputs.
    """
    cid = cl['id']
    tbl = cl['decision_table']
    for row in tbl['rows']:
        when = row.get('when', [])
        missing = []
        matched = True
        for c in when:
            known, ok, m = eval_cond(c, facts)
            if not known:
                missing = _uniq(missing + m)
                matched = False
            elif not ok:
                matched = False
                missing = []
                break
        if missing:
            return _res(cid, 'INSUFFICIENT_RECORD', f"{cid}: cannot decide, missing {', '.join(short(p) for p in missing)}.", missing)
        if matched:
            return _res(cid, row['verdict'], f"{cid}: {row['explanation']}")
    return _res(cid, 'INSUFFICIENT_RECORD', f'{cid}: cannot decide, no decision table row matched.', [])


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
    if cl.get('decision_table'):
        return _decide_table(cl, facts)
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
    sc = t.get('shortage_clear')
    cleared_ids = set()
    if sc:
        by_id = {r['clause']: r for r in results}
        clearer = by_id.get(sc['by_clause'])
        if clearer and clearer['verdict'] == 'ELIGIBLE':
            cleared_ids = {cid for cid in sc['clears'] if by_id.get(cid, {}).get('verdict') == 'NOT_ELIGIBLE'}
    app = [r for r in results if r['verdict'] != 'NOT_APPLICABLE' and r['clause'] not in cleared_ids]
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
        if cleared_ids:
            text += f" Cleared by {sc['by_clause']}: {', '.join(sorted(cleared_ids))}."
    elif verdict == 'NOT_ELIGIBLE':
        text = t['phrases']['NOT_ELIGIBLE'] + ' ' + ' '.join(r['explanation'] for r in by('NOT_ELIGIBLE'))
        if by('INSUFFICIENT_RECORD'):
            text += ' Could not check: ' + ', '.join(r['clause'] for r in by('INSUFFICIENT_RECORD')) + '.'
    elif verdict == 'INSUFFICIENT_RECORD':
        text = 'Cannot decide. ' + ' '.join(r['explanation'] for r in by('INSUFFICIENT_RECORD'))
    else:
        text = 'Refer to authority. ' + ' '.join(r['explanation'] for r in by('REFER_TO_AUTHORITY'))
    return {'verdict': verdict, 'clauses': ids, 'missing': missing, 'referral': referral, 'explanation': text}
