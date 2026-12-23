"""Runtime: ONLY the fine-tuned SLM produces answers. This module NEVER imports the oracle.
Code here does plumbing only: build prompts, look up facts, iterate the clause list of a topic, validate JSON shape, log."""
import json
import sqlite3
import time
from . import prompts as P
from .common import flatten, fact_level

SYSTEM_ERROR = 'System error: the model returned an unusable response. No answer was produced.'
MAX_NEW_TOKENS = 1536   # longest training answer is a ~2600-character policy answer (~870 tokens by chars/3); a cap below it truncates the JSON


class ModelOutputError(Exception):
    pass


def parse(raw, schema):
    try:
        d = json.loads(raw)
    except (TypeError, ValueError):
        raise ModelOutputError('invalid JSON')
    if not isinstance(d, dict):
        raise ModelOutputError('not a JSON object')
    for k in schema['required']:
        if k not in d:
            raise ModelOutputError('missing key ' + k)
    return d


def connect(path=':memory:'):
    con = sqlite3.connect(path, check_same_thread=False)
    con.execute('CREATE TABLE IF NOT EXISTS facts (student_id TEXT, semester TEXT, course TEXT, path TEXT, value TEXT, '
                'PRIMARY KEY (student_id, semester, course, path))')
    return con


def seed(con, fixtures):
    for fx in fixtures:
        for path, v in flatten(fx['record']).items():
            lv = fact_level(path)
            sem = '' if lv == 'student' else fx['semester']
            course = fx['course'] if (lv == 'course' and fx['course']) else ''
            con.execute('INSERT OR REPLACE INTO facts VALUES (?,?,?,?,?)', (fx['student_id'], sem, course, path, json.dumps(v)))
    con.commit()


def lookup(con, sid, sem, course):
    """-> (found, facts). found = the student has any row. NULL/absent values stay None."""
    if con.execute('SELECT 1 FROM facts WHERE student_id=? LIMIT 1', (sid,)).fetchone() is None:
        return False, {}
    facts = {}
    rows = con.execute('SELECT path, value FROM facts WHERE student_id=? AND (semester=\'\' OR semester=?)', (sid, sem)).fetchall()
    for path, v in rows:
        lv = fact_level(path)
        if lv == 'course':
            continue
        facts[path] = json.loads(v)
    if course:
        for path, v in con.execute('SELECT path, value FROM facts WHERE student_id=? AND semester=? AND course=?', (sid, sem, course)):
            facts[path] = json.loads(v)
    return True, facts


class LlamaCppModel:
    """Local GGUF inference. Needs: pip install llama-cpp-python (CPU build). No network at runtime."""
    def __init__(self, gguf_path, n_ctx=4096, n_threads=None):
        from llama_cpp import Llama
        self.llm = Llama(model_path=gguf_path, n_ctx=n_ctx, n_threads=n_threads, verbose=False)

    def generate(self, system, user, schema):
        r = self.llm.create_chat_completion(
            messages=[{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
            response_format={'type': 'json_object', 'schema': schema}, temperature=0.0, max_tokens=MAX_NEW_TOKENS)
        return r['choices'][0]['message']['content']


class Pipeline:
    def __init__(self, model, spec, con, audit_path=None):
        self.model, self.spec, self.audit_path = model, spec, audit_path
        self.store = con if hasattr(con, 'lookup') else None
        self.con = None if self.store is not None else con
        self.last_trace = []

    def _call(self, task, system, user, schema):
        d = parse(self.model.generate(system, user, schema), schema)
        self.last_trace.append({'task': task, 'prompt': user, 'output': d})
        return d

    def answer(self, question):
        t0, self.last_trace = time.time(), []
        try:
            x = self._call('EXTRACT', P.SYS_EXTRACT, P.extract_prompt(self.spec, question), P.extract_schema(self.spec))
            if x['reply']:
                return self._done({'kind': 'reply', 'text': x['reply']}, question, t0)
            if x['intent'] == 'policy_question' and x['clause_ids'] and all(c in self.spec['rules_by_id'] for c in x['clause_ids']):
                p = self._call('POLICY', P.SYS_POLICY, P.policy_prompt(self.spec, x['clause_ids'], question), P.POLICY_SCHEMA)
                return self._done({'kind': 'policy', 'text': p['answer'], 'clauses': p['clauses']}, question, t0)
            topic = self.spec['topics'].get(x['topic'] or '')
            if x['intent'] == 'check_eligibility' and topic and x['student_id'] and x['semester'] and (x['course'] or not topic['needs_course']):
                if self.store is not None:
                    lk = self.store.lookup(x['student_id'], x['semester'], x['course'])
                    found, facts = lk.found, lk.facts
                else:
                    found, facts = lookup(self.con, x['student_id'], x['semester'], x['course'])
                results = []
                for cid in topic['clauses']:
                    d = self._call('DECIDE', P.SYS_DECIDE, P.decide_prompt(self.spec, cid, facts, found), P.decide_schema(self.spec, cid))
                    if d['clause'] != cid:
                        raise ModelOutputError('clause mismatch')
                    results.append(d)
                a = self._call('AGGREGATE', P.SYS_AGGREGATE, P.aggregate_prompt(self.spec, x['topic'], results), P.AGGREGATE_SCHEMA)
                return self._done({'kind': 'verdict', 'topic': x['topic'], 'verdict': a['verdict'], 'text': a['explanation'],
                                   'clauses': a['clauses'], 'missing': a['missing'], 'referral': a['referral'],
                                   'per_clause': [{k: r[k] for k in ('clause', 'verdict', 'missing')} for r in results]}, question, t0)
            raise ModelOutputError('extraction inconsistent: no reply but required fields missing')
        except ModelOutputError as e:
            return self._done({'kind': 'error', 'text': SYSTEM_ERROR, 'detail': str(e)}, question, t0)

    def _done(self, result, question, t0):
        if self.audit_path:
            with open(self.audit_path, 'a', encoding='utf-8') as f:
                f.write(json.dumps({'ts': time.time(), 'latency_s': round(time.time() - t0, 3), 'question': question,
                                    'trace': self.last_trace, 'result': result}, ensure_ascii=False) + '\n')
        return result
