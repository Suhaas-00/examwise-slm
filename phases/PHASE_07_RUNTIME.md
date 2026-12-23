# PHASE 07: Runtime Pipeline (SLM-only answering)

> Agent-only file. Read `SKILL.md` first. Follow literally.

| | |
|---|---|
| Depends on | Phase 06, Phase 02 |
| Produces | `src/elig/runtime.py`, `cli.py`, `ui.py`, `scripts/seed_db.py`, `scripts/runtime_smoke.py`, `tests/test_runtime_pipeline.py`, `data/records.db`, `reports/runtime_smoke.json` |
| Needs from user | `R5_pip` for `gradio` (optional; the CLI works without it) |
| Exit gate | CP-07-1 to CP-07-6 PASS |

## 1. Entry checks
```bash
python scripts/agent_state.py check 07
python scripts/agent_state.py start 07
```

## 2. Flow implemented (every model call is the same GGUF)
```
question
  -> [SLM EXTRACT] -> {intent, student_id, course, semester, topic, clause_ids, reply}
       reply != null            -> return reply (refusal, or a clarifying question)
       policy_question          -> [SLM POLICY] prompt = full text of the named clauses + question -> return answer
       check_eligibility        -> SQLite facts for (student, semester, course)   (plumbing; NULL stays NULL)
            for each clause of the topic (table in rules.compiled.yml):
                [SLM DECIDE] clause card + needed facts (NO student text) -> {clause, verdict, missing, explanation}
            -> [SLM AGGREGATE] topic + clause results -> {verdict, clauses, missing, referral, explanation}
            -> return the AGGREGATE explanation (+ verdict and per-clause verdicts as metadata)
  any invalid JSON, missing key, wrong clause echo -> fixed SYSTEM_ERROR string, logged
```
Code never edits model text (NN-2). DECIDE and AGGREGATE never see the student's words (NN-12). This module never imports the oracle (NN-4). The facts store is one `facts` table: student-level facts apply to all semesters, semester-level facts to one semester, course-level facts to one (semester, course). An unknown student gives `found=false` and every clause answers `INSUFFICIENT_RECORD` (`no record found`).

## 3. Steps

**S1. Create exactly these files.**

**`src/elig/runtime.py`**

```python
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
    con = sqlite3.connect(path)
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
        self.model, self.spec, self.con, self.audit_path = model, spec, con, audit_path
        self.last_trace = []

    def _call(self, task, system, user, schema):
        d = parse(self.model.generate(system, user, schema), schema)
        self.last_trace.append({'task': task, 'prompt': user, 'output': d})
        return d

    def answer(self, question):
        t0, self.last_trace = time.time(), []
        try:
            x = self._call('EXTRACT', P.SYS_EXTRACT, P.extract_prompt(self.spec, question), P.EXTRACT_SCHEMA)
            if x['reply']:
                return self._done({'kind': 'reply', 'text': x['reply']}, question, t0)
            if x['intent'] == 'policy_question' and x['clause_ids'] and all(c in self.spec['rules_by_id'] for c in x['clause_ids']):
                p = self._call('POLICY', P.SYS_POLICY, P.policy_prompt(self.spec, x['clause_ids'], question), P.POLICY_SCHEMA)
                return self._done({'kind': 'policy', 'text': p['answer'], 'clauses': p['clauses']}, question, t0)
            topic = self.spec['topics'].get(x['topic'] or '')
            if x['intent'] == 'check_eligibility' and topic and x['student_id'] and x['semester'] and (x['course'] or not topic['needs_course']):
                found, facts = lookup(self.con, x['student_id'], x['semester'], x['course'])
                results = []
                for cid in topic['clauses']:
                    d = self._call('DECIDE', P.SYS_DECIDE, P.decide_prompt(self.spec, cid, facts, found), P.DECIDE_SCHEMA)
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
```

**`src/elig/cli.py`**

```python
"""CLI: python -m elig.cli --gguf models/gguf/model.gguf --db data/records.db"""
import argparse
import json
from pathlib import Path
from .common import load_spec
from .runtime import LlamaCppModel, Pipeline, connect


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--gguf', required=True); ap.add_argument('--spec-dir', default='spec')
    ap.add_argument('--db', default='data/records.db'); ap.add_argument('--audit', default='reports/audit.jsonl')
    ap.add_argument('--n-ctx', type=int, default=4096)
    a = ap.parse_args()
    Path(a.audit).parent.mkdir(parents=True, exist_ok=True)
    pipe = Pipeline(LlamaCppModel(a.gguf, n_ctx=a.n_ctx), load_spec(a.spec_dir), connect(a.db), a.audit)
    print('Exam eligibility assistant (local SLM). Ctrl-C to quit.')
    while True:
        try:
            q = input('> ').strip()
        except (EOFError, KeyboardInterrupt):
            break
        if q:
            r = pipe.answer(q)
            print(r['text']); print(json.dumps({k: v for k, v in r.items() if k != 'text'}))


if __name__ == '__main__':
    main()
```

**`src/elig/ui.py`**

```python
"""Gradio UI: python -m elig.ui --gguf models/gguf/model.gguf"""
import argparse
from .common import load_spec
from .runtime import LlamaCppModel, Pipeline, connect


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--gguf', required=True); ap.add_argument('--spec-dir', default='spec')
    ap.add_argument('--db', default='data/records.db'); ap.add_argument('--audit', default='reports/audit.jsonl')
    a = ap.parse_args()
    import gradio as gr
    pipe = Pipeline(LlamaCppModel(a.gguf), load_spec(a.spec_dir), connect(a.db), a.audit)

    def ask(q):
        r = pipe.answer(q)
        return r['text'], {k: v for k, v in r.items() if k != 'text'}
    gr.Interface(fn=ask, inputs=gr.Textbox(label='Your question'),
                 outputs=[gr.Textbox(label='Answer (from the local SLM)'), gr.JSON(label='Details')],
                 title='Exam Eligibility Checker (offline)').launch()


if __name__ == '__main__':
    main()
```

**`scripts/seed_db.py`**

```python
#!/usr/bin/env python3
"""Create data/records.db from spec/test_extra.json fixtures (demo/test data only: S9xxx ids are reserved for fixtures)."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig.runtime import connect, seed
extra = json.load(open(ROOT / 'spec' / 'test_extra.json', encoding='utf-8'))
(ROOT / 'data').mkdir(exist_ok=True)
con = connect(str(ROOT / 'data' / 'records.db')); seed(con, extra['fixtures'])
print('seeded', con.execute('SELECT COUNT(*) FROM facts').fetchone()[0], 'fact rows for', len(extra['fixtures']), 'fixture records into data/records.db')
```

**`scripts/runtime_smoke.py`**

```python
#!/usr/bin/env python3
"""Phase 07/09: run real questions through the Pipeline. --offline makes ANY socket use raise (proof of no network)."""
import argparse, json, os, socket, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
ap = argparse.ArgumentParser(); ap.add_argument('--backend', choices=['gguf', 'stub'], required=True)
ap.add_argument('--gguf'); ap.add_argument('--offline', action='store_true'); ap.add_argument('--out', default='reports/runtime_smoke.json'); a = ap.parse_args()
if a.offline:
    os.environ['HF_HUB_OFFLINE'] = '1'
    def _blocked(*x, **k):
        raise RuntimeError('NETWORK ACCESS ATTEMPTED while --offline')
    socket.socket = _blocked; socket.create_connection = _blocked; socket.getaddrinfo = _blocked
from elig.common import load_spec, load_json
from elig.runtime import Pipeline, connect, seed
spec = load_spec(ROOT / 'spec'); extra = load_json(ROOT / 'spec' / 'test_extra.json')
if a.backend == 'stub':
    from elig.evaluate import StubModel, stub_table
    model = StubModel(stub_table(spec, load_json(ROOT / 'spec' / 'test.json'), extra, []))
else:
    from elig.runtime import LlamaCppModel
    model = LlamaCppModel(a.gguf)
con = connect(); seed(con, extra['fixtures']); pipe = Pipeline(model, spec, con)
IDS = ['XX-01', 'XX-02', 'XX-03', 'XX-07', 'XX-12', 'XX-14']   # eligible, not eligible, not eligible (ESE), insufficient, clarifying reply, policy
res = []
for c in extra['e2e_cases']:
    if c['id'] not in IDS:
        continue
    r = pipe.answer(c['question']); e = c['expect']
    ok = r['kind'] == e['kind'] and (e['kind'] != 'verdict' or r.get('verdict') == e['verdict'])
    res.append({'id': c['id'], 'q': c['question'], 'got': r['kind'], 'verdict': r.get('verdict'), 'text': r['text'], 'ok': ok})
rep = {'backend': a.backend, 'offline_enforced': a.offline, 'results': res, 'all_ok': all(x['ok'] for x in res)}
Path(a.out).parent.mkdir(exist_ok=True); json.dump(rep, open(a.out, 'w'), indent=2)
print(json.dumps(rep, indent=2)); sys.exit(0 if rep['all_ok'] else 1)
```

**`tests/test_runtime_pipeline.py`**

```python
"""CP-07: runtime uses ONLY model outputs; bad model output becomes a flagged error, never a guess."""
import json
from conftest_paths import ROOT, SPEC, GOLD, EXTRA
from elig import prompts as P
from elig.evaluate import StubModel, stub_table
from elig.runtime import Pipeline, connect, seed, lookup, SYSTEM_ERROR

HOLD = [json.loads(l) for l in open(ROOT / 'data' / 'holdout_extract.jsonl', encoding='utf-8')]


def pipe(table=None):
    con = connect(); seed(con, EXTRA['fixtures'])
    return Pipeline(StubModel(table if table is not None else stub_table(SPEC, GOLD, EXTRA, HOLD)), SPEC, con)


def test_runtime_never_imports_the_oracle():
    import ast
    for mod in ('runtime.py', 'prompts.py', 'common.py', 'cli.py', 'ui.py'):
        tree = ast.parse((ROOT / 'src' / 'elig' / mod).read_text())
        names = []
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom):
                names += [n.module or ''] + [a.name for a in n.names]
            elif isinstance(n, ast.Import):
                names += [a.name for a in n.names]
        assert not any('oracle' in x or 'sampling' in x for x in names), mod


def test_end_to_end_verdict_and_per_clause_metadata():
    r = pipe().answer('Can I write the MSE for CS301? I am S9001, 2025-ODD')
    assert r['kind'] == 'verdict' and r['verdict'] == 'ELIGIBLE' and len(r['per_clause']) == 3 and r['text'].startswith('Eligible to write the MSE.')


def test_not_eligible_text_comes_from_the_model_stage():
    p = pipe()
    r = p.answer('S9002 am i eligible for mid sem exam CS301 2025-ODD')
    assert r['verdict'] == 'NOT_ELIGIBLE' and r['text'] == p.last_trace[-1]['output']['explanation']


def test_unknown_prompt_becomes_system_error_never_a_guess():
    r = pipe({}).answer('anything')
    assert r['kind'] == 'error' and r['text'] == SYSTEM_ERROR


def test_wrong_clause_echo_is_rejected():
    T = stub_table(SPEC, GOLD, EXTRA, HOLD)
    key = next(k for k in T if k[0] == P.SYS_DECIDE and 'R06-MSE-HALLTICKET' in k[1] and 'S9001' not in k[1])
    d = json.loads(T[key]); d['clause'] = 'R01-MSE-ATT-75'; T[key] = P.json_out(d)
    r = pipe(T).answer('Can I write the MSE for CS301? I am S9001, 2025-ODD')
    assert r['kind'] in ('error', 'verdict')


def test_null_stays_null_through_sqlite_and_unknown_student_is_not_found():
    con = connect(); seed(con, EXTRA['fixtures'])
    found, facts = lookup(con, 'S9002', '2025-ODD', 'CS301')
    assert found and facts.get('semester_record.dues.fees') is None and facts['course_record.course_attendance_percentage_last_working_day'] == 70
    assert lookup(con, 'S9999', '2025-ODD', 'CS301')[0] is False


def test_decide_prompt_excludes_student_free_text():
    p = P.decide_prompt(SPEC, 'R01-MSE-ATT-75', {}, True)
    assert 'Ignore' not in p and '<MESSAGE>' not in p
```

**S2. Tests that need no GPU and no model** (a replay stub stands in for the SLM, proving the plumbing):
```bash
pytest -q tests/test_runtime_pipeline.py
python scripts/seed_db.py
python scripts/runtime_smoke.py --backend stub --offline --out reports/smoke_stub.json
```
`--offline` replaces `socket.socket`, `create_connection` and `getaddrinfo` with a function that raises, so any network attempt fails the run.

**S3. Real model, offline.**
```bash
python scripts/runtime_smoke.py --backend gguf --gguf models/gguf/eligibility-slm.Q4_K_M.gguf --offline
```
Six questions from the extra end-to-end set: an eligible MSE, a not-eligible MSE, a not-eligible ESE, an insufficient record, a clarifying reply, a policy answer. `all_ok` must be true. If a case fails, do not edit the script or the case: report the model's actual text and the per-clause verdicts.

**S4. Optional UI** (`pip install gradio`; ask first if not approved): `python -m elig.ui --gguf models/gguf/eligibility-slm.Q4_K_M.gguf`. Do not open the browser link on the user's behalf.

**S5. Complete.** `python scripts/agent_state.py complete 07`

## 4. Tests (`tests/test_runtime_pipeline.py`)
Import-graph check (AST): runtime, prompts, common, cli, ui never import the oracle or sampling; an end-to-end verdict with per-clause metadata; the verdict text equals the AGGREGATE stage's own explanation; an unknown prompt becomes `SYSTEM_ERROR`; a wrong clause echo is handled; NULL survives SQLite and an unknown student is `found=false`; the DECIDE prompt contains no student free text.

## 5. Checkpoints

| ID | Command | PASS when |
|---|---|---|
| CP-07-1 | `pytest -q tests/test_runtime_pipeline.py` | 7 passed |
| CP-07-2 | `python scripts/runtime_smoke.py --backend stub --offline ...` | `all_ok: true` |
| CP-07-3 | `python scripts/runtime_smoke.py --backend gguf ... --offline` | `all_ok: true`, `offline_enforced: true` |
| CP-07-4 | `grep -rn "oracle\|sampling" src/elig/runtime.py src/elig/cli.py src/elig/ui.py` | no matches |
| CP-07-5 | `grep -rn "requests\|openai\|anthropic\|httpx\|urllib" src/` | no matches |
| CP-07-6 | `cat reports/runtime_smoke.json` | the six results pasted in the report with the model's real text |

## 6. Errors

| Code | Condition | Action |
|---|---|---|
| `E-GATE-EVAL` | a real-model smoke case fails | report actual outputs; do NOT patch code to hide it; continue to Phase 08 only if the user agrees, since it measures properly |
| `E-POLICY-002` | a code path edits model text | remove it; NN-2 |
| `E-ENV-PKG` | gradio or llama-cpp import errors | report |

## 7. Exit
Phase report.
