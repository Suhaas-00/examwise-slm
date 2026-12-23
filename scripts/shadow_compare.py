#!/usr/bin/env python3
"""E6.4: Shadow-mode comparison between staff decisions CSV and chatbot outputs."""
import argparse
import csv
import json
from pathlib import Path
import sys


def compare_decisions(staff_csv: Path, bot_outputs: list[dict]) -> dict:
    with open(staff_csv, encoding='utf-8', newline='') as f:
        staff_rows = list(csv.DictReader(f))
    bot_idx = {(b['student_ref'], b['topic'], b.get('course') or ''): b for b in bot_outputs}
    by_topic, by_clause, disagreements = {}, {}, []
    agreed = 0
    for r in staff_rows:
        key = (r['student_ref'], r['exam'], r.get('course') or '')
        b = bot_idx.get(key)
        bot_v = b['verdict'] if b else 'MISSING'
        ok = bot_v == r['staff_decision']
        agreed += ok
        t_stat = by_topic.setdefault(r['exam'], {'agreed': 0, 'total': 0})
        t_stat['total'] += 1
        t_stat['agreed'] += ok
        for cid in (b.get('clauses') or []) if b else []:
            c_stat = by_clause.setdefault(cid, {'agreed': 0, 'total': 0})
            c_stat['total'] += 1
            c_stat['agreed'] += ok
        if not ok:
            disagreements.append({
                'student_ref': r['student_ref'],
                'exam': r['exam'],
                'course': r.get('course'),
                'staff_decision': r['staff_decision'],
                'bot_verdict': bot_v,
                'triage': 'UNTRIAGED',
            })
    return {
        'total': len(staff_rows),
        'agreed': agreed,
        'by_topic': by_topic,
        'by_clause': by_clause,
        'disagreements': disagreements,
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--staff-csv', required=True)
    ap.add_argument('--bot-json', required=True)
    ap.add_argument('--out', default='reports/shadow_report.json')
    a = ap.parse_args(argv)
    bot = json.loads(Path(a.bot_json).read_text(encoding='utf-8'))
    rep = compare_decisions(Path(a.staff_csv), bot)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(rep, indent=2), encoding='utf-8')
    print(json.dumps({'total': rep['total'], 'agreed': rep['agreed'], 'disagreements': len(rep['disagreements'])}, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
