#!/usr/bin/env python3
"""E6.5: Offline oracle replay over a synthetic or audit store (GB-9)."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig.common import load_spec
from elig import oracle
from elig.store.sqlite_store import SqliteFactStore


def replay_db(db_path: Path, spec_dir: Path, *, limit: int | None = None) -> dict:
    spec = load_spec(spec_dir)
    con = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True)
    try:
        tbl = 'v_facts' if con.execute("SELECT 1 FROM sqlite_master WHERE name='v_facts'").fetchone() else 'facts'
        pairs = con.execute(f'SELECT DISTINCT student_id, semester, course FROM {tbl} WHERE course != "" ORDER BY student_id').fetchall()
    finally:
        con.close()
    if limit is not None:
        pairs = pairs[:limit]
    store = SqliteFactStore(db_path, data_kind='SYNTHETIC_DEMO')
    by_clause = {}
    for sid, sem, course in pairs:
        lk = store.lookup(sid, sem, course)
        for cl in spec['clauses']:
            res = oracle.decide(spec, cl['id'], lk.facts, lk.found)
            c_map = by_clause.setdefault(cl['id'], {})
            c_map[res['verdict']] = c_map.get(res['verdict'], 0) + 1
    return {'students_replayed': len(pairs), 'by_clause': by_clause}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', default='data/demo.db')
    ap.add_argument('--spec-dir', default='spec')
    ap.add_argument('--out', default='reports/oracle_replay.json')
    ap.add_argument('--limit', type=int, default=None)
    a = ap.parse_args(argv)
    rep = replay_db(Path(a.db), Path(a.spec_dir), limit=a.limit)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(rep, indent=2), encoding='utf-8')
    print(json.dumps({'students_replayed': rep['students_replayed'], 'clauses': len(rep['by_clause'])}, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
