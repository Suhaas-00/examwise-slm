"""E2.1-E2.4: Conversation orchestrator (slots, guards, cache, audit). Never writes eligibility text (P1) or sets topic (SL-08)."""
import json
from typing import Any, Callable
from . import prompts as P
from .audit import AuditLog
from .cache import ResultCache
from .guards import GuardError, NEUTRAL_FAILURE_TEXT, check_aggregate_output, check_decide_output
from .runtime import ModelOutputError, parse
from .session import SessionStore

PROMPT_FORMAT_VERSION = 'v1'


class Orchestrator:
    def __init__(
        self,
        model: Any,
        spec: dict,
        store: Any,
        sessions: SessionStore,
        *,
        cache: ResultCache | None = None,
        audit: AuditLog | None = None,
        model_sha256: str = 'UNKNOWN',
        rules_version: str = 'v1',
        advisory_status: str = 'advisory',
    ):
        self.model = model
        self.spec = spec
        self.store = store
        self.sessions = sessions
        self.cache = cache if cache is not None else ResultCache()
        self.audit = audit
        self.model_sha256 = model_sha256
        self.rules_version = rules_version
        self.advisory_status = advisory_status
        self.tickets: list[dict[str, Any]] = []

    def _call_model(self, system: str, user: str, schema: dict) -> tuple[dict, str]:
        raw = self.model.generate(system, user, schema)
        return parse(raw, schema), raw

    def _call_cached(self, system: str, user: str, schema: dict, validator: Callable[[dict, str], None]) -> dict:
        key = self.cache.make_key(system, user, self.model_sha256, self.rules_version, PROMPT_FORMAT_VERSION)
        hit = self.cache.get(key)
        if hit is not None:
            return json.loads(hit)
        d, raw = self._call_model(system, user, schema)
        validator(d, user)
        self.cache.put(key, raw)
        return d

    def _fail(self, sess, question: str, reason: str, bad_text: str | None = None, lk: Any = None) -> dict[str, Any]:
        ticket_id = f'TKT-{len(self.tickets) + 1:05d}'
        self.tickets.append({'ticket_id': ticket_id, 'session_id': sess.session_id, 'reason': reason, 'blocked_text': bad_text})
        res = {
            'kind': 'error',
            'text': NEUTRAL_FAILURE_TEXT,
            'ticket_id': ticket_id,
            'data_kind': self.store.data_kind,
            'rules_version': self.rules_version,
            'advisory_status': self.advisory_status,
        }
        self._audit(sess, question, 'error', res, lk=lk, extra={'reason': reason})
        return res

    def _audit(self, sess, question: str, outcome: str, result: dict, lk: Any = None, extra: dict | None = None) -> str | None:
        if self.audit is None:
            return None
        row = self.audit.record(
            session_id=sess.session_id,
            actor_id=sess.student_id,
            actor_role=sess.role,
            data_kind=lk.data_kind if lk else self.store.data_kind,
            as_of=lk.as_of if lk else None,
            snapshot_sha256=lk.snapshot_sha256 if lk else '',
            rules_version=self.rules_version,
            model_sha256=self.model_sha256,
            prompt_format_version=PROMPT_FORMAT_VERSION,
            question=question,
            outcome=outcome,
            result=result,
            extra=extra,
        )
        return row['id']

    def handle_turn(
        self,
        session_id: str,
        question: str,
        *,
        course_override: str | None = None,
        semester_override: str | None = None,
        topic_override: str | None = None,
        emit: Callable[[str, dict], None] | None = None,
    ) -> dict[str, Any]:
        sess = self.sessions.get(session_id)
        if sess is None:
            raise KeyError('invalid or expired session')

        try:
            x, _ = self._call_model(P.SYS_EXTRACT, P.extract_prompt(self.spec, question), P.extract_schema(self.spec))
        except (ModelOutputError, GuardError) as e:
            return self._fail(sess, question, str(e))

        ignored_sid = x.get('student_id') if x.get('student_id') and x.get('student_id') != sess.student_id else None
        sem = semester_override or sess.semester
        if semester_override is None and x.get('semester') and x['semester'] != sess.semester:
            return {
                'kind': 'confirm_semester',
                'extracted_semester': x['semester'],
                'session_semester': sess.semester,
                'ignored_extracted_student_id': ignored_sid,
                'data_kind': self.store.data_kind,
            }

        if x.get('intent') == 'policy_question' and x.get('clause_ids') and all(c in self.spec['rules_by_id'] for c in x['clause_ids']):
            try:
                p, _ = self._call_model(P.SYS_POLICY, P.policy_prompt(self.spec, x['clause_ids'], question), P.POLICY_SCHEMA)
            except ModelOutputError as e:
                return self._fail(sess, question, str(e))
            res = {
                'kind': 'policy',
                'text': p['answer'],
                'clauses': p['clauses'],
                'data_kind': self.store.data_kind,
                'rules_version': self.rules_version,
                'advisory_status': self.advisory_status,
                'ignored_extracted_student_id': ignored_sid,
            }
            ref = self._audit(sess, question, 'policy', res)
            res['result_ref'] = ref
            sess.history.append({'turn': len(sess.history) + 1, 'question': question, 'extract': x, 'result_ref': ref, 'result': res})
            return res

        topic_id = topic_override or x.get('topic')
        if topic_id is None or x.get('intent') == 'out_of_scope' or topic_id not in self.spec['topics']:
            res = {
                'kind': 'reply',
                'text': x.get('reply') or '',
                'understood': {'topic': None, 'course': x.get('course'), 'semester': sem},
                'topic_chips': list(self.spec['topics'].keys()) if x.get('intent') != 'out_of_scope' else [],
                'data_kind': self.store.data_kind,
                'rules_version': self.rules_version,
                'advisory_status': self.advisory_status,
                'ignored_extracted_student_id': ignored_sid,
            }
            ref = self._audit(sess, question, 'reply', res)
            res['result_ref'] = ref
            sess.history.append({'turn': len(sess.history) + 1, 'question': question, 'extract': x, 'result_ref': ref, 'result': res})
            return res

        topic = self.spec['topics'][topic_id]
        course = course_override or x.get('course') or sess.slots.get('course')
        reg_courses = self.store.registered_courses(sess.student_id, sem) if hasattr(self.store, 'registered_courses') else None

        if topic['needs_course']:
            if not course:
                if reg_courses:
                    return {'kind': 'pick_course', 'courses': reg_courses, 'topic': topic_id, 'data_kind': self.store.data_kind}
                if x.get('reply'):
                    return {'kind': 'reply', 'text': x['reply'], 'data_kind': self.store.data_kind}
                return {'kind': 'pick_course', 'courses': [], 'topic': topic_id, 'data_kind': self.store.data_kind}
            if reg_courses and course not in reg_courses:
                return {'kind': 'pick_course', 'courses': reg_courses, 'unregistered_course': course, 'topic': topic_id, 'data_kind': self.store.data_kind}

        sess.slots['topic'] = topic_id
        if course:
            sess.slots['course'] = course
        if emit:
            emit('understood', {'student_id': sess.student_id, 'topic': topic_id, 'course': course, 'semester': sem})

        lk = self.store.lookup(sess.student_id, sem, course)
        results = []
        total = len(topic['clauses'])
        for idx, cid in enumerate(topic['clauses'], 1):
            if emit:
                emit('stage', {'step': idx, 'total': total, 'clause': cid})
            prompt = P.decide_prompt(self.spec, cid, lk.facts, lk.found)
            try:
                d = self._call_cached(
                    P.SYS_DECIDE, prompt, P.decide_schema(self.spec, cid),
                    lambda out, u, _c=cid: check_decide_output(out, u, _c),
                )
            except (ModelOutputError, GuardError) as e:
                return self._fail(sess, question, str(e), lk=lk)
            results.append(d)
            if emit:
                emit('clause', d)

        agg_prompt = P.aggregate_prompt(self.spec, topic_id, results)
        try:
            a = self._call_cached(P.SYS_AGGREGATE, agg_prompt, P.AGGREGATE_SCHEMA, check_aggregate_output)
        except (ModelOutputError, GuardError) as e:
            return self._fail(sess, question, str(e), lk=lk)

        res = {
            'kind': 'verdict',
            'topic': topic_id,
            'course': course,
            'semester': sem,
            'verdict': a['verdict'],
            'text': a['explanation'],
            'clauses': a['clauses'],
            'missing': a['missing'],
            'referral': a['referral'],
            'per_clause': results,
            'facts_used': lk.facts,
            'as_of': lk.as_of,
            'data_kind': lk.data_kind,
            'snapshot_sha256': lk.snapshot_sha256,
            'rules_version': self.rules_version,
            'advisory_status': self.advisory_status,
            'ignored_extracted_student_id': ignored_sid,
        }
        ref = self._audit(sess, question, 'verdict', res, lk=lk, extra={'ignored_extracted_student_id': ignored_sid} if ignored_sid else None)
        res['result_ref'] = ref
        sess.history.append({'turn': len(sess.history) + 1, 'question': question, 'extract': x, 'result_ref': ref, 'result': res})
        if emit:
            emit('result', res)
        return res

    def correct_slot(self, session_id: str, turn: int, slot: str, value: str) -> dict[str, Any]:
        sess = self.sessions.get(session_id)
        if sess is None:
            raise KeyError('invalid or expired session')
        old = sess.slots.get(slot)
        sess.slots[slot] = value
        sess.corrections.append({'turn': turn, 'slot': slot, 'from': old, 'to': value, 'by': 'user'})
        orig_q = sess.history[turn - 1]['question'] if 0 < turn <= len(sess.history) else ''
        if 0 < turn <= len(sess.history):
            sess.history[turn - 1]['superseded'] = True
        kw = {}
        if slot == 'course':
            kw['course_override'] = value
        elif slot == 'semester':
            sess.semester = value
            kw['semester_override'] = value
        elif slot == 'topic':
            kw['topic_override'] = value
        return self.handle_turn(session_id, orig_q, **kw)
