#!/usr/bin/env python3
"""Phase 09: assemble reports/final_release.json from what was actually produced. Missing evidence is written as NOT RUN (NN-11)."""
import glob
import hashlib
import json
import platform
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'src') not in sys.path:
    sys.path.insert(0, str(ROOT / 'src'))
from elig.common import load_spec


def _load(p: Path):
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except (FileNotFoundError, ValueError):
        return 'NOT RUN'


def main(root=None):
    base = Path(root) if root is not None else ROOT
    st = _load(base / '.agent' / 'state.json')
    ev = _load(base / 'reports' / 'eval_golden.json')
    sm = _load(base / 'reports' / 'runtime_smoke.json')
    rt = _load(base / 'reports' / 'redteam.json')
    gg = _load(base / 'reports' / 'gguf_smoke.json')
    spec = load_spec(base / 'spec')
    ggufs = sorted(glob.glob(str(base / 'models' / 'gguf' / '*.gguf')))
    rep = {
        'generated': time.strftime('%Y-%m-%d %H:%M:%S'),
        'python': platform.python_version(),
        'template_mode': spec['meta'].get('verified') is not True,
        'rules_verified_by': spec['meta'].get('verified_by'),
        'rules_verified_on': spec['meta'].get('verified_on'),
        'phases': {n: p['status'] for n, p in st['phases'].items()} if st != 'NOT RUN' else 'NOT RUN',
        'decisions': st.get('decisions') if st != 'NOT RUN' else 'NOT RUN',
        'overrides': st.get('overrides', []) if st != 'NOT RUN' else 'NOT RUN',
        'shipped_gguf': [{'file': f, 'sha256': hashlib.sha256(Path(f).read_bytes()).hexdigest()} for f in ggufs] or 'NOT RUN',
        'eval_golden': ({k: ev[k] for k in ('backend', 'model_file', 'sections', 'gate_checks', 'passed', 'gates_confirmed_by_human', 'failures')} if ev != 'NOT RUN' else 'NOT RUN'),
        'runtime_smoke': ({'backend': sm['backend'], 'offline_enforced': sm['offline_enforced'], 'all_ok': sm['all_ok']} if sm != 'NOT RUN' else 'NOT RUN'),
        'redteam_failures': rt['failures'] if rt != 'NOT RUN' else 'NOT RUN',
        'gguf_smoke': ({k: gg[k] for k in ('json_equal_rate', 'invalid_json', 'latency_mean_s', 'latency_max_s')} if gg != 'NOT RUN' else 'NOT RUN'),
    }
    (base / 'reports').mkdir(exist_ok=True)
    (base / 'reports' / 'final_release.json').write_text(json.dumps(rep, indent=2), encoding='utf-8')
    return rep


if __name__ == '__main__':
    print(json.dumps(main(), indent=2))
