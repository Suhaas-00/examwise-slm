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
