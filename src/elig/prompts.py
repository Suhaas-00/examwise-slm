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


def extract_schema(spec):
    topics = list(spec['topics'].keys()) + [None]
    cids = all_clause_ids(spec)
    return {
        'type': 'object',
        'required': EXTRACT_SCHEMA['required'],
        'properties': {
            **EXTRACT_SCHEMA['properties'],
            'topic': {'enum': topics},
            'clause_ids': {'type': 'array', 'items': {'type': 'string', 'enum': cids}},
        },
    }


def decide_schema(spec, clause_id):
    return {
        'type': 'object',
        'required': DECIDE_SCHEMA['required'],
        'properties': {
            **DECIDE_SCHEMA['properties'],
            'clause': {'type': 'string', 'enum': [clause_id]},
        },
    }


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
    if cl.get('decision_table'):
        for row in cl['decision_table']['rows']:
            cond = ' AND '.join(cond_text(c) for c in row.get('when', [])) or 'DEFAULT'
            lines.append(f"row {row['id']}: IF {cond} THEN {row['verdict']} ({row['explanation']})")
    else:
        lines += [f'check: {cond_text(c)}' for c in cl['checks']]
    if cl.get('pass_verdict'):
        lines.append(f"if met: {cl['pass_verdict']} authority={cl['authority']}")
    if cl.get('see_also'):
        lines.append(f"see_also: {cl['see_also']}")
    lines.append('</CLAUSE>')
    return '\n'.join(lines)


def needed_fields(cl):
    out = []
    conds = list(cl.get('scope', [])) + list(cl.get('trigger', [])) + list(cl.get('checks', []))
    if cl.get('decision_table'):
        for row in cl['decision_table']['rows']:
            conds += list(row.get('when', []))
    for c in conds:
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
