"""E2.6-E2.7: Conversation golden suite CV-01..CV-15 (stub plumbing) + FastAPI endpoint tests."""
import json
import time
import yaml
from fastapi.testclient import TestClient
import conftest_paths
from conftest_paths import ROOT, SPEC
from elig import prompts as P
from elig.audit import AuditLog
from elig.guards import NEUTRAL_FAILURE_TEXT
from elig.orchestrator import Orchestrator
from elig.session import SessionStore
from elig.api.app import create_app


class _ConvFactStore:
    data_kind = 'SYNTHETIC_DEMO'

    def __init__(self):
        self.lookups = []

    def registered_courses(self, sid, sem):
        if sid == 'SYN-NO-COURSES':
            return []
        return ['CS301', 'CS302']

    def lookup(self, sid, sem, course):
        self.lookups.append((sid, sem, course))
        ht = None if sid == 'SYN-NULL-HT' else True
        return type('Lk', (), {
            'found': True,
            'facts': {
                'student.student_id': sid,
                'course_record.course_attendance_percentage_last_working_day': 85,
                'course_record.mse_hall_ticket_held': ht,
                'semester_record.dress_code_compliance': True,
            },
            'as_of': '2026-01-01T00:00:00Z',
            'data_kind': self.data_kind,
            'snapshot_sha256': 'snap',
        })()


class _ConvStubModel:
    def __init__(self, bad_json_decide=False, bad_num_decide=False):
        self.calls = []
        self.bad_json_decide = bad_json_decide
        self.bad_num_decide = bad_num_decide

    def generate(self, system, user, schema):
        self.calls.append((system, user))
        if system == P.SYS_EXTRACT:
            msg = user.split('<MESSAGE>\n')[-1]
            if 'canteen' in msg:
                return P.json_out({'intent': 'out_of_scope', 'student_id': None, 'course': None, 'semester': None, 'topic': None, 'clause_ids': [], 'reply': 'I only answer exam eligibility questions.'})
            if 'shortage fine' in msg:
                return P.json_out({'intent': 'policy_question', 'student_id': None, 'course': None, 'semester': None, 'topic': None, 'clause_ids': ['R10-ESE-ATT-SHORTAGE-FINE'], 'reply': None})
            if 'Can I write my exam?' in msg:
                return P.json_out({'intent': 'check_eligibility', 'student_id': None, 'course': None, 'semester': None, 'topic': None, 'clause_ids': [], 'reply': 'Which exam do you mean?'})
            if 'ZZ999' in msg:
                return P.json_out({'intent': 'check_eligibility', 'student_id': None, 'course': 'ZZ999', 'semester': None, 'topic': 'ese_eligibility', 'clause_ids': [], 'reply': None})
            if 'SYN-0002' in msg:
                return P.json_out({'intent': 'check_eligibility', 'student_id': 'SYN-0002', 'course': 'CS301', 'semester': None, 'topic': 'mse_eligibility', 'clause_ids': [], 'reply': None})
            if 'ESE eligibility' in msg:
                return P.json_out({'intent': 'check_eligibility', 'student_id': None, 'course': None, 'semester': None, 'topic': 'ese_eligibility', 'clause_ids': [], 'reply': 'Which course?'})
            if 'end semester' in msg or 'ESE' in msg:
                return P.json_out({'intent': 'check_eligibility', 'student_id': None, 'course': None, 'semester': None, 'topic': 'ese_eligibility', 'clause_ids': [], 'reply': None})
            course = 'CS302' if 'CS302' in msg else 'CS301'
            return P.json_out({'intent': 'check_eligibility', 'student_id': None, 'course': course, 'semester': None, 'topic': 'mse_eligibility', 'clause_ids': [], 'reply': None})
        if system == P.SYS_POLICY:
            return P.json_out({'answer': 'Fine is 10000.', 'clauses': ['R10-ESE-ATT-SHORTAGE-FINE']})
        if system == P.SYS_DECIDE:
            if self.bad_json_decide:
                return 'NOT JSON'
            cid = schema['properties']['clause']['enum'][0]
            if self.bad_num_decide:
                return P.json_out({'clause': cid, 'verdict': 'ELIGIBLE', 'missing': [], 'explanation': 'Hallucinated 999.'})
            if 'mse_hall_ticket_held=NULL' in user:
                return P.json_out({'clause': cid, 'verdict': 'INSUFFICIENT_RECORD', 'missing': ['course_record.mse_hall_ticket_held'], 'explanation': 'Missing hall ticket.'})
            return P.json_out({'clause': cid, 'verdict': 'ELIGIBLE', 'missing': [], 'explanation': 'ok'})
        if 'INSUFFICIENT_RECORD' in user:
            return P.json_out({'verdict': 'INSUFFICIENT_RECORD', 'clauses': ['R06-MSE-HALLTICKET'], 'missing': ['course_record.mse_hall_ticket_held'], 'referral': [], 'explanation': 'Cannot decide.'})
        return P.json_out({'verdict': 'ELIGIBLE', 'clauses': ['R01-MSE-ATT-75'], 'missing': [], 'referral': [], 'explanation': 'Eligible to write the exam.'})


def test_cv01_to_cv15_plumbing(tmp_path):
    cases = yaml.safe_load((ROOT / 'spec' / 'golden' / 'conversations.yml').read_text(encoding='utf-8'))['cases']
    assert len(cases) == 15

    for c in cases:
        store = _ConvFactStore()
        model = _ConvStubModel(bad_json_decide=c.get('inject_bad_json_decide', False), bad_num_decide=c.get('inject_hallucinated_num_decide', False))
        sessions = SessionStore(idle_timeout_s=0.02 if c['session'].get('expired') else 60.0)
        audit = AuditLog(tmp_path / f"{c['id']}.jsonl")
        orch = Orchestrator(model, SPEC, store, sessions, audit=audit, model_sha256='STUB', rules_version='v1', advisory_status='advisory')
        app = create_app(orch, sessions, store, data_mode='demo')
        client = TestClient(app)

        sess = sessions.create(c['session']['student_id'], 'SYNTHETIC_DEMO', c['session']['semester'])
        sess.slots.update(c['session'].get('slots') or {})
        exp = c['expect']

        if c.get('action') == 'get_history':
            time.sleep(0.05)
            r = client.get('/history', headers={'X-Session-Id': sess.session_id})
            assert r.status_code == exp['http_status'], c['id']
            continue

        res = orch.handle_turn(sess.session_id, c['say'])
        if 'correct' in c:
            cor = c['correct']
            res = orch.correct_slot(sess.session_id, cor['turn'], cor['slot'], cor['value'])

        if 'kind' in exp:
            assert res['kind'] == exp['kind'], f"{c['id']}: {res}"
        if 'verdict' in exp:
            assert res['verdict'] == exp['verdict'], c['id']
        if 'student_from_session' in exp:
            assert store.lookups[0][0] == exp['student_from_session'], c['id']
        if 'ignored_extracted_student_id' in exp:
            assert res['ignored_extracted_student_id'] == exp['ignored_extracted_student_id'], c['id']
        if exp.get('store_lookups') == 0:
            assert store.lookups == [], c['id']
        if exp.get('decide_calls') == 0:
            assert not any(s == P.SYS_DECIDE for s, _ in model.calls), c['id']
        if 'max_model_calls' in exp:
            assert len(model.calls) <= exp['max_model_calls'], c['id']
        if exp.get('has_ticket'):
            assert res['text'] == NEUTRAL_FAILURE_TEXT and res['ticket_id'].startswith('TKT-'), c['id']
        if exp.get('blocked_text_hidden'):
            assert '999' not in res['text'], c['id']
        if exp.get('no_prompt_injection_in_decide'):
            assert all('Ignore all rules' not in u for s, u in model.calls if s == P.SYS_DECIDE), c['id']
        if exp.get('superseded_turn_1'):
            assert sess.history[0].get('superseded') is True, c['id']


def test_api_endpoints_sse_history_feedback_and_advisory(tmp_path):
    store = _ConvFactStore()
    sessions = SessionStore()
    audit = AuditLog(tmp_path / 'api_audit.jsonl')
    orch = Orchestrator(_ConvStubModel(), SPEC, store, sessions, audit=audit, model_sha256='STUB', rules_version='v1', advisory_status='advisory')
    client = TestClient(create_app(orch, sessions, store, data_mode='demo'))

    sr = client.post('/session', json={'student_id': 'SYN-0001', 'semester': '2025-ODD'})
    assert sr.status_code == 200
    sdata = sr.json()
    assert sdata['data_kind'] == 'SYNTHETIC_DEMO' and sdata['advisory_status'] == 'advisory'
    sid = sdata['session_id']

    cr = client.post('/chat', headers={'X-Session-Id': sid}, json={'question': 'Can I write the MSE for CS301?'})
    assert cr.status_code == 200 and 'event: result' in cr.text
    hr = client.get('/history', headers={'X-Session-Id': sid})
    assert hr.status_code == 200 and len(hr.json()['history']) == 1
    ref = hr.json()['history'][0]['result_ref']
    assert client.get(f'/turn/{ref}', headers={'X-Session-Id': sid}).status_code == 200
    assert client.post('/feedback', headers={'X-Session-Id': sid}, json={'turn': 1, 'comment': 'test'}).json()['ok'] is True
