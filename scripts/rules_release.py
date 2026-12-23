#!/usr/bin/env python3
"""E5: Ordinance rules version registry, activation guards, rollback, date lookup, and clause diff."""
import argparse
import hashlib
from pathlib import Path
import sys
import yaml

ROOT = Path(__file__).resolve().parents[1]


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _load_reg(reg_path: Path) -> dict:
    return yaml.safe_load(reg_path.read_text(encoding='utf-8')) or {'schema': 1, 'versions': []}


def _save_reg(reg_path: Path, data: dict) -> None:
    reg_path.write_text(yaml.safe_dump(data, sort_keys=False), encoding='utf-8')


def diff_clauses(old_clauses: list[dict], new_clauses: list[dict]) -> list[str]:
    old_map = {c['id']: c for c in old_clauses}
    new_map = {c['id']: c for c in new_clauses}
    changed = []
    for cid in sorted(set(old_map) | set(new_map)):
        if old_map.get(cid) != new_map.get(cid):
            changed.append(cid)
    return changed


def version_for_date(reg_path: Path, academic_date: str) -> dict | None:
    data = _load_reg(reg_path)
    for v in reversed(data.get('versions', [])):
        if v.get('state') == 'ROLLED_BACK':
            continue
        start = v.get('effective_from') or ''
        end = v.get('effective_to')
        if start <= academic_date and (end is None or academic_date <= end):
            return v
    return None


def verify_active_hashes(reg_path: Path, *, spec_dir: Path = ROOT / 'spec') -> tuple[bool, str]:
    data = _load_reg(reg_path)
    active = [v for v in data.get('versions', []) if v.get('state') == 'ACTIVE']
    if len(active) != 1:
        return False, f'expected exactly 1 ACTIVE version, found {len(active)}'
    v = active[0]
    r_sha = _sha(spec_dir / 'rules.yml')
    c_sha = _sha(spec_dir / 'rules.compiled.yml')
    if r_sha != v.get('rules_sha256') or c_sha != v.get('compiled_sha256'):
        return False, f"hash mismatch against ACTIVE {v.get('version')}"
    return True, f"ACTIVE {v.get('version')} hashes OK"


def activate_version(
    reg_path: Path,
    version_id: str,
    *,
    spec_dir: Path = ROOT / 'spec',
    dry_run: bool = False,
    validator_ok: bool | None = None,
) -> tuple[bool, list[str]]:
    data = _load_reg(reg_path)
    target = next((v for v in data.get('versions', []) if v.get('version') == version_id), None)
    if target is None:
        return False, [f'unknown version: {version_id}']

    reasons: list[str] = []
    if validator_ok is None:
        sys.path.insert(0, str(ROOT / 'src'))
        from elig.validate import run_all
        try:
            errs, _ = run_all(spec_dir, require_verified=True)
            validator_ok = not errs
            if errs:
                reasons.append(f'validator failed: {errs[:2]}')
        except Exception as exc:
            validator_ok = False
            reasons.append(f'validator error: {exc}')
    elif not validator_ok:
        reasons.append('validator failed (--require-verified)')

    if not target.get('golden_ok'):
        reasons.append('golden cross-check not passing')
    if not target.get('changed_clauses'):
        reasons.append('missing changed_clauses diff')
    if not target.get('verifier') or target.get('verifier') == target.get('author'):
        reasons.append('verifier must differ from author')
    if not target.get('gates_ok'):
        reasons.append('evaluation gates not passing for candidate model')

    r_sha = _sha(spec_dir / 'rules.yml')
    c_sha = _sha(spec_dir / 'rules.compiled.yml')
    if r_sha != target.get('rules_sha256') or c_sha != target.get('compiled_sha256'):
        reasons.append('loaded spec files hash mismatch against registry entry')

    if reasons or dry_run:
        return len(reasons) == 0, reasons

    for v in data['versions']:
        if v.get('state') == 'ACTIVE':
            v['state'] = 'SUPERSEDED'
    target['state'] = 'ACTIVE'
    _save_reg(reg_path, data)
    return True, []


def rollback_version(reg_path: Path) -> str:
    data = _load_reg(reg_path)
    versions = data.get('versions', [])
    active_idx = next((i for i, v in enumerate(versions) if v.get('state') == 'ACTIVE'), None)
    if active_idx is None:
        raise RuntimeError('no ACTIVE version to roll back')
    prev_idx = next(
        (i for i in range(active_idx - 1, -1, -1) if versions[i].get('state') == 'SUPERSEDED'),
        None,
    )
    if prev_idx is None:
        raise RuntimeError('no SUPERSEDED version to restore')
    versions[active_idx]['state'] = 'ROLLED_BACK'
    versions[prev_idx]['state'] = 'ACTIVE'
    _save_reg(reg_path, data)
    return versions[prev_idx]['version']


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--registry', default='spec/rules_versions.yml')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p_act = sub.add_parser('activate')
    p_act.add_argument('version')
    p_act.add_argument('--dry-run', action='store_true')

    sub.add_parser('rollback')
    sub.add_parser('verify-active')

    p_dt = sub.add_parser('version-for-date')
    p_dt.add_argument('date')

    a = ap.parse_args(argv)
    reg = Path(a.registry)
    if a.cmd == 'activate':
        ok, reasons = activate_version(reg, a.version, dry_run=a.dry_run)
        print('ACTIVATE CHECK:', 'PASS' if ok else 'FAIL')
        for r in reasons:
            print(' -', r)
        return 0 if ok else 1
    if a.cmd == 'rollback':
        restored = rollback_version(reg)
        print('ROLLED BACK TO:', restored)
        return 0
    if a.cmd == 'verify-active':
        ok, msg = verify_active_hashes(reg)
        print(msg)
        return 0 if ok else 1
    if a.cmd == 'version-for-date':
        v = version_for_date(reg, a.date)
        print(v['version'] if v else 'NONE')
        return 0 if v else 1
    return 1


if __name__ == '__main__':
    sys.exit(main())
