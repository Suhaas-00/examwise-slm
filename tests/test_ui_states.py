"""E3: Web UI tests UI-01..UI-10 (tests first)."""
import json
import re
import socket
import threading
import time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

import conftest_paths  # noqa: F401
from conftest_paths import ROOT, SPEC
from elig import prompts as P
from elig.audit import AuditLog
from elig.guards import NEUTRAL_FAILURE_TEXT
from elig.orchestrator import Orchestrator
from elig.session import SessionStore
from elig.api.app import create_app


class _UiFactStore:
    def __init__(self, data_kind='SYNTHETIC_DEMO', null_attendance=False):
        self.data_kind = data_kind
        self.null_attendance = null_attendance

    def registered_courses(self, sid, sem):
        return ['CS301', 'CS302']

    def lookup(self, sid, sem, course):
        att = None if self.null_attendance else 95
        return type('Lk', (), {
            'found': True,
            'facts': {
                'student.student_id': sid,
                'course_record.course_attendance_percentage_last_working_day': att,
                'course_record.overall_attendance_percentage_last_working_day': 92,
                'course_record.cia_percentage': 80,
                'course_record.mse_hall_ticket_held': True,
                'semester_record.dress_code_compliance': True,
            },
            'as_of': '2026-12-13T10:00:00Z',
            'data_kind': self.data_kind,
            'snapshot_sha256': 'uisnap1234',
        })()


class _UiStubModel:
    def __init__(self, force_not_eligible=False, force_fail=False):
        self.force_not_eligible = force_not_eligible
        self.force_fail = force_fail

    def generate(self, system, user, schema):
        if system == P.SYS_EXTRACT:
            return json.dumps({
                'intent': 'check_eligibility',
                'student_id': None,
                'course': 'CS301',
                'semester': '2025-ODD',
                'topic': 'mse_eligibility',
                'clause_ids': [],
                'reply': None,
            })
        if system == P.SYS_DECIDE:
            if self.force_fail:
                return 'NOT_JSON'
            m = re.search(r'<CLAUSE id=([^\s>]+)', user)
            cid = m.group(1) if m else 'R01-MSE-ATT-75'
            if self.force_not_eligible and cid == 'R01-MSE-ATT-75':
                return json.dumps({
                    'clause': cid,
                    'verdict': 'NOT_ELIGIBLE',
                    'missing': [],
                    'explanation': f'{cid}: stub marked not eligible despite 95.',
                })
            return json.dumps({
                'clause': cid,
                'verdict': 'ELIGIBLE',
                'missing': [],
                'explanation': f'{cid}: satisfied.',
            })
        if system == P.SYS_AGGREGATE:
            if self.force_not_eligible:
                return json.dumps({
                    'verdict': 'NOT_ELIGIBLE',
                    'clauses': ['R01-MSE-ATT-75'],
                    'missing': [],
                    'referral': None,
                    'explanation': 'Not eligible per SLM output.',
                })
            return json.dumps({
                'verdict': 'ELIGIBLE',
                'clauses': ['R01-MSE-ATT-75', 'R06-MSE-HALLTICKET', 'R07-EXAM-DRESS'],
                'missing': [],
                'referral': None,
                'explanation': 'Eligible per SLM output.',
            })
        return json.dumps({'answer': 'Policy answer.', 'clauses': ['R10-ESE-ATT-SHORTAGE-FINE']})


def _make_app(tmp_path, data_mode='demo', null_attendance=False, force_not_eligible=False, force_fail=False):
    kind = 'SYNTHETIC_DEMO' if data_mode == 'demo' else 'OFFICIAL'
    store = _UiFactStore(data_kind=kind, null_attendance=null_attendance)
    sessions = SessionStore()
    audit = AuditLog(tmp_path / 'audit.db')
    orch = Orchestrator(
        _UiStubModel(force_not_eligible=force_not_eligible, force_fail=force_fail),
        SPEC,
        store,
        sessions,
        audit=audit,
        model_sha256='stub_ui_sha',
    )
    return create_app(orch, sessions, store, data_mode=data_mode), sessions


def test_ui_01_demo_banner_every_page(tmp_path):
    app, sessions = _make_app(tmp_path, data_mode='demo')
    sid = sessions.create('SYN-0001', 'SYNTHETIC_DEMO', '2025-ODD').session_id
    c = TestClient(app)
    for path in ('/', '/record', '/history'):
        r = c.get(path, headers={'X-Session-Id': sid, 'Accept': 'text/html'})
        assert r.status_code == 200
        assert 'SYNTHETIC DEMONSTRATION DATA - NOT OFFICIAL RECORDS' in r.text
        assert 'data-dismiss-banner' not in r.text


def test_ui_02_official_mode_badge_no_banner(tmp_path):
    app, sessions = _make_app(tmp_path, data_mode='production')
    sid = sessions.create('S1001', 'OFFICIAL', '2025-ODD').session_id
    c = TestClient(app)
    r = c.get('/', headers={'X-Session-Id': sid})
    assert r.status_code == 200
    assert 'SYNTHETIC DEMONSTRATION DATA - NOT OFFICIAL RECORDS' not in r.text
    assert 'Official record - as of' in r.text


def test_ui_03_verdict_fidelity_no_recompute(tmp_path):
    app, sessions = _make_app(tmp_path, data_mode='demo', force_not_eligible=True)
    sid = sessions.create('SYN-0001', 'SYNTHETIC_DEMO', '2025-ODD').session_id
    c = TestClient(app)
    chat = c.post('/chat', headers={'X-Session-Id': sid}, json={'question': 'Can I write MSE for CS301?'})
    assert chat.status_code == 200
    # Parse SSE result event
    result_payload = None
    lines = chat.text.splitlines()
    for i, ln in enumerate(lines):
        if ln in ('event: result', 'event: error') and i + 1 < len(lines) and lines[i + 1].startswith('data: '):
            result_payload = json.loads(lines[i + 1][6:])
    assert result_payload is not None
    assert result_payload['verdict'] == 'NOT_ELIGIBLE'
    r = c.post('/ui/result-card', headers={'X-Session-Id': sid}, json=result_payload)
    assert r.status_code == 200
    assert 'NOT ELIGIBLE' in r.text
    assert 'stub marked not eligible despite 95.' in r.text


def test_ui_04_null_fact_rendered_as_unavailable_never_zero(tmp_path):
    app, sessions = _make_app(tmp_path, data_mode='demo', null_attendance=True)
    sid = sessions.create('SYN-0001', 'SYNTHETIC_DEMO', '2025-ODD').session_id
    c = TestClient(app)
    r = c.get('/record', headers={'X-Session-Id': sid})
    assert r.status_code == 200
    assert 'Not available in your record' in r.text
    assert 'bar-unavailable' in r.text
    assert 'data-value="0"' not in r.text


def test_ui_08_failure_card_has_no_verdict_element(tmp_path):
    app, sessions = _make_app(tmp_path, data_mode='demo', force_fail=True)
    sid = sessions.create('SYN-0001', 'SYNTHETIC_DEMO', '2025-ODD').session_id
    c = TestClient(app)
    chat = c.post('/chat', headers={'X-Session-Id': sid}, json={'question': 'Can I write MSE for CS301?'})
    assert chat.status_code == 200
    result_payload = None
    lines = chat.text.splitlines()
    for i, ln in enumerate(lines):
        if ln in ('event: result', 'event: error') and i + 1 < len(lines) and lines[i + 1].startswith('data: '):
            result_payload = json.loads(lines[i + 1][6:])
    assert result_payload is not None
    assert result_payload['kind'] == 'error'
    r = c.post('/ui/result-card', headers={'X-Session-Id': sid}, json=result_payload)
    assert r.status_code == 200
    assert NEUTRAL_FAILURE_TEXT in r.text
    assert 'ticket' in r.text.lower()
    assert 'data-verdict=' not in r.text
    assert 'verdict-chip' not in r.text


def test_ui_09_demo_mode_hides_print_and_export(tmp_path):
    app, sessions = _make_app(tmp_path, data_mode='demo')
    sid = sessions.create('SYN-0001', 'SYNTHETIC_DEMO', '2025-ODD').session_id
    c = TestClient(app)
    r = c.get('/', headers={'X-Session-Id': sid})
    assert r.status_code == 200
    assert 'data-action="print"' not in r.text
    assert 'data-action="export"' not in r.text
    css = (ROOT / 'web' / 'static' / 'app.css').read_text(encoding='utf-8')
    assert '@media print' in css
    assert 'body.mode-demo' in css


def test_ui_10_neutral_threshold_marker_and_no_threshold_logic_in_ui():
    app_js = (ROOT / 'web' / 'static' / 'app.js').read_text(encoding='utf-8')
    rec_html = (ROOT / 'web' / 'templates' / 'record.html').read_text(encoding='utf-8')
    assert 'threshold-marker' in rec_html
    allow_file = ROOT / 'spec' / 'golden' / 'ui_numeric_allowlist.txt'
    allow = set()
    if allow_file.exists():
        for ln in allow_file.read_text(encoding='utf-8').splitlines():
            s = ln.strip()
            if s and not s.startswith('#'):
                allow.add(s.split('#')[0].strip())
    pat = re.compile(r'(>=|<=|<|>)\s*[0-9]+')
    for folder in (ROOT / 'web', ROOT / 'src' / 'elig' / 'api'):
        for p in folder.rglob('*'):
            if p.is_file() and p.suffix in ('.py', '.js', '.html', '.css'):
                rel = p.relative_to(ROOT).as_posix()
                for idx, line in enumerate(p.read_text(encoding='utf-8').splitlines(), 1):
                    if pat.search(line):
                        key = f'{rel}:{idx}'
                        assert key in allow, f'Disallowed numeric comparison in UI/API: {key}: {line.strip()}'
    assert 'ELIGIBLE' not in app_js  # JS never computes or switches on verdict thresholds


def _free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def _start_server(app):
    import uvicorn
    port = _free_port()
    config = uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning')
    server = uvicorn.Server(config)
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    for _ in range(50):
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=0.2):
                break
        except OSError:
            time.sleep(0.1)
    return server, f'http://127.0.0.1:{port}'


@pytest.mark.browser
def test_ui_05_06_07_browser_keyboard_a11y_and_aria_live(tmp_path):
    from playwright.sync_api import sync_playwright

    app, _ = _make_app(tmp_path, data_mode='demo')
    server, url = _start_server(app)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.goto(url, wait_until='networkidle')

            # UI-06: basic accessibility structure
            assert page.get_attribute('html', 'lang') == 'en'
            assert page.locator('main').count() == 1
            live = page.locator('[aria-live="polite"]')
            assert live.count() >= 1

            # UI-05: keyboard reachability + chip operation
            q_input = page.locator('#question-input')
            q_input.focus()
            assert page.evaluate('document.activeElement.id') == 'question-input'
            chip = page.locator('.suggestion-chip').first
            chip.focus()
            assert page.evaluate("document.activeElement.classList.contains('suggestion-chip')")
            chip.press('Enter')
            assert q_input.input_value() != ''

            # UI-07: submit and verify aria-live updates with streamed result
            page.locator('#send-btn').click()
            page.wait_for_selector('.result-card', timeout=10000)
            assert 'ELIGIBLE' in page.locator('#result-region').inner_text()
            browser.close()
    finally:
        server.should_exit = True
