"""Tests for scripts/agent_state.py E0-E7 phases and rebaseline command."""
import importlib.util
import json
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_agent_state(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('agent_state', ROOT / 'scripts' / 'agent_state.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.chdir(tmp_path)
    mod.ST = tmp_path / '.agent' / 'state.json'
    mod.ERR = tmp_path / '.agent' / 'ERROR.md'
    return mod


def test_phases_include_e0_to_e7(tmp_path, monkeypatch):
    mod = load_agent_state(tmp_path, monkeypatch)
    for k in ('E0', 'E1', 'E2', 'E3', 'E4', 'E5', 'E6', 'E7'):
        assert k in mod.PHASES


def test_status_populates_new_phases_from_existing_state(tmp_path, monkeypatch, capsys):
    mod = load_agent_state(tmp_path, monkeypatch)
    (tmp_path / '.agent').mkdir()
    mod.ST.write_text(json.dumps({
        'schema': 1,
        'phases': {'00': {'name': 'Preflight', 'status': 'done', 'artifacts': {}}},
        'approvals': {}, 'decisions': {}, 'errors': []
    }))
    assert mod.main(['agent_state.py', 'status']) == 0
    out = capsys.readouterr().out
    assert 'E0 pending' in out and 'E7 pending' in out


def test_rebaseline_refuses_model_run_phases(tmp_path, monkeypatch):
    mod = load_agent_state(tmp_path, monkeypatch)
    assert mod.main(['agent_state.py', 'init']) == 0
    for bad_phase in ('08', '09', 'E0', 'E6', 'E7'):
        with pytest.raises(SystemExit) as exc:
            mod.main(['agent_state.py', 'rebaseline', 'test reason', bad_phase])
        assert exc.value.code == 2
        assert 'E-ENH-FROZEN' in mod.ERR.read_text()


def test_rebaseline_updates_hashes_and_marks_dependents_stale(tmp_path, monkeypatch):
    mod = load_agent_state(tmp_path, monkeypatch)
    assert mod.main(['agent_state.py', 'init']) == 0
    # Create phase 00 and 01 artifacts
    (tmp_path / '.agent' / 'preflight.json').write_text('{}')
    for p in mod.PHASES['01'][2]:
        fp = tmp_path / p
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text('v1')
    for p in mod.PHASES['02'][2]:
        fp = tmp_path / p
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text('p2')
    assert mod.main(['agent_state.py', 'complete', '00']) == 0
    assert mod.main(['agent_state.py', 'complete', '01']) == 0
    assert mod.main(['agent_state.py', 'complete', '02']) == 0

    # Edit a phase 01 artifact and rebaseline 01
    (tmp_path / 'src/elig/common.py').write_text('v2')
    assert mod.main(['agent_state.py', 'rebaseline', 'test edit', '01']) == 0
    s = json.loads(mod.ST.read_text())
    assert s['phases']['01']['status'] == 'done'
    assert s['phases']['01']['rebaselined']['reason'] == 'test edit'
    assert s['phases']['02']['status'] == 'stale'
