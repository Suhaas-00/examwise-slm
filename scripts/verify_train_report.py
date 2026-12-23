#!/usr/bin/env python3
"""Phase 05: verify reports/train_report.json (returned by the user from Colab) against local data and downloaded GGUF files."""
import glob, hashlib, json, math, sys
from pathlib import Path

sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
errs = []
try:
    rep = json.load(open('reports/train_report.json')); man = json.load(open('data/dataset_manifest.json'))
except FileNotFoundError as e:
    print('E-RES-MISSING:', e); sys.exit(1)
for n in ('train.jsonl', 'val.jsonl'):
    if rep.get('dataset_sha256', {}).get(n) != man['sha256'][n]:
        errs.append(f'E-STATE-STALE: training used a different {n} than data/dataset_manifest.json')
loss = rep.get('final_train_loss')
if not isinstance(loss, (int, float)) or not math.isfinite(loss):
    errs.append(f'E-ENV-COLAB: final_train_loss is not a finite number: {loss}')
for k in ('versions', 'gpu', 'val_exact_match_first100', 'train_runtime_s', 'base_model', 'epochs'):
    if rep.get(k) is None:
        errs.append(f'E-DATA-REPORT: train_report.json lacks {k}')
files = glob.glob('models/downloads/**/*.gguf', recursive=True)
if not files:
    errs.append('E-RES-MISSING: no .gguf under models/downloads/')
reported = set((rep.get('gguf_sha256') or {}).values())
for f in files:
    if sha(f) not in reported:
        errs.append(f'E-STATE-STALE: {f} sha256 is not listed in train_report.json (corrupt or wrong file)')
print('\n'.join(errs) if errs else 'TRAIN REPORT OK')
print(json.dumps({k: rep.get(k) for k in ('base_model', 'epochs', 'final_train_loss', 'val_exact_match_first100', 'train_runtime_s', 'gpu')}, indent=2))
sys.exit(1 if errs else 0)
