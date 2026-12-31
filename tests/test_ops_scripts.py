"""Unit tests for ops scripts (backup_restore.py and health_check.py)."""
import importlib.util
from conftest_paths import ROOT


def _load(name):
    sp = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def test_backup_and_restore_roundtrip(tmp_path):
    br = _load('backup_restore')
    bdir = tmp_path / 'bk'
    manifest = br.backup(bdir, ['spec/rules.yml', 'config/programmes_70_30.yml'])
    assert set(manifest['files'].keys()) == {'spec/rules.yml', 'config/programmes_70_30.yml'}
    rdir = tmp_path / 'restored'
    res = br.restore(bdir, rdir)
    assert res['count'] == 2
    assert (rdir / 'spec' / 'rules.yml').exists()


def test_health_check_passes():
    hc = _load('health_check')
    rep = hc.check_all(ROOT)
    assert rep['ok'] is True, rep
