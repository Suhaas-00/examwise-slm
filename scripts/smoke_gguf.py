#!/usr/bin/env python3
"""Phase 06: load the exported GGUF locally and compare outputs with val labels (JSON equality).
UNTESTED against a real GGUF in this kit (no llama-cpp in the authoring sandbox)."""
import argparse, hashlib, json, random, statistics, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig import prompts as P
from elig.runtime import LlamaCppModel

SCHEMAS = {P.SYS_EXTRACT: P.EXTRACT_SCHEMA, P.SYS_DECIDE: P.DECIDE_SCHEMA, P.SYS_AGGREGATE: P.AGGREGATE_SCHEMA, P.SYS_POLICY: P.POLICY_SCHEMA}
ap = argparse.ArgumentParser(); ap.add_argument('--gguf', required=True); ap.add_argument('--n', type=int, default=60)
ap.add_argument('--n-ctx', type=int, default=4096); ap.add_argument('--out', default='reports/gguf_smoke.json'); a = ap.parse_args()
rows = [json.loads(l) for l in open(ROOT / 'data' / 'val.jsonl', encoding='utf-8')]
random.Random(7).shuffle(rows); rows = rows[:a.n]
m = LlamaCppModel(a.gguf, n_ctx=a.n_ctx); hits = bad = 0; lat = []; by = {}
for r in rows:
    sysm, user, gold = (x['content'] for x in r['messages'])
    t = time.time(); raw = m.generate(sysm, user, SCHEMAS[sysm]); lat.append(time.time() - t)
    try:
        ok = json.loads(raw) == json.loads(gold)
    except ValueError:
        ok = False; bad += 1
    hits += ok; by.setdefault(sysm.split('.')[0], []).append(ok)
sha = hashlib.sha256(Path(a.gguf).read_bytes()).hexdigest()
rep = {'gguf': a.gguf, 'gguf_sha256': sha, 'n': len(rows), 'json_equal_rate': hits / len(rows), 'invalid_json': bad,
       'by_task': {k: sum(v) / len(v) for k, v in by.items()}, 'latency_mean_s': round(statistics.mean(lat), 3), 'latency_max_s': round(max(lat), 3)}
tr = ROOT / 'reports' / 'train_report.json'
if tr.exists():
    t = json.load(open(tr)); rep['notebook_val_exact_match_first100'] = t.get('val_exact_match_first100')
    rep['sha_in_train_report'] = sha in set((t.get('gguf_sha256') or {}).values())
    gap = (t.get('val_exact_match_first100') or 0) - rep['json_equal_rate']
    rep['template_parity_suspect'] = gap > 0.10  # PROPOSED tolerance; see PHASE_06
Path(a.out).parent.mkdir(exist_ok=True); json.dump(rep, open(a.out, 'w'), indent=2); print(json.dumps(rep, indent=2))
sys.exit(0 if bad == 0 and not rep.get('template_parity_suspect') and rep.get('sha_in_train_report', True) else 1)
