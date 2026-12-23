"""E0.4: Schema enum tests ES-01..ES-05 (tests first)."""
import json
import pytest
from conftest_paths import ROOT, SPEC
from elig import prompts as P
from elig.runtime import parse, ModelOutputError


def _validate(val, schema):
    if 'enum' in schema:
        assert val in schema['enum'], f'{val!r} not in enum {schema["enum"]}'
    t = schema.get('type')
    if t is not None:
        allowed = t if isinstance(t, list) else [t]
        type_ok = (
            ('null' in allowed and val is None)
            or ('string' in allowed and isinstance(val, str))
            or ('object' in allowed and isinstance(val, dict))
            or ('array' in allowed and isinstance(val, list))
            or ('boolean' in allowed and isinstance(val, bool))
            or ('integer' in allowed and isinstance(val, int) and not isinstance(val, bool))
            or ('number' in allowed and isinstance(val, (int, float)) and not isinstance(val, bool))
        )
        assert type_ok, f'{val!r} does not match type {allowed}'
    if isinstance(val, dict):
        for req in schema.get('required', []):
            assert req in val, f'missing required key {req}'
        for k, prop in schema.get('properties', {}).items():
            if k in val:
                _validate(val[k], prop)
    if isinstance(val, list) and 'items' in schema:
        for item in val:
            _validate(item, schema['items'])


def test_es01_extract_schema_topic_enum():
    s = P.extract_schema(SPEC)
    expected = set(SPEC['topics'].keys()) | {None}
    assert set(s['properties']['topic']['enum']) == expected


def test_es02_extract_schema_clause_ids_enum():
    s = P.extract_schema(SPEC)
    expected = {r['clause_id'] for r in SPEC['rules_raw']}
    assert set(s['properties']['clause_ids']['items']['enum']) == expected


def test_es03_train_and_val_validate_against_schemas():
    ex_schema = P.extract_schema(SPEC)
    for fname in ('train.jsonl', 'val.jsonl'):
        with open(ROOT / 'data' / fname, encoding='utf-8') as f:
            for line_no, line in enumerate(f, 1):
                row = json.loads(line)
                sysm = row['messages'][0]['content']
                ans = json.loads(row['messages'][2]['content'])
                if sysm == P.SYS_EXTRACT:
                    _validate(ans, ex_schema)
                elif sysm == P.SYS_DECIDE:
                    _validate(ans, P.decide_schema(SPEC, ans['clause']))
                elif sysm == P.SYS_AGGREGATE:
                    _validate(ans, P.AGGREGATE_SCHEMA)
                elif sysm == P.SYS_POLICY:
                    _validate(ans, P.POLICY_SCHEMA)
                else:
                    raise AssertionError(f'Unknown system prompt in {fname}:{line_no}: {sysm}')


def test_es04_decide_schema_admits_exact_clause_only():
    for cid in P.all_clause_ids(SPEC):
        s = P.decide_schema(SPEC, cid)
        assert s['properties']['clause']['enum'] == [cid]
        _validate({'clause': cid, 'verdict': 'ELIGIBLE', 'missing': [], 'explanation': 'ok'}, s)
        with pytest.raises(AssertionError):
            _validate({'clause': 'WRONG-ID', 'verdict': 'ELIGIBLE', 'missing': [], 'explanation': 'ok'}, s)


def test_es05_parse_still_rejects_missing_keys():
    s = P.decide_schema(SPEC, 'R01-MSE-ATT-75')
    with pytest.raises(ModelOutputError):
        parse('{"clause": "R01-MSE-ATT-75"}', s)
