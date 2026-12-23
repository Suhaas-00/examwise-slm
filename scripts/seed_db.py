#!/usr/bin/env python3
"""Create data/records.db from spec/test_extra.json fixtures (demo/test data only: S9xxx ids are reserved for fixtures)."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig.runtime import connect, seed
extra = json.load(open(ROOT / 'spec' / 'test_extra.json', encoding='utf-8'))
(ROOT / 'data').mkdir(exist_ok=True)
con = connect(str(ROOT / 'data' / 'records.db')); seed(con, extra['fixtures'])
print('seeded', con.execute('SELECT COUNT(*) FROM facts').fetchone()[0], 'fact rows for', len(extra['fixtures']), 'fixture records into data/records.db')
