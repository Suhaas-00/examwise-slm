"""E0.5: Tests for make_release_report.py and render_status.py (tests first)."""
import importlib.util
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_make_release_report_template_mode_and_not_run(tmp_path):
    shutil.copytree(ROOT / 'spec', tmp_path / 'spec')
    rc = (tmp_path / 'spec' / 'rules.compiled.yml')
    rc.write_text(rc.read_text(encoding='utf-8').replace('verified: true', 'verified: false'), encoding='utf-8')
    (tmp_path / '.agent').mkdir()
    (tmp_path / '.agent' / 'state.json').write_text(json.dumps({
        'phases': {'00': {'status': 'done'}},
        'decisions': {'MODE': 'draft'},
        'overrides': [],
    }), encoding='utf-8')
    mod = _load('make_release_report')
    rep = mod.main(root=tmp_path)
    assert rep['template_mode'] is True
    assert rep['eval_golden'] == 'NOT RUN'
    assert rep['runtime_smoke'] == 'NOT RUN'
    assert rep['redteam_failures'] == 'NOT RUN'
    assert rep['gguf_smoke'] == 'NOT RUN'
    assert (tmp_path / 'reports' / 'final_release.json').exists()


def test_render_status_no_untrained_when_train_report_exists(tmp_path):
    shutil.copy(ROOT / 'README.md', tmp_path / 'README.md')
    (tmp_path / '.agent').mkdir()
    (tmp_path / '.agent' / 'state.json').write_text(
        (ROOT / '.agent' / 'state.json').read_text(encoding='utf-8'), encoding='utf-8'
    )
    (tmp_path / 'reports').mkdir()
    shutil.copy(ROOT / 'reports' / 'train_report.json', tmp_path / 'reports' / 'train_report.json')

    mod = _load('render_status')
    mod.main(root=tmp_path)
    readme = (tmp_path / 'README.md').read_text(encoding='utf-8').lower()
    status = (tmp_path / 'PROJECT_STATUS.md').read_text(encoding='utf-8').lower()
    assert 'untrained' not in readme and 'not trained' not in readme
    assert 'untrained' not in status and 'not trained' not in status
