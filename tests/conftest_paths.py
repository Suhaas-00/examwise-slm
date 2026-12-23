import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig.common import load_spec, load_json

SPEC = load_spec(ROOT / 'spec')
GOLD = load_json(ROOT / 'spec' / 'test.json')
EXTRA = load_json(ROOT / 'spec' / 'test_extra.json')
QUESTIONS = load_json(ROOT / 'spec' / 'questions.json')
SCHEMA = load_json(ROOT / 'spec' / 'record_schema.json')
