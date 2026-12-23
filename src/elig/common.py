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
