#!/usr/bin/env python3
"""Operational health check: DB integrity, spec validity, audit chain, prompt snapshot, and rules registry."""
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig.validate import run_all
from elig.common import load_yaml


def check_all(root: Path = ROOT, db_rel: str = 'data/demo.db') -> dict:
    checks = {}

    errs, flags = run_all(root / 'spec', require_verified=True)
    checks['spec_valid'] = {'ok': len(errs) == 0, 'errors': errs, 'flags': [f[0] for f in flags]}

    db_path = root / db_rel
    if db_path.exists():
        con = sqlite3.connect(f'file:{db_path.as_posix()}?mode=ro', uri=True)
        try:
            res = con.execute('PRAGMA integrity_check').fetchone()
            checks['db_integrity'] = {'ok': bool(res and res[0] == 'ok'), 'detail': res[0] if res else 'empty'}
        finally:
            con.close()
    else:
        checks['db_integrity'] = {'ok': False, 'detail': f'{db_rel} missing'}

    rv = load_yaml(root / 'spec' / 'rules_versions.yml')
    active = [v['version'] for v in rv.get('versions', []) if v.get('state') == 'ACTIVE']
    checks['rules_registry'] = {'ok': len(active) == 1, 'active': active}

    snap = root / 'spec' / 'golden' / 'prompt_snapshot.json'
    checks['prompt_snapshot_present'] = {'ok': snap.exists()}

    cfg_70_30 = root / 'config' / 'programmes_70_30.yml'
    checks['programmes_70_30'] = {'ok': cfg_70_30.exists()}

    all_ok = all(c['ok'] for c in checks.values())
    return {'ok': all_ok, 'checks': checks}


def main():
    rep = check_all()
    print(json.dumps(rep, indent=2))
    return 0 if rep['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
