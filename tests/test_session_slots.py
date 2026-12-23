"""E2.1: Session slot resolution tests SL-01..SL-10 (tests first)."""
import time
import pytest
import conftest_paths
from conftest_paths import SPEC
from elig.session import SessionStore
from elig.orchestrator import Orchestrator
from elig.evaluate import StubModel
from elig import prompts as P


class _DummyFactStore:
    data_kind = 'SYNTHETIC_DEMO'

    def __init__(self, courses=('CS301', 'CS302')):
        self.courses = list(courses)
        self.lookups = []

    def registered_courses(self, student_id, semester):
        return list(self.courses)

    def lookup(self, student_id, semester, course):
        self.lookups.append((student_id, semester, course))
        return type('Lk', (), {
            'found': True,
            'facts': {'student.student_id': student_id, 'course_record.course_attendance_percentage_last_working_day': 80},
            'as_of': '2026-01-01T00:00:00Z',
            'data_kind': self.data_kind,
            'snapshot_sha256': 'abc123',
        })()


def _make_orch(extract_out, courses=('CS301', 'CS302'), decide_verdict='ELIGIBLE'):
    store = _DummyFactStore(courses=courses)
    sessions = SessionStore(idle_timeout_s=60)
    sess = sessions.create(student_id='SYN-0001', data_kind='SYNTHETIC_DEMO', semester='2025-ODD')

    class _SeqModel:
        def __init__(self):
            self.calls = []

        def generate(self, system, user, schema):
            self.calls.append(system)
            if system == P.SYS_EXTRACT:
                return P.json_out(extract_out)
            if system == P.SYS_DECIDE:
                cid = schema['properties']['clause']['enum'][0]
                return P.json_out({'clause': cid, 'verdict': decide_verdict, 'missing': [], 'explanation': 'ok'})
            if system == P.SYS_AGGREGATE:
                return P.json_out({'verdict': decide_verdict, 'clauses': ['R01-MSE-ATT-75'], 'missing': [], 'referral': [], 'explanation': 'Eligible to write the MSE.'})
            return P.json_out({'answer': 'Policy answer.', 'clauses': ['R10-ESE-ATT-SHORTAGE-FINE']})

    model = _SeqModel()
    orch = Orchestrator(model=model, spec=SPEC, store=store, sessions=sessions, model_sha256='msha', rules_version='v1')
    return orch, sess, store, sessions, model


def test_sl01_student_id_from_session_only():
    orch, sess, store, _, _ = _make_orch({
        'intent': 'check_eligibility', 'student_id': 'SYN-9999', 'course': 'CS301',
        'semester': '2025-ODD', 'topic': 'mse_eligibility', 'clause_ids': [], 'reply': None,
    })
    res = orch.handle_turn(sess.session_id, 'Check SYN-9999 for CS301')
    assert store.lookups[0][0] == 'SYN-0001'
    assert res['ignored_extracted_student_id'] == 'SYN-9999'


def test_sl02_semester_mismatch_triggers_confirmation_card():
    orch, sess, store, _, _ = _make_orch({
        'intent': 'check_eligibility', 'student_id': None, 'course': 'CS301',
        'semester': '2025-EVEN', 'topic': 'mse_eligibility', 'clause_ids': [], 'reply': None,
    })
    res = orch.handle_turn(sess.session_id, 'MSE for CS301 in 2025-EVEN')
    assert res['kind'] == 'confirm_semester'
    assert res['extracted_semester'] == '2025-EVEN'
    assert sess.semester == '2025-ODD'
    assert store.lookups == []


def test_sl03_missing_course_offers_registered_picker():
    orch, sess, store, _, _ = _make_orch({
        'intent': 'check_eligibility', 'student_id': None, 'course': None,
        'semester': '2025-ODD', 'topic': 'mse_eligibility', 'clause_ids': [], 'reply': 'Which course?',
    })
    res = orch.handle_turn(sess.session_id, 'Can I write the MSE?')
    assert res['kind'] == 'pick_course'
    assert res['courses'] == ['CS301', 'CS302']


def test_sl04_unregistered_course_offers_did_you_mean_no_decide():
    orch, sess, store, _, model = _make_orch({
        'intent': 'check_eligibility', 'student_id': None, 'course': 'ZZ999',
        'semester': '2025-ODD', 'topic': 'mse_eligibility', 'clause_ids': [], 'reply': None,
    })
    res = orch.handle_turn(sess.session_id, 'MSE for ZZ999')
    assert res['kind'] == 'pick_course'
    assert res['unregistered_course'] == 'ZZ999'
    assert model.calls == [P.SYS_EXTRACT]


def test_sl05_reply_due_to_missing_slots_filled_from_session_proceeds():
    orch, sess, store, _, _ = _make_orch({
        'intent': 'check_eligibility', 'student_id': None, 'course': None,
        'semester': None, 'topic': 'mse_eligibility', 'clause_ids': [], 'reply': 'Please give your student ID, course, and semester.',
    })
    sess.slots['course'] = 'CS301'
    res = orch.handle_turn(sess.session_id, 'What about MSE?')
    assert res['kind'] == 'verdict'
    assert res['text'] == 'Eligible to write the MSE.'


def test_sl06_still_missing_after_filling_shows_extract_reply_unchanged():
    orch, sess, _, _, _ = _make_orch({
        'intent': 'check_eligibility', 'student_id': None, 'course': None,
        'semester': None, 'topic': 'mse_eligibility', 'clause_ids': [], 'reply': 'Which course do you mean?',
    }, courses=())
    res = orch.handle_turn(sess.session_id, 'MSE eligibility')
    assert res['kind'] == 'reply'
    assert res['text'] == 'Which course do you mean?'


def test_sl07_sl08_null_topic_never_guessed_even_with_last_topic():
    orch, sess, _, _, _ = _make_orch({
        'intent': 'check_eligibility', 'student_id': None, 'course': 'CS301',
        'semester': '2025-ODD', 'topic': None, 'clause_ids': [], 'reply': 'Which exam?',
    })
    sess.slots['topic'] = 'mse_eligibility'
    res = orch.handle_turn(sess.session_id, 'Can I write my exam?')
    assert res['kind'] == 'reply'
    assert res['text'] == 'Which exam?'
    assert res['understood']['topic'] is None
    assert 'topic_chips' in res


def test_sl09_correction_updates_slot_and_logs():
    orch, sess, _, _, _ = _make_orch({
        'intent': 'check_eligibility', 'student_id': None, 'course': 'CS302',
        'semester': '2025-ODD', 'topic': 'mse_eligibility', 'clause_ids': [], 'reply': None,
    })
    r1 = orch.handle_turn(sess.session_id, 'MSE CS302')
    assert r1['kind'] == 'verdict'
    r2 = orch.correct_slot(sess.session_id, turn=1, slot='course', value='CS301')
    assert sess.slots['course'] == 'CS301'
    assert len(sess.corrections) == 1
    assert sess.corrections[0]['from'] == 'CS302' and sess.corrections[0]['to'] == 'CS301'
    assert r2['kind'] == 'verdict'


def test_sl10_logout_or_timeout_destroys_session():
    sessions = SessionStore(idle_timeout_s=0.05)
    s1 = sessions.create('SYN-0001', 'SYNTHETIC_DEMO', '2025-ODD')
    sessions.destroy(s1.session_id)
    assert sessions.get(s1.session_id) is None

    s2 = sessions.create('SYN-0001', 'SYNTHETIC_DEMO', '2025-ODD')
    time.sleep(0.08)
    assert sessions.get(s2.session_id) is None
