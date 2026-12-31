#!/usr/bin/env python3
"""E6.2: ERP snapshot ETL with allow-list, quality gate (ET-01..ET-07), atomic swap, and rollback."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import time
import yaml

ROOT = Path(__file__).resolve().parents[1]


def _privacy_is_signed(decisions_path: Path = ROOT / 'spec' / 'decisions.yml') -> bool:
    if not decisions_path.exists():
        return False
    txt = decisions_path.read_text(encoding='utf-8')
    return 'PRIVACY SIGNED' in txt


def _ensure_schema(con: sqlite3.Connection) -> None:
    con.executescript("""
        CREATE TABLE IF NOT EXISTS data_source (
            source_id TEXT PRIMARY KEY,
            kind TEXT NOT NULL CHECK (kind IN ('OFFICIAL', 'SYNTHETIC_DEMO')),
            imported_at TEXT NOT NULL,
            row_count INTEGER NOT NULL,
            sha256 TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS facts (
            student_id TEXT NOT NULL,
            semester TEXT NOT NULL,
            course TEXT NOT NULL,
            path TEXT NOT NULL,
            val TEXT,
            record_kind TEXT NOT NULL CHECK (record_kind IN ('OFFICIAL', 'SYNTHETIC_DEMO'))
        );
    """)


def _prev_stats(db_path: Path) -> tuple[int, dict[str, float]]:
    if not db_path.exists():
        return 0, {}
    con = sqlite3.connect(db_path)
    try:
        rows = con.execute("SELECT COUNT(DISTINCT student_id || '|' || semester || '|' || course) FROM facts").fetchone()[0]
        nulls = {}
        for path, total, n_null in con.execute(
            "SELECT path, COUNT(*), SUM(CASE WHEN val IS NULL THEN 1 ELSE 0 END) FROM facts GROUP BY path"
        ).fetchall():
            nulls[path] = (n_null / total) * 100.0 if total else 0.0
        return rows, nulls
    except sqlite3.Error:
        return 0, {}
    finally:
        con.close()


def run_etl(
    csv_path: Path,
    db_path: Path,
    mapping_path: Path,
    *,
    allow_unverified_test: bool = False,
    _crash_before_swap: bool = False,
    decisions_path: Path = ROOT / 'spec' / 'decisions.yml',
) -> dict:
    if not allow_unverified_test and not _privacy_is_signed(decisions_path):
        return {'status': 'BLOCKED', 'errors': ['PRIVACY SIGNED not recorded (EN-12)'], 'flags': [], 'dropped_columns': []}

    cfg = yaml.safe_load(Path(mapping_path).read_text(encoding='utf-8'))
    allow = cfg.get('allowlist', {})
    pct_fields = set(cfg.get('percentage_fields', []))
    thresh = cfg.get('quality_thresholds', {})
    max_drop = float(thresh.get('max_row_drop_pct', 50))
    max_null_jump = float(thresh.get('max_null_jump_pct', 30))

    with open(csv_path, encoding='utf-8', newline='') as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)

    dropped = [c for c in fieldnames if c not in allow]
    errors, flags = [], []
    seen_pks = set()
    null_counts = {}
    staged_facts = []

    for idx, r in enumerate(rows, 1):
        sid = (r.get('student_id') or '').strip()
        sem = (r.get('semester') or '').strip()
        course = (r.get('course') or '').strip()
        pk = (sid, sem, course)
        if not all(pk):
            errors.append(f'row {idx}: missing primary key')
            continue
        if pk in seen_pks:
            errors.append(f'row {idx}: duplicate primary key {pk}')
            continue
        seen_pks.add(pk)

        for col, path in allow.items():
            if path in ('__semester__', '__course__'):
                continue
            raw = r.get(col)
            val = None if raw is None or str(raw).strip() == '' else str(raw).strip()
            tot, nul = null_counts.get(path, (0, 0))
            null_counts[path] = (tot + 1, nul + (1 if val is None else 0))
            if path in pct_fields and val is not None:
                try:
                    num = float(val)
                except ValueError:
                    errors.append(f'row {idx}: non-numeric {path}={val!r}')
                    continue
                if num < 0 or num > 100:
                    errors.append(f'row {idx}: range violation {path}={num}')
                    continue
            staged_facts.append((sid, sem, course, path, val, 'OFFICIAL'))

    if errors:
        return {'status': 'REJECTED', 'errors': errors, 'flags': flags, 'dropped_columns': dropped}

    prev_n, prev_nulls = _prev_stats(db_path)
    if prev_n > 0:
        drop_pct = ((prev_n - len(rows)) / prev_n) * 100.0
        if drop_pct > max_drop:
            flags.append(f'row_count drop {drop_pct:.1f}% exceeds {max_drop}%')
    for path, (tot, nul) in null_counts.items():
        pct = (nul / tot) * 100.0 if tot else 0.0
        if path in prev_nulls and (pct - prev_nulls[path]) > max_null_jump:
            flags.append(f'null share jump on {path}: {prev_nulls[path]:.1f}% -> {pct:.1f}%')

    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    staging = db_path.with_suffix('.staging.db')
    if staging.exists():
        staging.unlink()

    con = sqlite3.connect(staging)
    try:
        _ensure_schema(con)
        src_sha = hashlib.sha256(Path(csv_path).read_bytes()).hexdigest()
        con.execute(
            "INSERT INTO data_source (source_id, kind, imported_at, row_count, sha256) VALUES (?, 'OFFICIAL', ?, ?, ?)",
            (f'ETL_{int(time.time())}', time.strftime('%Y-%m-%dT%H:%M:%SZ'), len(rows), src_sha),
        )
        con.executemany(
            "INSERT INTO facts (student_id, semester, course, path, val, record_kind) VALUES (?, ?, ?, ?, ?, ?)",
            staged_facts,
        )
        con.commit()
    finally:
        con.close()

    if _crash_before_swap:
        if staging.exists():
            staging.unlink()
        raise RuntimeError('simulated mid-load crash before atomic swap')

    backup = db_path.with_suffix('.prev.bak')
    if db_path.exists():
        shutil.copy2(db_path, backup)
    shutil.move(str(staging), str(db_path))
    return {'status': 'OK', 'rows': len(rows), 'errors': [], 'flags': flags, 'dropped_columns': dropped}


def rollback_etl(db_path: Path) -> None:
    db_path = Path(db_path)
    backup = db_path.with_suffix('.prev.bak')
    if not backup.exists():
        raise FileNotFoundError(f'no previous snapshot backup at {backup}')
    shutil.copy2(backup, db_path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    p_load = sub.add_parser('load')
    p_load.add_argument('--csv', required=True)
    p_load.add_argument('--db', required=True)
    p_load.add_argument('--mapping', default='config/etl_mapping.yml')
    p_rb = sub.add_parser('rollback')
    p_rb.add_argument('--db', required=True)
    a = ap.parse_args(argv)
    if a.cmd == 'load':
        rep = run_etl(Path(a.csv), Path(a.db), Path(a.mapping))
        print(json.dumps(rep, indent=2))
        return 0 if rep['status'] == 'OK' else 1
    rollback_etl(Path(a.db))
    print('ROLLED BACK:', a.db)
    return 0


if __name__ == '__main__':
    sys.exit(main())
