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
