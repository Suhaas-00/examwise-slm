"""Tests for scripts/prompt_snapshot.py (GB-0, E0.1)."""
import importlib.util
import json
from pathlib import Path
import conftest_paths
from elig import prompts as P

ROOT = Path(__file__).resolve().parents[1]


def load_mod():
    spec = importlib.util.spec_from_file_location('prompt_snapshot', ROOT / 'scripts' / 'prompt_snapshot.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_record_creates_snapshot_and_check_passes(tmp_path):
    mod = load_mod()
    out = tmp_path / 'prompt_snapshot.json'
    assert mod.main(['--record', '--out', str(out)]) == 0
    assert out.exists()
    data = json.loads(out.read_text(encoding='utf-8'))
    assert len(data['hashes']) == 183 + 23 + 6 + len(mod.load_spec(ROOT / 'spec')['topics']) + 4
    assert mod.main(['--check', '--out', str(out)]) == 0


def test_edited_clause_card_fails_check_with_changed_key(tmp_path, monkeypatch, capsys):
    mod = load_mod()
    out = tmp_path / 'prompt_snapshot.json'
    assert mod.main(['--record', '--out', str(out)]) == 0

    orig_card = P.clause_card
    monkeypatch.setattr(P, 'clause_card', lambda cl: orig_card(cl) + ('\nEDITED' if cl['id'] == 'R01-MSE-ATT-75' else ''))
    rc = mod.main(['--check', '--out', str(out)])
    captured = capsys.readouterr().out
    assert rc != 0
    assert 'decide:G-001' in captured
