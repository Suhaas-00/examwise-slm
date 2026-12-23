#!/usr/bin/env python3
"""E4.6: Verify the SHA-256 hash chain of an audit log file."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig.audit import verify_chain


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--path', default='reports/audit.jsonl')
    a = ap.parse_args(argv)
    ok, bad_idx = verify_chain(Path(a.path))
    if ok:
        print('CHAIN OK')
        return 0
    print(f'CHAIN BROKEN at index {bad_idx}')
    return 1


if __name__ == '__main__':
    sys.exit(main())
