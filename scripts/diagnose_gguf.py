#!/usr/bin/env python3
"""E0.2: GGUF parity diagnosis across 4 decoding/quantization settings on 60 val rows.
Writes reports/parity_diagnosis.json and prints a summary table."""
import argparse
import gc
import json
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig import prompts as P
from elig.runtime import MAX_NEW_TOKENS

SCHEMAS = {
    P.SYS_EXTRACT: P.EXTRACT_SCHEMA,
    P.SYS_DECIDE: P.DECIDE_SCHEMA,
    P.SYS_AGGREGATE: P.AGGREGATE_SCHEMA,
    P.SYS_POLICY: P.POLICY_SCHEMA,
}


def _parse_json_lenient(raw: str):
    try:
        d = json.loads(raw)
        return d if isinstance(d, dict) else None
    except (TypeError, ValueError):
        pass
    if isinstance(raw, str) and '{' in raw and '}' in raw:
        try:
            d = json.loads(raw[raw.find('{'):raw.rfind('}') + 1])
            return d if isinstance(d, dict) else None
        except (TypeError, ValueError):
            pass
    return None


def _key_fields_ok(task: str, got: dict, exp: dict) -> bool:
    if task == 'TASK=EXTRACT':
        return (
            all(got.get(k) == exp.get(k) for k in ('intent', 'student_id', 'course', 'semester', 'topic'))
            and set(got.get('clause_ids') or []) == set(exp.get('clause_ids') or [])
            and (got.get('reply') is not None) == (exp.get('reply') is not None)
        )
    if task == 'TASK=DECIDE':
        return (
            got.get('verdict') == exp.get('verdict')
            and got.get('clause') == exp.get('clause')
            and set(got.get('missing') or []) == set(exp.get('missing') or [])
        )
    if task == 'TASK=AGGREGATE':
        return (
            got.get('verdict') == exp.get('verdict')
            and set(got.get('clauses') or []) == set(exp.get('clauses') or [])
            and set(got.get('missing') or []) == set(exp.get('missing') or [])
        )
    if task == 'TASK=POLICY':
        return set(got.get('clauses') or []) == set(exp.get('clauses') or [])
    return False


def eval_setting(llm, rows, use_grammar: bool, label: str) -> dict:
    exact_hits = key_hits = bad = 0
    lat = []
    by_task = {}
    print(f'Running setting {label} ({len(rows)} rows, grammar={use_grammar})...', flush=True)
    for idx, r in enumerate(rows, 1):
        sysm, user, gold_raw = (x['content'] for x in r['messages'])
        task = sysm.split('.')[0]
        kwargs = {
            'messages': [{'role': 'system', 'content': sysm}, {'role': 'user', 'content': user}],
            'temperature': 0.0,
            'max_tokens': MAX_NEW_TOKENS,
        }
        if use_grammar:
            kwargs['response_format'] = {'type': 'json_object', 'schema': SCHEMAS[sysm]}
        t0 = time.time()
        resp = llm.create_chat_completion(**kwargs)
        lat.append(time.time() - t0)
        raw = resp['choices'][0]['message']['content']
        got = _parse_json_lenient(raw)
        exp = json.loads(gold_raw)
        if got is None:
            bad += 1
            ex_ok = kf_ok = False
        else:
            ex_ok = got == exp
            kf_ok = _key_fields_ok(task, got, exp)
        exact_hits += ex_ok
        key_hits += kf_ok
        bt = by_task.setdefault(task, {'exact': 0, 'key_fields': 0, 'n': 0})
        bt['exact'] += int(ex_ok)
        bt['key_fields'] += int(kf_ok)
        bt['n'] += 1
        if idx % 15 == 0 or idx == len(rows):
            print(f'  {label}: {idx}/{len(rows)} exact={exact_hits}/{idx} key={key_hits}/{idx} bad={bad}', flush=True)
    return {
        'n': len(rows),
        'exact_rate': round(exact_hits / len(rows), 4),
        'key_fields_rate': round(key_hits / len(rows), 4),
        'invalid_json': bad,
        'latency_mean_s': round(statistics.mean(lat), 3),
        'latency_max_s': round(max(lat), 3),
        'by_task': {
            t: {
                'n': v['n'],
                'exact_rate': round(v['exact'] / v['n'], 4),
                'key_fields_rate': round(v['key_fields'] / v['n'], 4),
            }
            for t, v in sorted(by_task.items())
        },
    }


def main():
    from llama_cpp import Llama

    ap = argparse.ArgumentParser()
    ap.add_argument('--gguf', default='models/gguf/eligibility-slm.Q4_K_M.gguf')
    ap.add_argument('--gguf-q8', default='models/downloads/gguf_q8/Qwen2.5-1.5B-Instruct.Q8_0.gguf')
    ap.add_argument('--n', type=int, default=60)
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--n-ctx', type=int, default=4096)
    ap.add_argument('--out', default='reports/parity_diagnosis.json')
    a = ap.parse_args()

    rows = [json.loads(l) for l in open(ROOT / 'data' / 'val.jsonl', encoding='utf-8')]
    random.Random(a.seed).shuffle(rows)
    rows = rows[:a.n]

    results = {}
    llm = Llama(model_path=a.gguf, n_ctx=a.n_ctx, verbose=False)
    results['a_q4_default'] = eval_setting(llm, rows, use_grammar=True, label='a_q4_default')
    results['c_q4_no_grammar'] = eval_setting(llm, rows, use_grammar=False, label='c_q4_no_grammar')
    del llm
    gc.collect()

    llm_chatml = Llama(model_path=a.gguf, n_ctx=a.n_ctx, chat_format='chatml', verbose=False)
    results['b_q4_chatml'] = eval_setting(llm_chatml, rows, use_grammar=True, label='b_q4_chatml')
    del llm_chatml
    gc.collect()

    llm_q8 = Llama(model_path=a.gguf_q8, n_ctx=a.n_ctx, verbose=False)
    results['d_q8_default'] = eval_setting(llm_q8, rows, use_grammar=True, label='d_q8_default')
    del llm_q8
    gc.collect()

    rep = {'n': len(rows), 'seed': a.seed, 'q4_gguf': a.gguf, 'q8_gguf': a.gguf_q8, 'settings': results}
    out = ROOT / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=2), encoding='utf-8')
    print(f'Wrote {out}')


if __name__ == '__main__':
    main()
