#!/usr/bin/env python3
"""Phase 08: python scripts/eval_golden.py --backend gguf --gguf models/gguf/eligibility-slm.Q4_K_M.gguf --out reports/eval_golden.json
Exit code 1 if any gate fails. --backend stub is a harness self-test ONLY (never counts as a release evaluation)."""
import argparse, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig.common import load_spec, load_json
from elig.evaluate import run_eval, StubModel, stub_table

ap = argparse.ArgumentParser()
ap.add_argument('--backend', choices=['gguf', 'stub'], required=True)
ap.add_argument('--gguf'); ap.add_argument('--spec-dir', default='spec'); ap.add_argument('--data-dir', default='data')
ap.add_argument('--out', default='reports/eval_golden.json'); ap.add_argument('--n-ctx', type=int, default=4096)
a = ap.parse_args()
spec = load_spec(a.spec_dir); gold = load_json(Path(a.spec_dir) / 'test.json'); extra = load_json(Path(a.spec_dir) / 'test_extra.json')
hold = [json.loads(l) for l in open(Path(a.data_dir) / 'holdout_extract.jsonl', encoding='utf-8')]
if a.backend == 'stub':
    model = StubModel(stub_table(spec, gold, extra, hold))
else:
    from elig.runtime import LlamaCppModel
    model = LlamaCppModel(a.gguf, n_ctx=a.n_ctx)
rep = run_eval(model, spec, gold, extra, hold)
rep['backend'] = a.backend; rep['model_file'] = a.gguf
Path(a.out).parent.mkdir(parents=True, exist_ok=True)
json.dump(rep, open(a.out, 'w'), indent=2)
print(json.dumps({k: rep[k] for k in ('backend', 'sections', 'gate_checks', 'passed', 'gates_confirmed_by_human', 'failures')}, indent=2))
sys.exit(0 if rep['passed'] else 1)
