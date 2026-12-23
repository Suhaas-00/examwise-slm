"""E2.2-E2.4: Guards, cache, and audit tests (GD-01..06, CA-01..05, AU-01) (tests first)."""
import random
import pytest
import conftest_paths
from conftest_paths import SPEC
from elig.guards import check_decide_output, check_aggregate_output, NEUTRAL_FAILURE_TEXT, GuardError
from elig.cache import ResultCache
from elig.audit import AuditLog
from elig import prompts as P


def test_gd01_hallucinated_number_blocked():
    prompt = P.decide_prompt(SPEC, 'R01-MSE-ATT-75', {'course_record.course_attendance_percentage_last_working_day': 70}, True)
    with pytest.raises(GuardError, match='hallucinated_number'):
        check_decide_output({'clause': 'R01-MSE-ATT-75', 'verdict': 'NOT_ELIGIBLE', 'missing': [], 'explanation': '70 is below 99.'}, prompt, 'R01-MSE-ATT-75')


def test_gd02_hallucinated_clause_id_blocked():
    prompt = P.decide_prompt(SPEC, 'R01-MSE-ATT-75', {'course_record.course_attendance_percentage_last_working_day': 70}, True)
    with pytest.raises(GuardError, match='hallucinated_clause'):
        check_decide_output({'clause': 'R01-MSE-ATT-75', 'verdict': 'NOT_ELIGIBLE', 'missing': [], 'explanation': 'Per R99-FAKE-ID failed.'}, prompt, 'R01-MSE-ATT-75')


def test_gd03_clause_mismatch_blocked():
    prompt = P.decide_prompt(SPEC, 'R01-MSE-ATT-75', {}, True)
    with pytest.raises(GuardError, match='clause_mismatch'):
        check_decide_output({'clause': 'R06-MSE-HALLTICKET', 'verdict': 'ELIGIBLE', 'missing': [], 'explanation': 'ok'}, prompt, 'R01-MSE-ATT-75')


def test_gd05_verdict_outside_enum_blocked():
    prompt = P.decide_prompt(SPEC, 'R01-MSE-ATT-75', {}, True)
    with pytest.raises(GuardError, match='invalid_verdict'):
        check_decide_output({'clause': 'R01-MSE-ATT-75', 'verdict': 'MAYBE', 'missing': [], 'explanation': 'ok'}, prompt, 'R01-MSE-ATT-75')


def test_gd04_and_gd06_property_200_random_outputs_and_no_retry():
    from elig.session import SessionStore
    from elig.orchestrator import Orchestrator

    class _DummyStore:
        data_kind = 'SYNTHETIC_DEMO'
        def registered_courses(self, sid, sem): return ['CS301']
        def lookup(self, sid, sem, course):
            return type('Lk', (), {'found': True, 'facts': {'course_record.course_attendance_percentage_last_working_day': 80}, 'as_of': '2026-01-01', 'data_kind': 'SYNTHETIC_DEMO', 'snapshot_sha256': 'h'})()

    rng = random.Random(42)
    allowed_model_texts = set()
    for i in range(200):
        bad_num = rng.choice(['75', '999'])
        d_text = f'Attendance checked {bad_num}.'
        a_text = f'Summary {bad_num}.'
        allowed_model_texts.add(a_text)
        calls = []

        class _RandModel:
            def generate(self, system, user, schema):
                calls.append(system)
                if system == P.SYS_EXTRACT:
                    return P.json_out({'intent': 'check_eligibility', 'student_id': None, 'course': 'CS301', 'semester': '2025-ODD', 'topic': 'mse_eligibility', 'clause_ids': [], 'reply': None})
                if system == P.SYS_DECIDE:
                    cid = schema['properties']['clause']['enum'][0]
                    return P.json_out({'clause': cid, 'verdict': 'ELIGIBLE', 'missing': [], 'explanation': d_text})
                return P.json_out({'verdict': 'ELIGIBLE', 'clauses': ['R01-MSE-ATT-75'], 'missing': [], 'referral': [], 'explanation': a_text})

        cache = ResultCache()
        sessions = SessionStore()
        sess = sessions.create('SYN-0001', 'SYNTHETIC_DEMO', '2025-ODD')
        orch = Orchestrator(_RandModel(), SPEC, _DummyStore(), sessions, cache=cache, model_sha256='m1', rules_version='v1')
        res = orch.handle_turn(sess.session_id, 'MSE CS301')
        # GD-04: visible text is byte-equal to model text or neutral failure text
        assert res['text'] in allowed_model_texts or res['text'] == NEUTRAL_FAILURE_TEXT
        # GD-06: if blocked, model was NOT called twice for the same DECIDE prompt
        assert calls.count(P.SYS_DECIDE) <= len(SPEC['topics']['mse_eligibility']['clauses'])
        # CA-05: a blocked output is never written to the cache
        for v in cache._store.values():
            assert '999' not in v


def test_ca01_to_ca04_cache_hit_invalidation_and_no_pii():
    c = ResultCache()
    k1 = c.make_key('SYS', 'PROMPT_FACTS', 'm1', 'v1', 'pf1')
    assert c.get(k1) is None
    c.put(k1, '{"verdict":"ELIGIBLE"}')
    assert c.get(k1) == '{"verdict":"ELIGIBLE"}'
    # CA-02: model_sha256 change -> miss
    assert c.get(c.make_key('SYS', 'PROMPT_FACTS', 'm2', 'v1', 'pf1')) is None
    # CA-03: rules_version change -> miss
    assert c.get(c.make_key('SYS', 'PROMPT_FACTS', 'm1', 'v2', 'pf1')) is None
    # CA-04: no student id/name/question text in keys or values
    for k, v in c._store.items():
        assert 'SYN-0001' not in k and 'SYN-0001' not in v


def test_au01_audit_row_fields(tmp_path):
    au = AuditLog(tmp_path / 'audit.jsonl')
    row = au.record(
        session_id='s1', actor_id='SYN-0001', actor_role='student',
        data_kind='SYNTHETIC_DEMO', as_of='2026-01-01', snapshot_sha256='snap1',
        rules_version='v1', model_sha256='m1', prompt_format_version='pf1',
        question='MSE CS301', outcome='verdict', result={'verdict': 'ELIGIBLE'},
    )
    for req in ('rules_version', 'model_sha256', 'prompt_format_version', 'data_kind', 'as_of', 'snapshot_sha256', 'outcome'):
        assert req in row
