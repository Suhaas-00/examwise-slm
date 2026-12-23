"""E5: Rules governance tests RG-01..RG-06 (tests first)."""
import hashlib
import shutil
import yaml
import pytest

import conftest_paths  # noqa: F401
from conftest_paths import ROOT
import importlib.util


def _load_rr():
    spec = importlib.util.spec_from_file_location('rules_release', ROOT / 'scripts' / 'rules_release.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _copy_spec(tmp_path):
    sp = tmp_path / 'spec'
    shutil.copytree(ROOT / 'spec', sp)
    return sp


def test_rg_01_refuse_same_author_and_verifier(tmp_path):
    rr = _load_rr()
    sp = _copy_spec(tmp_path)
    reg = sp / 'rules_versions.yml'
    data = yaml.safe_load(reg.read_text(encoding='utf-8'))
    data['versions'].append({
        'version': 'v2026.2',
        'state': 'VERIFIED',
        'author': 'Suhaas',
        'verifier': 'Suhaas',
        'verified_on': '2026-12-15',
        'rules_sha256': hashlib.sha256((sp / 'rules.yml').read_bytes()).hexdigest(),
        'compiled_sha256': hashlib.sha256((sp / 'rules.compiled.yml').read_bytes()).hexdigest(),
        'effective_from': '2026-07-01',
        'effective_to': None,
        'changed_clauses': ['R01-MSE-ATT-75'],
        'golden_ok': True,
        'gates_ok': True,
    })
    reg.write_text(yaml.safe_dump(data, sort_keys=False), encoding='utf-8')
    ok, reasons = rr.activate_version(reg, 'v2026.2', spec_dir=sp, dry_run=True)
    assert ok is False
    assert any('verifier' in r.lower() and 'author' in r.lower() for r in reasons)


def test_rg_02_refuse_missing_guards_and_list_all_reasons(tmp_path):
    rr = _load_rr()
    sp = _copy_spec(tmp_path)
    reg = sp / 'rules_versions.yml'
    data = yaml.safe_load(reg.read_text(encoding='utf-8'))
    data['versions'].append({
        'version': 'v2026.bad',
        'state': 'DRAFT',
        'author': 'author_a',
        'verifier': 'Suhaas',
        'verified_on': '2026-12-15',
        'rules_sha256': '0' * 64,
        'compiled_sha256': '0' * 64,
        'effective_from': '2026-07-01',
        'effective_to': None,
        'changed_clauses': [],
        'golden_ok': False,
        'gates_ok': False,
    })
    reg.write_text(yaml.safe_dump(data, sort_keys=False), encoding='utf-8')
    ok, reasons = rr.activate_version(reg, 'v2026.bad', spec_dir=sp, dry_run=True, validator_ok=False)
    assert ok is False
    joined = ' | '.join(reasons).lower()
    assert 'validator' in joined
    assert 'golden' in joined
    assert 'diff' in joined or 'changed_clauses' in joined
    assert 'gate' in joined
    assert 'hash' in joined


def test_rg_03_version_in_force_by_date(tmp_path):
    rr = _load_rr()
    sp = _copy_spec(tmp_path)
    reg = sp / 'rules_versions.yml'
    data = {
        'schema': 1,
        'versions': [
            {'version': 'v2025.1', 'state': 'SUPERSEDED', 'effective_from': '2025-01-01', 'effective_to': '2025-12-31'},
            {'version': 'v2026.1', 'state': 'ACTIVE', 'effective_from': '2026-01-01', 'effective_to': None},
        ],
    }
    reg.write_text(yaml.safe_dump(data, sort_keys=False), encoding='utf-8')
    assert rr.version_for_date(reg, '2025-06-15')['version'] == 'v2025.1'
    assert rr.version_for_date(reg, '2026-12-15')['version'] == 'v2026.1'


def test_rg_04_rollback_restores_previous_version(tmp_path):
    rr = _load_rr()
    sp = _copy_spec(tmp_path)
    reg = sp / 'rules_versions.yml'
    r_sha = hashlib.sha256((sp / 'rules.yml').read_bytes()).hexdigest()
    c_sha = hashlib.sha256((sp / 'rules.compiled.yml').read_bytes()).hexdigest()
    data = {
        'schema': 1,
        'versions': [
            {
                'version': 'v2026.1', 'state': 'SUPERSEDED', 'author': 'a', 'verifier': 'Suhaas',
                'rules_sha256': r_sha, 'compiled_sha256': c_sha,
                'effective_from': '2026-01-01', 'effective_to': '2026-06-30',
                'changed_clauses': ['R01-MSE-ATT-75'], 'golden_ok': True, 'gates_ok': True,
            },
            {
                'version': 'v2026.2', 'state': 'ACTIVE', 'author': 'a', 'verifier': 'Suhaas',
                'rules_sha256': r_sha, 'compiled_sha256': c_sha,
                'effective_from': '2026-07-01', 'effective_to': None,
                'changed_clauses': ['R02-MSE-REPEAT-FEE'], 'golden_ok': True, 'gates_ok': True,
            },
        ],
    }
    reg.write_text(yaml.safe_dump(data, sort_keys=False), encoding='utf-8')
    prev = rr.rollback_version(reg)
    assert prev == 'v2026.1'
    after = yaml.safe_load(reg.read_text(encoding='utf-8'))
    states = {v['version']: v['state'] for v in after['versions']}
    assert states['v2026.1'] == 'ACTIVE'
    assert states['v2026.2'] == 'ROLLED_BACK'


def test_rg_05_changed_clauses_diff():
    rr = _load_rr()
    old_clauses = [
        {'id': 'R01-MSE-ATT-75', 'threshold': 75},
        {'id': 'R02-MSE-REPEAT-FEE', 'fee': 500},
    ]
    new_clauses = [
        {'id': 'R01-MSE-ATT-75', 'threshold': 80},
        {'id': 'R02-MSE-REPEAT-FEE', 'fee': 500},
        {'id': 'R03-NEW', 'threshold': 50},
    ]
    assert rr.diff_clauses(old_clauses, new_clauses) == ['R01-MSE-ATT-75', 'R03-NEW']


def test_rg_06_active_hash_mismatch_refused(tmp_path):
    rr = _load_rr()
    sp = _copy_spec(tmp_path)
    reg = sp / 'rules_versions.yml'
    ok, msg = rr.verify_active_hashes(reg, spec_dir=sp)
    assert ok is True
    (sp / 'rules.yml').write_text((sp / 'rules.yml').read_text(encoding='utf-8') + '\n# tampered\n', encoding='utf-8')
    ok2, msg2 = rr.verify_active_hashes(reg, spec_dir=sp)
    assert ok2 is False
    assert 'mismatch' in msg2.lower()
