#!/usr/bin/env python3
"""E0.3: Run stage-attributed evaluation (teacher-forced DECIDE and AGGREGATE) and write reports/stage_attribution.json."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig.common import load_spec
from elig.evaluate import run_stage_attribution, StubModel, stub_table
from elig.runtime import LlamaCppModel


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--backend', choices=['gguf', 'stub'], default='gguf')
    ap.add_argument('--gguf', default='models/downloads/gguf_q8/Qwen2.5-1.5B-Instruct.Q8_0.gguf')
    ap.add_argument('--n-ctx', type=int, default=4096)
    ap.add_argument('--out', default='reports/stage_attribution.json')
    a = ap.parse_args()

    spec = load_spec(ROOT / 'spec')
    gold = json.loads((ROOT / 'spec' / 'test.json').read_text(encoding='utf-8'))
    extra = json.loads((ROOT / 'spec' / 'test_extra.json').read_text(encoding='utf-8'))
    if a.backend == 'stub':
        hold = [json.loads(l) for l in open(ROOT / 'data' / 'holdout_extract.jsonl', encoding='utf-8')]
        model = StubModel(stub_table(spec, gold, extra, hold))
        model_sha = 'STUB'
    else:
        model = LlamaCppModel(a.gguf, n_ctx=a.n_ctx)
        model_sha = hashlib.sha256(Path(a.gguf).read_bytes()).hexdigest()

    rep = run_stage_attribution(model, spec, gold, extra)
    rep['model_sha256'] = model_sha
    rep['gguf'] = a.gguf if a.backend == 'gguf' else 'STUB'
    out = ROOT / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=2), encoding='utf-8')
    print(f"Wrote {out}: decide={rep['teacher_forced_decide']['rate']}, aggregate={rep['teacher_forced_aggregate']['rate']}")


if __name__ == '__main__':
    main()
