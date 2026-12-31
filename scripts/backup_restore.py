#!/usr/bin/env python3
"""Backup and restore DB, rules registry, configs, and audit log with SHA-256 manifest verification."""
import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGETS = [
    'data/demo.db',
    'spec/rules.yml',
    'spec/rules.compiled.yml',
    'spec/rules_versions.yml',
    'spec/decisions.yml',
    'config/etl_mapping.yml',
    'config/programmes_70_30.yml',
]


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def backup(out_dir: Path, targets: list[str] | None = None) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {}
    for rel in (targets or DEFAULT_TARGETS):
        src = ROOT / rel
        if not src.exists():
            continue
        dst = out_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        files[rel] = _sha256(dst)
    manifest = {'created_at': time.strftime('%Y-%m-%dT%H:%M:%SZ'), 'files': files}
    (out_dir / 'backup_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    return manifest


def restore(backup_dir: Path, dest_root: Path | None = None) -> dict:
    backup_dir = Path(backup_dir)
    dest_root = Path(dest_root) if dest_root else ROOT
    manifest = json.loads((backup_dir / 'backup_manifest.json').read_text(encoding='utf-8'))
    restored, failed = [], []
    for rel, expected_sha in manifest['files'].items():
        src = backup_dir / rel
        if not src.exists() or _sha256(src) != expected_sha:
            failed.append(rel)
            continue
        dst = dest_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        restored.append(rel)
    if failed:
        raise RuntimeError(f'backup verification failed for: {failed}')
    return {'restored': restored, 'count': len(restored)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    pb = sub.add_parser('backup')
    pb.add_argument('--out', required=True)
    pr = sub.add_parser('restore')
    pr.add_argument('--src', required=True)
    pr.add_argument('--dest', default=None)
    a = ap.parse_args(argv)
    if a.cmd == 'backup':
        print(json.dumps(backup(Path(a.out)), indent=2))
        return 0
    print(json.dumps(restore(Path(a.src), Path(a.dest) if a.dest else None), indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
