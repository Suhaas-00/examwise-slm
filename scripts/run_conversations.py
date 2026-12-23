#!/usr/bin/env python3
"""E2.7 / CP-E2-5: Run spec/golden/conversations.yml against real GGUF or stub and write reports/conversations_report.json."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'src') not in sys.path:
    sys.path.insert(0, str(ROOT / 'src'))
from elig.common import load_spec
from elig.orchestrator import Orchestrator
from elig.session import SessionStore
from elig.store.sqlite_store import SqliteFactStore


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--gguf', required=True)
    ap.add_argument('--db', default='data/demo.db')
    ap.add_argument('--n-ctx', type=int, default=4096)
    ap.add_argument('--out', default='reports/conversations_report.json')
    a = ap.parse_args()

    from elig.runtime import LlamaCppModel
    spec = load_spec(ROOT / 'spec')
    model = LlamaCppModel(a.gguf, n_ctx=a.n_ctx)
    model_sha = hashlib.sha256(Path(a.gguf).read_bytes()).hexdigest()
    store = SqliteFactStore(a.db, data_kind='SYNTHETIC_DEMO', data_mode='demo')
    sessions = SessionStore()
    orch = Orchestrator(model, spec, store, sessions, model_sha256=model_sha, rules_version='v1', advisory_status='advisory')

    cases = yaml.safe_load((ROOT / 'spec' / 'golden' / 'conversations.yml').read_text(encoding='utf-8'))['cases']
    results = []
    for c in cases:
        if 'M' not in c.get('kind', ''):
            continue
        sess = sessions.create(c['session']['student_id'], 'SYNTHETIC_DEMO', c['session']['semester'])
        sess.slots.update(c['session'].get('slots') or {})
        res = orch.handle_turn(sess.session_id, c['say'])
        exp = c['expect']
        ok = True
        if 'kind' in exp:
            ok = ok and (res.get('kind') == exp['kind'])
        if 'verdict' in exp:
            ok = ok and (res.get('verdict') == exp['verdict'])
        if 'topic' in exp:
            ok = ok and (res.get('topic') == exp['topic'])
        results.append({'id': c['id'], 'ok': ok, 'got_kind': res.get('kind'), 'got_verdict': res.get('verdict')})

    rep = {
        'benchmark': 'GB-4',
        'model_sha256': model_sha,
        'data_kind': 'SYNTHETIC_DEMO',
        'counts': {'passed': sum(r['ok'] for r in results), 'failed': sum(not r['ok'] for r in results), 'total': len(results)},
        'results': results,
        'status': 'BASELINE_ONLY',
    }
    out = ROOT / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=2), encoding='utf-8')
    print(json.dumps(rep, indent=2))


if __name__ == '__main__':
    main()
