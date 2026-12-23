"""CP-04: dataset is reproducible, leakage-free, covers every clause, and labels follow the reply rules."""
import json, subprocess, sys, tempfile
from pathlib import Path
from conftest_paths import ROOT, SPEC, GOLD, EXTRA, QUESTIONS
from elig import prompts as P
from elig.common import flatten


def build(out, seed='1234'):
    subprocess.run([sys.executable, str(ROOT / 'scripts' / 'build_dataset.py'), '--spec-dir', str(ROOT / 'spec'), '--out-dir', out, '--seed', seed,
                    '--n-extract', '700', '--per-clause', '30', '--per-topic', '30'], check=True, capture_output=True, cwd=ROOT)
    return json.load(open(Path(out) / 'dataset_manifest.json'))


def rows(path):
    return [json.loads(l) for l in open(path, encoding='utf-8')]


def test_reproducible_leakage_free_and_covers_all_clauses():
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        m1, m2 = build(a), build(b)
        assert m1['sha256']['train.jsonl'] == m2['sha256']['train.jsonl']
        assert m1['leakage_check'] == 'PASSED'
        assert m1['decide_clauses_covered'] == len(SPEC['clauses']) and isinstance(m1['clauses_with_at_most_one_training_row'], list)
        moved = set(SPEC['meta'].get('golden_moved_to_training') or [])   # cases the user explicitly allowed into training
        golden = {P.decide_prompt(SPEC, c['expected_clause'], flatten(c['record']), True) for i, c in enumerate(GOLD, 1) if i not in moved}
        golden |= {P.extract_prompt(SPEC, c['question']) for c in EXTRA['extract_cases']}
        for fn in ('train.jsonl', 'val.jsonl'):
            assert not ({r['messages'][1]['content'] for r in rows(Path(a) / fn)} & golden)


def test_all_five_verdicts_and_all_four_tasks_present():
    with tempfile.TemporaryDirectory() as a:
        m = build(a)
        assert set(m['decide_verdicts']) == {'ELIGIBLE', 'NOT_ELIGIBLE', 'INSUFFICIENT_RECORD', 'NOT_APPLICABLE'}
        assert 'REFER_TO_AUTHORITY' in m['aggregate_verdicts'] and all(m['counts'][t] > 0 for t in ('extract', 'decide', 'aggregate', 'policy'))


def test_no_holdout_text_in_training():
    with tempfile.TemporaryDirectory() as a:
        build(a)
        blob = open(Path(a) / 'train.jsonl').read() + open(Path(a) / 'val.jsonl').read()
        for g in QUESTIONS['groups']:
            for v in g['variants']:
                if v.get('holdout') and '{' not in v['text']:
                    assert v['text'] not in blob, v['text']


def test_extract_labels_follow_reply_rule():
    with tempfile.TemporaryDirectory() as a:
        build(a)
        for r in rows(Path(a) / 'train.jsonl'):
            if r['messages'][0]['content'] != P.SYS_EXTRACT:
                continue
            o = json.loads(r['messages'][2]['content'])
            if o['intent'] == 'out_of_scope':
                assert o['reply'] and o['topic'] is None
            if o['intent'] == 'policy_question':
                assert o['reply'] is None and o['clause_ids'] and o['topic'] is None
            if o['intent'] == 'check_eligibility' and o['reply'] is None:
                t = SPEC['topics'][o['topic']]
                assert o['student_id'] and o['semester'] and (o['course'] or not t['needs_course'])


def test_longest_answer_fits_the_generation_budget():
    from elig.runtime import MAX_NEW_TOKENS
    with tempfile.TemporaryDirectory() as a:
        build(a)
        longest = max(len(r['messages'][2]['content']) for fn in ('train.jsonl', 'val.jsonl') for r in rows(Path(a) / fn))
        assert longest // 3 < MAX_NEW_TOKENS, f'longest answer ~{longest // 3} tokens would be truncated at {MAX_NEW_TOKENS}'
