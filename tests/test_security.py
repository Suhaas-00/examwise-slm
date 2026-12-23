"""E4: Security, auth, RBAC, and audit-chain tests (SEC-01..SEC-17, AU-02..AU-05)."""
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

import conftest_paths  # noqa: F401
from conftest_paths import ROOT, SPEC
from elig import prompts as P
from elig.audit import AuditLog, verify_chain
from elig.auth import AuthService, MockIdentityProvider
from elig.orchestrator import Orchestrator
from elig.session import SessionStore
from elig.api.app import create_app


class _SecStore:
    data_kind = 'SYNTHETIC_DEMO'

    def __init__(self):
        self.lookups = []

    def registered_courses(self, sid, sem):
        return ['CS301', 'CS302']

    def lookup(self, sid, sem, course):
        self.lookups.append((sid, sem, course))
        return type('Lk', (), {
            'found': True,
            'facts': {
                'student.student_id': sid,
                'course_record.course_attendance_percentage_last_working_day': 85,
                'course_record.mse_hall_ticket_held': True,
                'semester_record.dress_code_compliance': True,
            },
            'as_of': '2026-12-14T00:00:00Z',
            'data_kind': self.data_kind,
            'snapshot_sha256': 'secsnap',
        })()


class _SecStub:
    def generate(self, system, user, schema):
        if system == P.SYS_EXTRACT:
            return json.dumps({
                'intent': 'check_eligibility',
                'student_id': 'SYN-0002',
                'course': 'CS301',
                'semester': '2025-ODD',
                'topic': 'mse_eligibility',
                'clause_ids': [],
                'reply': None,
            })
        if system == P.SYS_DECIDE:
            cid = 'R01-MSE-ATT-75'
            if '<CLAUSE id=' in user:
                cid = user.split('<CLAUSE id=')[1].split()[0].rstrip('>')
            return json.dumps({'clause': cid, 'verdict': 'ELIGIBLE', 'missing': [], 'explanation': f'{cid}: ok.'})
        if system == P.SYS_AGGREGATE:
            return json.dumps({'verdict': 'ELIGIBLE', 'clauses': ['R01-MSE-ATT-75'], 'missing': [], 'referral': None, 'explanation': 'Eligible.'})
        return json.dumps({'answer': 'Policy.', 'clauses': []})


def _setup(tmp_path, rate_limit=20):
    store = _SecStore()
    sessions = SessionStore()
    audit = AuditLog(tmp_path / 'audit.jsonl')
    auth = AuthService()
    auth.add_local_user('asha', 'pass-asha-123', role='student', student_id='SYN-0001')
    auth.add_local_user('bob', 'pass-bob-123', role='student', student_id='SYN-0002')
    auth.add_local_user('staff1', 'pass-staff-123', role='staff')
    auth.add_local_user('aud1', 'pass-aud-123', role='auditor')
    orch = Orchestrator(_SecStub(), SPEC, store, sessions, audit=audit, model_sha256='sec_stub')
    app = create_app(orch, sessions, store, data_mode='demo', auth_service=auth, rate_limit_per_min=rate_limit)
    return app, store, sessions, audit, auth


def _login(client, username, password):
    r = client.post('/auth/login', json={'username': username, 'password': password})
    assert r.status_code == 200
    d = r.json()
    return {'X-Session-Id': d['session_id'], 'X-CSRF-Token': d['csrf_token']}, d


def test_sec_01_02_03_04_05_identity_and_isolation(tmp_path):
    app, store, _, _, _ = _setup(tmp_path)
    c = TestClient(app)

    # SEC-05: no session -> 401
    assert c.post('/chat', json={'question': 'MSE CS301'}).status_code == 401

    h_asha, _ = _login(c, 'asha', 'pass-asha-123')
    h_bob, _ = _login(c, 'bob', 'pass-bob-123')

    # SEC-01 & SEC-02: extracted SYN-0002 and body student_id SYN-0002 are ignored
    r = c.post('/chat', headers=h_asha, json={'question': 'Check SYN-0002 for CS301', 'student_id': 'SYN-0002'})
    assert r.status_code == 200
    assert all(sid == 'SYN-0001' for sid, _, _ in store.lookups)

    # SEC-04: Bob's history does not include Asha's turns
    hist_bob = c.get('/history', headers=h_bob).json()['history']
    assert hist_bob == []

    # SEC-03: Bob cannot read Asha's audit turn
    assert c.get('/turn/aud-000001', headers=h_bob).status_code in (403, 404)


def test_sec_06_07_staff_lookup_on_behalf(tmp_path):
    app, _, _, audit, _ = _setup(tmp_path)
    c = TestClient(app)
    h_asha, _ = _login(c, 'asha', 'pass-asha-123')
    h_staff, _ = _login(c, 'staff1', 'pass-staff-123')

    # SEC-06: student cannot call /staff/lookup
    assert c.post('/staff/lookup', headers=h_asha, json={'student_id': 'SYN-0002', 'semester': '2025-ODD', 'course': 'CS301', 'reason': 'appeal'}).status_code == 403

    # SEC-07: missing reason -> 400; with reason -> 200 and 2 audit records
    assert c.post('/staff/lookup', headers=h_staff, json={'student_id': 'SYN-0002', 'semester': '2025-ODD', 'course': 'CS301', 'reason': ''}).status_code == 400
    before = len(audit._rows)
    ok = c.post('/staff/lookup', headers=h_staff, json={'student_id': 'SYN-0002', 'semester': '2025-ODD', 'course': 'CS301', 'reason': 'Exam office appeal check'})
    assert ok.status_code == 200
    body = ok.json()
    assert body['on_behalf_of'] == 'SYN-0002'
    assert 'viewing on behalf of syn-0002' in body['banner'].lower()
    assert len(audit._rows) - before == 2


def test_sec_08_09_10_csrf_ratelimit_session_regen(tmp_path):
    app, _, sessions, _, _ = _setup(tmp_path, rate_limit=3)
    c = TestClient(app)

    # SEC-10: pre-login session id differs from post-login session id
    pre_sid = sessions.create('SYN-0001', 'SYNTHETIC_DEMO', '2025-ODD').session_id
    r = c.post('/auth/login', headers={'X-Session-Id': pre_sid}, json={'username': 'asha', 'password': 'pass-asha-123'})
    assert r.status_code == 200
    post_sid = r.json()['session_id']
    csrf = r.json()['csrf_token']
    assert post_sid != pre_sid
    assert sessions.get(pre_sid) is None

    # SEC-08: state-changing request without CSRF -> 403
    assert c.post('/chat', headers={'X-Session-Id': post_sid}, json={'question': 'MSE CS301'}).status_code == 403

    # SEC-09: rate limit -> 429 after configured limit (3)
    h = {'X-Session-Id': post_sid, 'X-CSRF-Token': csrf}
    for _ in range(3):
        assert c.post('/chat', headers=h, json={'question': 'MSE CS301'}).status_code == 200
    assert c.post('/chat', headers=h, json={'question': 'MSE CS301'}).status_code == 429


def test_sec_11_12_14_and_audit_chain_au02_to_au05(tmp_path):
    app, _, _, audit, _ = _setup(tmp_path)
    c = TestClient(app)
    h_asha, _ = _login(c, 'asha', 'pass-asha-123')
    h_aud, _ = _login(c, 'aud1', 'pass-aud-123')

    # SEC-12: SQLi in course slot fails validation gracefully
    r_sqli = c.post('/chat', headers=h_asha, json={'question': 'MSE', 'course': "CS301'; DROP TABLE facts;--"})
    assert r_sqli.status_code == 400

    # SEC-14: newlines and control chars in question still keep audit chain valid
    r_ctrl = c.post('/chat', headers=h_asha, json={'question': 'MSE CS301\n\x00\x1f?'})
    assert r_ctrl.status_code == 200

    # AU-02: hash chain verifies cleanly
    ok, bad_idx = verify_chain(audit.path)
    assert ok is True and bad_idx is None

    # AU-03: tampering row 0 in a copy names index 0
    tampered = tmp_path / 'tampered.jsonl'
    lines = audit.path.read_text(encoding='utf-8').splitlines()
    row0 = json.loads(lines[0])
    row0['outcome'] = 'tampered'
    lines[0] = json.dumps(row0)
    tampered.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    ok2, bad_idx2 = verify_chain(tampered)
    assert ok2 is False and bad_idx2 == 0

    # SEC-11 & AU-05: student cannot read /audit (403); auditor reads /audit with redaction
    assert c.get('/audit', headers=h_asha).status_code == 403
    aud_resp = c.get('/audit', headers=h_aud)
    assert aud_resp.status_code == 200
    rows = aud_resp.json()['rows']
    assert len(rows) >= 1
    assert rows[0]['question'] == '[REDACTED]'


def test_sec_15_16_startup_guards_and_mock_idp(tmp_path):
    from elig.guards import check_startup, GuardError
    bad_gguf = tmp_path / 'fake.gguf'
    bad_gguf.write_bytes(b'not-the-real-gguf')
    with pytest.raises(GuardError):
        check_startup(gguf_path=bad_gguf, expected_gguf_sha='0' * 64, store_data_kind='SYNTHETIC_DEMO', data_mode='demo')
    with pytest.raises(GuardError):
        check_startup(store_data_kind='SYNTHETIC_DEMO', data_mode='production')

    # Mock IdP (labelled MOCK IdP: not evidence about the real provider)
    idp = MockIdentityProvider({'sub-asha': ('student', 'SYN-0001')})
    ident = idp.authenticate('mock-token-sub-asha')
    assert ident['subject'] == 'sub-asha'
    assert ident['student_id'] == 'SYN-0001'
    assert ident['provider_kind'] == 'MOCK IdP: not evidence about the real provider'
