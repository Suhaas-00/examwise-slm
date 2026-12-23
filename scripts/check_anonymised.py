#!/usr/bin/env python3
"""E0.7: Flag student IDs, phone numbers, email addresses, and user-supplied names in question files."""
import argparse
import json
import re
import sys
from pathlib import Path

PATTERNS = {
    'email': re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'),
    'phone': re.compile(r'(?<![A-Za-z0-9-])(?:\+?\d[\d\s-]{7,}\d)(?![A-Za-z0-9-])'),
    'student_id': re.compile(r'\b(?:S\d{4,}|T\d{4,}|\d{2}[A-Z]{2,5}\d{3,})\b', re.IGNORECASE),
}


def scan_text(text: str, names=None):
    hits = []
    for kind, pat in PATTERNS.items():
        for m in pat.finditer(text):
            hits.append((kind, m.group(0)))
    for name in (names or []):
        if name and re.search(rf'\b{re.escape(name)}\b', text, re.IGNORECASE):
            hits.append(('name', name))
    return hits


def scan_file(path: Path, names=None):
    all_hits = []
    for idx, line in enumerate(Path(path).read_text(encoding='utf-8').splitlines(), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
            text = obj.get('question', '') if isinstance(obj, dict) else str(obj)
        except ValueError:
            text = line
        for kind, val in scan_text(text, names):
            all_hits.append({'line': idx, 'kind': kind, 'match': val})
    return all_hits


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('file')
    ap.add_argument('--names', nargs='*', default=[])
    a = ap.parse_args(argv)
    hits = scan_file(Path(a.file), a.names)
    if hits:
        print(f'ANONYMISATION FAILED ({len(hits)} hits):')
        for h in hits[:20]:
            print(f"  line {h['line']}: {h['kind']} -> {h['match']!r}")
        return 1
    print(f'ANONYMISATION OK: {a.file}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
