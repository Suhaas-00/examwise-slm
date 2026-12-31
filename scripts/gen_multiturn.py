#!/usr/bin/env python3
"""Phase E7 (D-10): Generate synthetic multi-turn EXTRACT v2 training transcripts with <SESSION> context."""
import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig.common import load_spec
from elig import prompts as P, prompts_v2 as P2


COURSES = ['CS301', 'CS302', 'CS304', 'PS110', 'AR401', 'MB204', 'EC102', 'MA201']
SEMS = ['2025-ODD', '2025-EVEN', '2026-ODD', '2026-EVEN']


def _row(user: str, out: dict) -> dict:
    return {
        'messages': [
            {'role': 'system', 'content': P2.SYS_EXTRACT_V2},
            {'role': 'user', 'content': user},
            {'role': 'assistant', 'content': P.json_out(out)},
        ]
    }


def _gen_examples(spec: dict, rng: random.Random, n_per_pattern: int) -> tuple[list[dict], dict]:
    rows, counts = [], {}

    def add(pattern: str, session_ctx: dict, msg: str, expected: dict):
        rows.append(_row(P2.extract_prompt_v2(spec, msg, session_ctx), expected))
        counts[pattern] = counts.get(pattern, 0) + 1

    # 1. Fresh ask (complete)
    for _ in range(n_per_pattern):
        c, sem = rng.choice(COURSES), rng.choice(SEMS)
        topic = rng.choice(['mse_eligibility', 'ese_eligibility'])
        exam_word = 'MSE' if topic == 'mse_eligibility' else 'ESE'
        add('ask_complete', {}, f'Can I write the {exam_word} for {c} in {sem}?',
            {'intent': 'check_eligibility', 'student_id': None, 'course': c, 'semester': sem, 'topic': topic, 'clause_ids': [], 'reply': None})

    # 2. Missing slot -> ask follow-up
    for _ in range(n_per_pattern):
        sem = rng.choice(SEMS)
        topic = rng.choice(['mse_eligibility', 'ese_eligibility'])
        exam_word = 'mid sem exam' if topic == 'mse_eligibility' else 'end sem exam'
        add('missing_slot', {'semester': sem}, f'Am I eligible for the {exam_word}?',
            {'intent': 'check_eligibility', 'student_id': None, 'course': None, 'semester': sem, 'topic': topic, 'clause_ids': [], 'reply': 'Which course do you want to check?'})

    # 3. Supply missing course slot
    for _ in range(n_per_pattern):
        c, sem = rng.choice(COURSES), rng.choice(SEMS)
        topic = rng.choice(['mse_eligibility', 'ese_eligibility'])
        add('supply_slot', {'topic': topic, 'semester': sem, 'last_intent': 'check_eligibility'},
            rng.choice([c, f'for {c}', f'It is {c}']),
            {'intent': 'check_eligibility', 'student_id': None, 'course': c, 'semester': sem, 'topic': topic, 'clause_ids': [], 'reply': None})

    # 4. Switch topic keeping course and semester
    for _ in range(n_per_pattern):
        c, sem = rng.choice(COURSES), rng.choice(SEMS)
        add('switch_topic', {'topic': 'mse_eligibility', 'course': c, 'semester': sem, 'last_intent': 'check_eligibility'},
            rng.choice(['What about the end semester?', 'Now check ESE', 'And for ESE?']),
            {'intent': 'check_eligibility', 'student_id': None, 'course': c, 'semester': sem, 'topic': 'ese_eligibility', 'clause_ids': [], 'reply': None})

    # 5. Switch course keeping topic and semester
    for _ in range(n_per_pattern):
        c1, c2 = rng.sample(COURSES, 2)
        sem = rng.choice(SEMS)
        topic = rng.choice(['mse_eligibility', 'ese_eligibility'])
        add('switch_course', {'topic': topic, 'course': c1, 'semester': sem, 'last_intent': 'check_eligibility'},
            rng.choice([f'What about {c2}?', f'Check {c2} instead', f'Same for {c2}']),
            {'intent': 'check_eligibility', 'student_id': None, 'course': c2, 'semester': sem, 'topic': topic, 'clause_ids': [], 'reply': None})

    # 6. Correct previous slot
    for _ in range(n_per_pattern):
        c1, c2 = rng.sample(COURSES, 2)
        sem = rng.choice(SEMS)
        add('correct_slot', {'topic': 'mse_eligibility', 'course': c1, 'semester': sem, 'last_intent': 'check_eligibility'},
            rng.choice([f'Sorry, I meant {c2}', f'Actually course is {c2}']),
            {'intent': 'check_eligibility', 'student_id': None, 'course': c2, 'semester': sem, 'topic': 'mse_eligibility', 'clause_ids': [], 'reply': None})

    # 7. Policy follow-up
    for _ in range(n_per_pattern):
        c, sem = rng.choice(COURSES), rng.choice(SEMS)
        add('policy_followup', {'topic': 'ese_eligibility', 'course': c, 'semester': sem, 'last_intent': 'check_eligibility'},
            rng.choice(['What is the attendance shortage fine?', 'Explain the medical certificate rule for ESE']),
            {'intent': 'policy_question', 'student_id': None, 'course': None, 'semester': None, 'topic': None, 'clause_ids': ['R10-ESE-ATT-SHORTAGE-FINE'], 'reply': None})

    rng.shuffle(rows)
    return rows, counts


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--spec-dir', default='spec')
    ap.add_argument('--out', default='data/multiturn_v2.jsonl')
    ap.add_argument('--manifest', default='data/multiturn_manifest.json')
    ap.add_argument('--per-pattern', type=int, default=60)
    ap.add_argument('--seed', type=int, default=2027)
    a = ap.parse_args(argv)

    spec = load_spec(ROOT / a.spec_dir)
    rows, counts = _gen_examples(spec, random.Random(a.seed), a.per_pattern)
    out_p = ROOT / a.out
    out_p.parent.mkdir(parents=True, exist_ok=True)
    content = '\n'.join(json.dumps(r, ensure_ascii=False) for r in rows) + '\n'
    out_p.write_text(content, encoding='utf-8')
    manifest = {
        'prompt_format_version': P2.PROMPT_FORMAT_VERSION_V2,
        'seed': a.seed,
        'rows': len(rows),
        'counts_by_pattern': counts,
        'sha256': hashlib.sha256(content.encode('utf-8')).hexdigest(),
        'status': 'PREPARED_FOR_COLAB_V2',
    }
    (ROOT / a.manifest).write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
