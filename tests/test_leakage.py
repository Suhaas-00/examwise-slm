"""E0.7: Near-duplicate leakage tests LK-01, LK-02 and anonymisation check (tests first)."""
import importlib.util
import json
from pathlib import Path
import pytest
import conftest_paths

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_lk01_paraphrase_of_holdout_is_rejected():
    bd = _load('build_dataset')
    train_qs = ['Can I write the end semester exam for CS301 in 2025-ODD please']
    eval_qs = ['Can I write the end semester exam for CS301 in 2025-ODD']
    hits = bd.find_near_duplicates(train_qs, eval_qs, threshold=0.8)
    assert len(hits) == 1
    with pytest.raises(AssertionError, match='NEAR-DUPLICATE LEAKAGE'):
        bd.assert_no_near_duplicates(train_qs, eval_qs, threshold=0.8)


def test_lk02_existing_data_distribution_reported_no_crash():
    bd = _load('build_dataset')
    train_qs = [
        bd.extract_question_text(json.loads(l)['messages'][1]['content'])
        for l in open(ROOT / 'data' / 'train.jsonl', encoding='utf-8')
        if '<MESSAGE>' in json.loads(l)['messages'][1]['content']
    ]
    hold_qs = [
        bd.extract_question_text(json.loads(l)['user'])
        for l in open(ROOT / 'data' / 'holdout_extract.jsonl', encoding='utf-8')
    ]
    dist = bd.near_duplicate_distribution(train_qs, hold_qs)
    assert dist['train_count'] > 0 and dist['eval_count'] > 0
    assert 0.0 <= dist['max_jaccard'] <= 1.0


def test_check_anonymised_flags_pii_and_passes_clean(tmp_path):
    ca = _load('check_anonymised')
    bad = tmp_path / 'bad.jsonl'
    bad.write_text(json.dumps({'question': 'Hi I am Asha, email asha@uni.edu, phone 9876543210, id S1234'}) + '\n', encoding='utf-8')
    hits = ca.scan_file(bad, names=['Asha'])
    assert len(hits) >= 4
    assert ca.main([str(bad), '--names', 'Asha']) != 0

    clean = tmp_path / 'clean.jsonl'
    clean.write_text(json.dumps({'question': 'Can I write the MSE for CS301?'}) + '\n', encoding='utf-8')
    assert ca.main([str(clean)]) == 0
