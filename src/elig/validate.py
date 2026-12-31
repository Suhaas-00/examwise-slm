"""Spec validator. ERRORS stop the agent (E-* codes). FLAGS are known open issues that must be shown to the user."""
import json
import re
from collections import Counter
from pathlib import Path
from .common import load_spec, load_json, flatten

VALID_OPS = ('>=', '<=', '<', '>', '==', 'in', 'not_in', 'all>=')
KINDS = ('gate', 'route', 'pass', 'decision_table')
INTENTS = ('check_eligibility', 'policy_question', 'out_of_scope')
PH_RE = re.compile(r'\{(sid|course|sem|p)\}')
VERDICTS = ('ELIGIBLE', 'NOT_ELIGIBLE', 'INSUFFICIENT_RECORD', 'REFER_TO_AUTHORITY', 'NOT_APPLICABLE')


def _nums(v):
    if isinstance(v, bool):
        return []
    if isinstance(v, (int, float)):
        return [v]
    if isinstance(v, dict):
        return [x for k in ('then', 'else', 'pivot') for x in _nums(v.get(k))] + [x for x in v.get('cases', {}).values() if isinstance(x, (int, float))]
    return []


def schema_paths(schema):
    out = set()
    for sec, body in schema['record_schema'].items():
        for k, x in body.items():
            if isinstance(x, dict):
                out |= {f'{sec}.{k}.{k2}' for k2 in x}
            else:
                out.add(f'{sec}.{k}')
    return out


def validate_rules(spec, schema, require_verified=False):
    errs, flags = [], []
    E = lambda c, m: errs.append((c, m))
    meta, raw, sp = spec['meta'], spec['rules_by_id'], schema_paths(schema)
    if require_verified:
        if meta.get('verified') is not True:
            E('E-GATE-VERIFY', 'rules.compiled.yml meta.verified is not true. A human must verify the compiled rules against the ordinance.')
        elif not meta.get('verified_by') or not meta.get('verified_on'):
            E('E-GATE-VERIFY', 'verified=true but verified_by / verified_on is empty.')
    ids = [c['id'] for c in spec['clauses']]
    for i, n in Counter(ids).items():
        if n > 1:
            E('E-INCONS-RULE', f'duplicate compiled clause id {i}')
    for cid in ids:
        if cid not in raw:
            E('E-INCONS-COVERAGE', f'compiled clause {cid} does not exist in rules.yml')
    for cid in raw:
        if cid not in spec['clauses_by_id'] and cid not in spec['not_compiled']:
            E('E-INCONS-COVERAGE', f'rules.yml clause {cid} is neither compiled nor listed under not_compiled')
    for cid in spec['not_compiled']:
        if cid not in raw:
            E('E-INCONS-COVERAGE', f'not_compiled lists {cid}, which is not in rules.yml')
    for cl in spec['clauses']:
        if cl['kind'] not in KINDS:
            E('E-DATA-004', f"{cl['id']}: bad kind")
        blob = json.dumps([raw.get(x, {}) for x in [cl['id']] + cl.get('numbers_from', [])], ensure_ascii=False)
        for sect in ('scope', 'trigger', 'checks'):
            for c in cl.get(sect, []):
                if c['op'] not in VALID_OPS:
                    E('E-DATA-004', f"{cl['id']}: unsupported op {c['op']}")
                for p in [c['f']] + ([c['v'].get('map_from') or c['v'].get('cmp_from')] if isinstance(c['v'], dict) else []):
                    if p not in spec['fields']:
                        E('E-INCONS-FIELD', f"{cl['id']}: field {p} is not in the compiled field registry")
                for n in _nums(c['v']):
                    if not re.search(rf'(?<![\d.]){re.escape(format(n, "g"))}(?![\d.])', blob):
                        E('E-INCONS-NUMBER', f"{cl['id']}: number {format(n, 'g')} does not appear anywhere in its rules.yml entry")
        if cl.get('decision_table'):
            rows = cl['decision_table'].get('rows') or []
            if not rows:
                E('E-DATA-004', f"{cl['id']}: decision_table must have at least one row")
            for r in rows:
                if r.get('verdict') not in VERDICTS:
                    E('E-DATA-004', f"{cl['id']}: row {r.get('id')} bad verdict {r.get('verdict')}")
                for c in r.get('when', []):
                    if c['op'] not in VALID_OPS:
                        E('E-DATA-004', f"{cl['id']}: unsupported op {c['op']}")
                    for p in [c['f']] + ([c['v'].get('map_from') or c['v'].get('cmp_from')] if isinstance(c['v'], dict) else []):
                        if p not in spec['fields']:
                            E('E-INCONS-FIELD', f"{cl['id']}: field {p} is not in the compiled field registry")
                    for n in _nums(c['v']):
                        if not re.search(rf'(?<![\d.]){re.escape(format(n, "g"))}(?![\d.])', blob):
                            E('E-INCONS-NUMBER', f"{cl['id']}: number {format(n, 'g')} does not appear anywhere in its rules.yml entry")
        if cl.get('pass_verdict') == 'REFER_TO_AUTHORITY' and not cl.get('authority'):
            E('E-DATA-004', f"{cl['id']}: REFER_TO_AUTHORITY needs authority")
    for p, m in spec['fields'].items():
        if m['source'] == 'schema' and p not in sp:
            E('E-INCONS-SCHEMA', f'{p} is marked source=schema but is not in record_schema.json')
        if m['source'] == 'rule_fields' and p in sp:
            E('E-INCONS-SCHEMA', f'{p} is marked rule_fields but it IS in record_schema.json')
    in_topic = set()
    for tid, t in spec['topics'].items():
        if t['combine'] not in ('all', 'any'):
            E('E-DATA-005', f'topic {tid}: combine must be all or any')
        if not {'ELIGIBLE', 'NOT_ELIGIBLE'} <= set(t['phrases']):
            E('E-DATA-005', f'topic {tid}: phrases need ELIGIBLE and NOT_ELIGIBLE')
        for cid in t['clauses']:
            if cid not in spec['clauses_by_id']:
                E('E-INCONS-COVERAGE', f'topic {tid} lists unknown/uncompiled clause {cid}')
            in_topic.add(cid)
    for cid in ids:
        if cid not in in_topic:
            E('E-INCONS-COVERAGE', f'compiled clause {cid} belongs to no topic')
    # ---- flags (open issues the user must see) ----
    rf = sorted(c['id'] for c in spec['clauses'] for sect in ('scope', 'trigger', 'checks') for x in c.get(sect, [])
                if spec['fields'].get(x['f'], {}).get('source') == 'rule_fields')
    if rf:
        flags.append(('F-04', f"{len(set(rf))} compiled clauses read fields that are NOT in record_schema.json (rule_fields.*): {sorted(set(rf))}. Against a schema-conformant record store they always return INSUFFICIENT_RECORD."))
    nums = sorted(int(m.group(1)) for k in raw for m in [re.match(r'R(\d+)-', k)] if m)
    gaps = [f'R{i:02d}' for i in range(1, max(nums) + 1) if i not in nums]
    flags.append(('F-08', f'rules.yml has no clauses with ids {gaps}. Intentional?'))
    if spec['not_compiled']:
        flags.append(('F-10', f"{len(spec['not_compiled'])} rules.yml clauses are not executable and are answered as policy text only: {sorted(spec['not_compiled'])}"))
    blocked = [c['id'] for c in spec['clauses'] if c.get('blocked')]
    if blocked:
        flags.append(('F-06', f'blocked clauses (missing resource): {blocked}'))
    if meta.get('verified') is not True:
        flags.append(('F-00', 'compiled rules are an UNVERIFIED AI draft'))
    return errs, flags


def validate_questions(q, spec):
    errs = []
    E = lambda c, m: errs.append((c, m))
    texts, gids = set(), [g['id'] for g in q['groups']]
    for i, n in Counter(gids).items():
        if n > 1:
            E('E-DATA-010', f'duplicate group id {i}')
    for g in q['groups']:
        if g['intent'] not in INTENTS:
            E('E-DATA-011', f"{g['id']}: bad intent")
        if g['intent'] == 'check_eligibility' and g.get('topic') is not None and g['topic'] not in spec['topics']:
            E('E-DATA-012', f"{g['id']}: unknown topic {g.get('topic')}")
        for cid in g.get('clause_ids', []):
            if cid not in spec['rules_by_id']:
                E('E-DATA-012', f"{g['id']}: unknown clause {cid}")
        train = [v for v in g['variants'] if not v.get('holdout')]
        if len(train) < q['meta']['min_variants_per_group_check']:
            E('E-DATA-013', f"{g['id']}: only {len(train)} training variants")
        if not any(v.get('holdout') for v in g['variants']):
            E('E-DATA-014', f"{g['id']}: no holdout variant")
        allowed = set(g['slots'])
        for v in g['variants']:
            for ph in PH_RE.findall(v['text']):
                if ph not in allowed:
                    E('E-DATA-015', f"{g['id']}: placeholder {{{ph}}} not in slots {g['slots']}")
            for s in allowed:
                if '{' + s + '}' not in v['text']:
                    E('E-DATA-016', f"{g['id']}: slot {s} declared but missing in '{v['text']}'")
            if v['text'] in texts:
                E('E-DATA-017', f"duplicate variant text: '{v['text']}'")
            texts.add(v['text'])
    for cid in spec['rules_by_id']:
        ph = q['clause_phrases'].get(cid)
        if not ph or len(ph.get('train', [])) < 2 or not ph.get('holdout'):
            E('E-DATA-018', f'clause_phrases for {cid} needs 2 train phrases and 1 holdout phrase')
    for t in spec['topics']:
        if not any(g.get('topic') == t for g in q['groups']):
            E('E-DATA-019', f'no question group for topic {t}')
    return errs


def validate_tests(gold, extra, spec, schema):
    errs, flags = [], []
    E = lambda c, m: errs.append((c, m))
    reg = set(spec['fields'])
    for i, c in enumerate(gold, 1):
        if c['expected_clause'] not in spec['rules_by_id']:
            E('E-INCONS-GOLDEN', f'golden case {i}: unknown clause {c["expected_clause"]}')
        if c['expected_verdict'] not in VERDICTS:
            E('E-INCONS-GOLDEN', f'golden case {i}: bad verdict {c["expected_verdict"]}')
        for p in flatten(c['record']):
            if p not in reg:
                E('E-INCONS-GOLDEN-FIELD', f'golden case {i}: record path {p} is not in the compiled field registry')
    ids = [c['id'] for s in ('decide_cases_extra', 'extract_cases', 'policy_cases', 'e2e_cases') for c in extra[s]]
    for i, n in Counter(ids).items():
        if n > 1:
            E('E-DATA-020', f'duplicate extra test id {i}')
    for c in extra['decide_cases_extra']:
        if c['clause'] not in spec['clauses_by_id']:
            E('E-INCONS-GOLDEN', f"{c['id']}: unknown clause")
    for f in extra['fixtures']:
        if not f['student_id'].startswith('S9'):
            E('E-DATA-023', f"fixture {f['student_id']} must use the reserved S9xxx range")
    covered = {c['expected_clause'] for c in gold} | {c['clause'] for c in extra['decide_cases_extra']}
    unc = sorted(set(spec['clauses_by_id']) - {c['expected_clause'] for c in gold})
    flags.append(('F-07', f'compiled clauses with NO case in your test.json: {unc}. (Covered only by this kit\'s extra cases: {sorted(set(unc) & covered)}; no case at all: {sorted(set(unc) - covered)})'))
    return errs, flags


def run_all(spec_dir, require_verified=False):
    d = Path(spec_dir)
    errs, flags = [], []
    if (d / 'questions.json').read_bytes() == (d / 'test.json').read_bytes():
        errs.append(('E-DATA-DUP', 'questions.json is byte-identical to test.json: it contains no student questions'))
    if errs:
        return errs, flags
    spec = load_spec(d)
    schema = load_json(d / 'record_schema.json')
    e, f = validate_rules(spec, schema, require_verified); errs += e; flags += f
    if not e:
        errs += validate_questions(load_json(d / 'questions.json'), spec)
        e2, f2 = validate_tests(load_json(d / 'test.json'), load_json(d / 'test_extra.json'), spec, schema); errs += e2; flags += f2
    return errs, flags
