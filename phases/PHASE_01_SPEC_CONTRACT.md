# PHASE 01: Spec Contract, Compiled Rules and Human Verification

> Agent-only file. Read `SKILL.md` first. Follow literally.

| | |
|---|---|
| Depends on | Phase 00 |
| Produces | validated spec, `src/elig/common.py`, `src/elig/validate.py`, `scripts/validate_spec.py`, `tests/conftest_paths.py`, `tests/test_spec.py` |
| Needs from user | `VERIFIED by <name> on <date>` or `RUN ON DRAFT`; `QUESTIONS ACCEPTED` or the real questions file; answers on F-03, F-04, F-06, F-09, F-10, F-14 |
| Exit gate | validator passes with no errors AND the sign-offs are recorded |

## 1. Entry checks
```bash
python scripts/agent_state.py check 01
python scripts/agent_state.py start 01
python scripts/agent_state.py need R5_pip
```

## 2. Resources this phase needs
R1 flags, R2 formats, R7 (optional), `R5_pip`, R9 sign-offs.

## 3. Steps

**S1. Install** (approved by `R5_pip`): `pip install pyyaml pytest`.

**S2. Create the validator and its tests.** Create exactly:

**`src/elig/common.py`**

```python
"""Pure helpers shared by prompts/runtime/oracle/validate. NO decision logic lives here."""
import json
import re
import yaml
from pathlib import Path

SECTIONS = ('student', 'semester_record', 'course_record', 'rule_fields')
NOT_STATED = ('NOT_STATED', 'None.', None, '')


def load_yaml(path):
    with open(path, encoding='utf-8') as f:
        return yaml.safe_load(f)


def load_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def load_spec(spec_dir):
    """Bundle: compiled spec + raw rules.yml clauses + indexes."""
    d = Path(spec_dir)
    c = load_yaml(d / 'rules.compiled.yml')
    raw = load_yaml(d / 'rules.yml')
    dec = d / 'decisions.yml'
    if dec.exists():
        c['meta'].update({k: v for k, v in (load_yaml(dec) or {}).items() if k != 'evidence'})
    c['rules_raw'] = raw
    c['rules_by_id'] = {r['clause_id']: r for r in raw}
    c['clauses_by_id'] = {x['id']: x for x in c['clauses']}
    return c


def fmt(v):
    """Canonical text for a value. Used by prompts AND explanations (train/serve parity)."""
    if v is None:
        return 'NULL'
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, (int, float)):
        return format(v, 'g')
    if isinstance(v, (list, tuple)):
        return '[' + ', '.join(fmt(x) for x in v) + ']'
    return str(v)


def flatten(record, prefix=''):
    """Nested record -> {dotted.path: value}. Empty lists count as NULL (a missing value)."""
    out = {}
    for k, v in (record or {}).items():
        p = f'{prefix}{k}'
        if isinstance(v, dict):
            out.update(flatten(v, p + '.'))
        else:
            out[p] = None if (isinstance(v, list) and not v) else v
    return out


def short(path):
    return path.split('.', 1)[1] if '.' in path else path


def cond_fields(c):
    out = [c['f']]
    v = c['v']
    if isinstance(v, dict):
        out.append(v.get('map_from') or v.get('cmp_from'))
    return out


def render_v(v):
    if isinstance(v, dict) and 'map_from' in v:
        return f"by {v['map_from']} ({'; '.join(f'{k}: {fmt(x)}' for k, x in v['cases'].items())})"
    if isinstance(v, dict) and 'cmp_from' in v:
        return f"{fmt(v['then'])} if {v['cmp_from']} {v['op']} {fmt(v['pivot'])} else {fmt(v['else'])}"
    if isinstance(v, list):
        return '[' + ', '.join(fmt(x) for x in v) + ']'
    return fmt(v)


def cond_text(c):
    if c['op'] == 'all>=':
        return f"every({c['f']}) >= {render_v(c['v'])}"
    return f"{c['f']} {c['op']} {render_v(c['v'])}"


def clean_text(s):
    """Strip internal [HUMAN...] annotation markers from rules.yml text for student-facing prompts."""
    s = re.sub(r'\[HUMAN[^\]]*\]\s*', '', s or '')
    s = s.replace('(human)', '').replace('(human).', '.').replace('human override', 'override')
    return re.sub(r'\s+', ' ', s).strip()


def clause_text(rule):
    t = clean_text(rule['condition'])
    th = rule.get('threshold')
    if isinstance(th, (int, float)) and not isinstance(th, bool) and str(th) not in t:
        t += f' Threshold: {fmt(th)}.'
    elif isinstance(th, str) and th not in NOT_STATED and clean_text(th) not in t:
        t += f' Threshold: {clean_text(th)}.'
    ex = rule.get('exception_or_discretion')
    if ex not in NOT_STATED and clean_text(ex) not in ('None.', ''):
        t += ' Exception or discretion: ' + clean_text(ex)
    return t


def clause_title(spec, cid):
    if cid in spec['clauses_by_id']:
        return spec['clauses_by_id'][cid]['title']
    return spec['not_compiled'][cid]['title']


def fact_level(path):
    """Which record scope a field belongs to: student-level, course-level or semester-level."""
    if path.startswith('student.'):
        return 'student'
    if path.startswith('course_record.'):
        return 'course'
    return 'semester'


def fixture_facts(fixtures, sid, sem, course):
    """Merge fixture rows into (found, facts). Mirrors runtime.lookup() exactly (a test enforces parity)."""
    mine = [f for f in fixtures if f['student_id'] == sid]
    if not mine:
        return False, {}
    facts = {}
    for f in mine:
        for p, v in flatten(f['record']).items():
            lv = fact_level(p)
            if lv == 'student' or (lv == 'semester' and f['semester'] == sem) or (
                    lv == 'course' and f['semester'] == sem and course and f['course'] == course):
                facts[p] = v
    return True, facts


def policy_answer(spec, clause_ids):
    return {'answer': ' '.join(f"{c}: {clause_text(spec['rules_by_id'][c])}" for c in clause_ids), 'clauses': list(clause_ids)}
```

**`src/elig/validate.py`**

```python
"""Spec validator. ERRORS stop the agent (E-* codes). FLAGS are known open issues that must be shown to the user."""
import json
import re
from collections import Counter
from pathlib import Path
from .common import load_spec, load_json, flatten

VALID_OPS = ('>=', '<=', '<', '>', '==', 'in', 'not_in', 'all>=')
KINDS = ('gate', 'route', 'pass')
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
```

**`scripts/validate_spec.py`**

```python
#!/usr/bin/env python3
"""CLI: python scripts/validate_spec.py [--require-verified | --allow-draft]. Exit 1 on any ERROR. FLAGS are printed, never hidden.
--allow-draft is honoured only when the user said RUN ON DRAFT (the compiled rules are an unverified AI draft)."""
import argparse, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from elig.validate import run_all

ap = argparse.ArgumentParser(); ap.add_argument('--spec-dir', default='spec')
g = ap.add_mutually_exclusive_group(); g.add_argument('--require-verified', action='store_true'); g.add_argument('--allow-draft', action='store_true')
a = ap.parse_args()
if a.allow_draft:
    print('*** DRAFT MODE: rules.compiled.yml is an unverified AI draft ***')
errs, flags = run_all(a.spec_dir, a.require_verified)
shown = {}
for code, msg in errs:
    shown[code] = shown.get(code, 0) + 1
    if shown[code] <= 5:
        print(f'{code}: {msg}')
for code, n in shown.items():
    if n > 5:
        print(f'{code}: ... and {n - 5} more')
for code, msg in flags:
    print(f'FLAG {code}: {msg}')
print('SPEC OK' if not errs else f'{len(errs)} ERROR(S)')
sys.exit(1 if errs else 0)
```

**`tests/conftest_paths.py`**

```python
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig.common import load_spec, load_json

SPEC = load_spec(ROOT / 'spec')
GOLD = load_json(ROOT / 'spec' / 'test.json')
EXTRA = load_json(ROOT / 'spec' / 'test_extra.json')
QUESTIONS = load_json(ROOT / 'spec' / 'questions.json')
SCHEMA = load_json(ROOT / 'spec' / 'record_schema.json')
```

**`tests/test_spec.py`**

```python
"""CP-01: spec validation passes on the shipped spec and CATCHES corrupted specs."""
import copy
from conftest_paths import SPEC, QUESTIONS, SCHEMA, GOLD, EXTRA, ROOT
from elig.validate import validate_rules, validate_questions, validate_tests, run_all


def codes(errs):
    return {c for c, _ in errs}


def test_shipped_spec_is_valid_and_flags_are_reported():
    errs, flags = run_all(ROOT / 'spec')
    assert errs == [], errs
    assert flags and all(len(f) == 2 and f[0].startswith('F-') for f in flags)


def test_verification_gate_blocks_unverified_compiled_rules():
    s = copy.deepcopy(SPEC); s['meta']['verified'] = False           # independent of whether the user has signed off yet
    assert 'E-GATE-VERIFY' in codes(validate_rules(s, SCHEMA, require_verified=True)[0])
    s['meta'].update({'verified': True, 'verified_by': 'A. Human', 'verified_on': '2026-01-01'})
    assert validate_rules(s, SCHEMA, require_verified=True)[0] == []
    s['meta']['verified_by'] = None
    assert 'E-GATE-VERIFY' in codes(validate_rules(s, SCHEMA, require_verified=True)[0])


def test_threshold_not_in_source_text_is_caught():
    s = copy.deepcopy(SPEC)
    s['clauses_by_id']['R01-MSE-ATT-75']['checks'][0]['v'] = 76
    assert 'E-INCONS-NUMBER' in codes(validate_rules(s, SCHEMA)[0])


def test_uncovered_rules_clause_is_caught():
    s = copy.deepcopy(SPEC)
    del s['not_compiled']['R10-ESE-ATT-SHORTAGE-FINE']
    assert 'E-INCONS-COVERAGE' in codes(validate_rules(s, SCHEMA)[0])


def test_clause_in_no_topic_and_unknown_field_are_caught():
    s = copy.deepcopy(SPEC)
    s['topics']['promotion']['clauses'].remove('R51-YEAR2-TO-YEAR4')
    assert 'E-INCONS-COVERAGE' in codes(validate_rules(s, SCHEMA)[0])
    s = copy.deepcopy(SPEC)
    s['clauses_by_id']['R06-MSE-HALLTICKET']['checks'][0]['f'] = 'course_record.nope'
    assert 'E-INCONS-FIELD' in codes(validate_rules(s, SCHEMA)[0])


def test_schema_source_mismatch_is_caught():
    s = copy.deepcopy(SPEC)
    s['fields']['rule_fields.application_submitted_before_deadline']['source'] = 'schema'
    assert 'E-INCONS-SCHEMA' in codes(validate_rules(s, SCHEMA)[0])


def test_question_problems_are_caught():
    q = copy.deepcopy(QUESTIONS)
    del q['clause_phrases']['R01-MSE-ATT-75']
    assert 'E-DATA-018' in codes(validate_questions(q, SPEC))
    q = copy.deepcopy(QUESTIONS)
    q['groups'][0]['variants'][0]['text'] += ' {bogus}'
    q['groups'][0]['variants'].append({'text': q['groups'][0]['variants'][1]['text']})
    assert 'E-DATA-017' in codes(validate_questions(q, SPEC))


def test_questions_duplicate_of_test_json_is_rejected():
    import tempfile, shutil
    with tempfile.TemporaryDirectory() as d:
        for n in ('rules.yml', 'rules.compiled.yml', 'record_schema.json', 'test.json', 'test_extra.json'):
            shutil.copy(ROOT / 'spec' / n, d)
        shutil.copy(ROOT / 'spec' / 'test.json', f'{d}/questions.json')
        assert 'E-DATA-DUP' in codes(run_all(d)[0])


def test_golden_with_unknown_field_is_caught():
    g = copy.deepcopy(GOLD)
    g[0]['record']['course_record']['mystery'] = 1
    assert 'E-INCONS-GOLDEN-FIELD' in codes(validate_tests(g, EXTRA, SPEC, SCHEMA)[0])
```

**S3. Validate the shipped spec and prove the gates work.**
```bash
python scripts/validate_spec.py --allow-draft        # SPEC OK, a DRAFT MODE banner and every FLAG line
python scripts/validate_spec.py --require-verified   # MUST FAIL with E-GATE-VERIFY (proves the gate)
pytest -q tests/test_spec.py                          # 9 passed
```
Paste the FLAG lines into your phase report. The validator checks: every `rules.yml` clause is either compiled or listed under `not_compiled`; every compiled number appears in that clause's `rules.yml` entry (or in a clause named by `numbers_from`); every field is in the registry and the registry matches `record_schema.json`; every clause is in a topic; questions cover every clause; every golden record path is a known field; `questions.json` is not a copy of `test.json`.

**S4. Review with the user.** Show `spec/COMPILATION_REPORT.md`. The user signs off *that table*, row by row. Never sign for them. Ask:
- `VERIFIED by <name> on <YYYY-MM-DD>`: only then set `verified: true`, `verified_by`, `verified_on` in `rules.compiled.yml` (the only edit you may make to that file in this step). Or `RUN ON DRAFT`: leave `verified: false` and record `agent_state.py decide MODE draft`.
- `QUESTIONS ACCEPTED`, or the real `questions.json` (then replace the draft, re-run the validator, and fix any `E-DATA-*`). Record `agent_state.py decide QUESTIONS accepted|user_file`.

**S5. If the user answers the flags in a way that changes the compiled rules**, edit `rules.compiled.yml` using the reference below, re-run the validator and the golden cross-check (Phase 03), and say which downstream phases become stale:
- F-04 "extend the schema": the user gives the new schema; update `fields[..].source` from `rule_fields` to `schema` and the paths if they move. Never edit `record_schema.json` yourself: ask the user to.
- F-06 the 70/30 list: add it as a programme group and replace R19's `blocked` and scope with real conditions.
- F-10 a decision table: compile R10 as a new clause (kind `route`) plus its own topic, with golden-style extra cases the user signs.
- F-14 real id/course/semester formats: update `questions.json surface_forms` and `Fill` in `build_dataset.py` (Phase 04).
- D3 `missing_first`: change `meta.precedence_failure_vs_missing`.

**S6. Compile reference (use when editing `rules.compiled.yml`).**

| Element | Meaning |
|---|---|
| `scope: [cond]` | who the clause applies to. A known mismatch gives `NOT_APPLICABLE`; a missing scope field gives `INSUFFICIENT_RECORD` |
| `trigger: [cond]` | route clauses: if a trigger is known false the verdict is `NOT_ELIGIBLE` ("route not available") |
| `checks: [cond]` | all must hold. Any known failure gives `NOT_ELIGIBLE`; otherwise any missing field gives `INSUFFICIENT_RECORD` (D3 `failure_first`) |
| `pass_verdict: REFER_TO_AUTHORITY` + `authority` | the clause leaves the decision to an authority |
| `blocked: {key, reason}` | clause cannot be evaluated until a resource exists; returns `INSUFFICIENT_RECORD` needing `key` |
| `see_also` | an extra pointer appended to failing explanations |
| `numbers_from: [clause ids]` | thresholds that are defined in another clause |
| cond | `{f: dotted.path, op: ">="\|"<="\|"<"\|">"\|"=="\|"in"\|"not_in"\|"all>=", v: value}`; `v` may be `{map_from: path, cases: {A: 1, B: 2}}` or `{cmp_from: path, op, pivot, then, else}` |
| topic | `clauses`, `combine: all\|any`, `needs_course`, `phrases.ELIGIBLE/NOT_ELIGIBLE` |

Unsupported shapes (OR logic inside one clause, conditions on several rows, time windows, per-student exceptions, rules whose meaning needs a field the record store lacks): do NOT improvise. Raise `E-SUIT-001` with the clause text, why the DSL cannot express it, and the options: the user simplifies it, approves a scoped DSL extension you propose in writing, or it stays policy-only.

**S7. Final validation and completion.**
```bash
python scripts/validate_spec.py --require-verified    # or --allow-draft after RUN ON DRAFT
python scripts/agent_state.py complete 01
```

## 4. Tests
`pytest -q tests/test_spec.py`: shipped spec valid with the expected flags; the verification gate blocks an unverified file; a threshold not in the source text is caught; an uncovered `rules.yml` clause is caught; a clause in no topic and an unknown field are caught; a schema/source mismatch is caught; missing phrases and duplicate variants are caught; `questions.json` equal to `test.json` is rejected; a golden record with an unknown field is caught.

## 5. Checkpoints

| ID | Command | PASS when |
|---|---|---|
| CP-01-1 | `pytest -q tests/test_spec.py` | 9 passed |
| CP-01-2 | `python scripts/validate_spec.py --require-verified` (or `--allow-draft` in draft mode) | `SPEC OK`, exit 0 |
| CP-01-3 | `python scripts/validate_spec.py --require-verified` on the unverified shipped file | exit 1 with `E-GATE-VERIFY` |
| CP-01-4 | the user's message | contains `VERIFIED by <name> on <date>` or `RUN ON DRAFT`, and `QUESTIONS ACCEPTED` or a real file |
| CP-01-5 | your phase report | every FLAG line pasted |

## 6. Errors

| Code | Condition | Action |
|---|---|---|
| `E-INCONS-NUMBER` | a compiled number is not in the clause's source entry | show both, ask which is right |
| `E-INCONS-COVERAGE`, `E-INCONS-FIELD`, `E-INCONS-SCHEMA`, `E-INCONS-GOLDEN-FIELD`, `E-DATA-*` | validator output | print the lines, STOP |
| `E-DATA-DUP` | `questions.json` equals `test.json` | tell the user; use the draft only if they accept it |
| `E-GATE-VERIFY` | not verified and not draft mode | ask for the sentence |
| `E-SUIT-001` | unsupported rule shape | see S6 |

## 7. Exit
Phase report. If the user later edits `rules.yml`, the compiled rules may be wrong: re-run this phase.
