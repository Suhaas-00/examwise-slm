#!/usr/bin/env python3
"""CLI: python scripts/validate_spec.py [--require-verified | --allow-draft]. Exit 1 on any ERROR. FLAGS are printed, never hidden.
--allow-draft is honoured only when the user said RUN ON DRAFT (the compiled rules are an unverified AI draft)."""
import argparse, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from elig.validate import run_all

ap = argparse.ArgumentParser(); ap.add_argument('--spec-dir', default='spec')
g = ap.add_mutually_exclusive_group(); g.add_argument('--require-verified', action='store_true'); g.add_argument('--allow-draft', action='store_true')
a = ap.parse_args()
if a.allow_draft:
    print('*** DRAFT MODE: rules.compiled.yml is an unverified AI draft ***')
errs, flags = run_all(a.spec_dir, a.require_verified)
shown = {}
for code, msg in errs:
    shown[code] = shown.get(code, 0) + 1
    if shown[code] <= 5:
        print(f'{code}: {msg}')
for code, n in shown.items():
    if n > 5:
        print(f'{code}: ... and {n - 5} more')
for code, msg in flags:
    print(f'FLAG {code}: {msg}')
print('SPEC OK' if not errs else f'{len(errs)} ERROR(S)')
sys.exit(1 if errs else 0)
