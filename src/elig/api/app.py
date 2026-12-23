"""E2.6: FastAPI gateway exposing Orchestrator with SSE streaming, session cookies, and advisory metadata."""
import json
import re
from pathlib import Path
from typing import Any
import yaml
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from ..guards import check_startup
from ..orchestrator import Orchestrator
from ..session import SessionStore
from .staff import make_staff_router


class LoginReq(BaseModel):
    username: str
    password: str


class SessionReq(BaseModel):
    student_id: str = 'SYN-0001'
    semester: str = '2025-ODD'


class ChatReq(BaseModel):
    question: str
    semester: str | None = None
    course: str | None = None
    topic: str | None = None


class CorrectReq(BaseModel):
    turn: int
    slot: str
    value: str


class FeedbackReq(BaseModel):
    turn: int
    comment: str = ''


def create_app(
    orchestrator: Orchestrator,
    sessions: SessionStore,
    store: Any,
    *,
    data_mode: str = 'demo',
    gguf_path: str | None = None,
    expected_gguf_sha: str | None = None,
    auth_service: Any = None,
    rate_limit_per_min: int = 60,
) -> FastAPI:
    check_startup(
        gguf_path=gguf_path,
        expected_gguf_sha=expected_gguf_sha,
        store_data_kind=store.data_kind,
        data_mode=data_mode,
    )
    app = FastAPI(title='Exam Eligibility SLM API')
    app.state.feedback = []

    root_dir = Path(__file__).resolve().parents[3]
    web_dir = root_dir / 'web'
    cfg_dir = root_dir / 'config'
    templates = Jinja2Templates(directory=str(web_dir / 'templates'))
    if (web_dir / 'static').exists():
        app.mount('/static', StaticFiles(directory=str(web_dir / 'static')), name='static')

    VERDICT_LABELS = {
        'ELIGIBLE': 'ELIGIBLE',
        'NOT_ELIGIBLE': 'NOT ELIGIBLE',
        'INSUFFICIENT_RECORD': 'INSUFFICIENT RECORD',
        'REFER_TO_AUTHORITY': 'REFER TO AUTHORITY',
        'NOT_APPLICABLE': 'NOT APPLICABLE',
    }
    VERDICT_ICONS = {
        'ELIGIBLE': '[ok]',
        'NOT_ELIGIBLE': '[x]',
        'INSUFFICIENT_RECORD': '[?]',
        'REFER_TO_AUTHORITY': '[!]',
        'NOT_APPLICABLE': '[-]',
    }

    def _load_yaml(path: Path, default: dict) -> dict:
        if not path.exists():
            return default
        return yaml.safe_load(path.read_text(encoding='utf-8')) or default

    def _ui_session(request: Request, x_session_id: str | None):
        sid = x_session_id or request.cookies.get('session_id')
        if sid:
            return _require_sess(sid)
        if data_mode == 'demo':
            return sessions.create(student_id='SYN-0001', data_kind=store.data_kind, semester='2025-ODD')
        raise HTTPException(status_code=401, detail='missing session')

    def _require_sess(x_session_id: str | None):
        if not x_session_id:
            raise HTTPException(status_code=401, detail='missing session')
        s = sessions.get(x_session_id)
        if s is None:
            raise HTTPException(status_code=401, detail='invalid or expired session')
        return s

    def _require_csrf(session_id: str, x_csrf_token: str | None):
        if auth_service is None:
            return
        if not auth_service.check_csrf(session_id, x_csrf_token):
            raise HTTPException(status_code=403, detail='invalid or missing CSRF token')

    def _check_rate(session_id: str):
        if auth_service is None:
            return
        if not auth_service.allow_request(session_id, rate_limit_per_min):
            raise HTTPException(status_code=429, detail='rate limit exceeded')

    app.include_router(make_staff_router(_require_sess, _require_csrf, orchestrator, store))

    @app.post('/auth/login')
    def auth_login(req: LoginReq, x_session_id: str | None = Header(default=None)):
        if auth_service is None:
            raise HTTPException(status_code=404, detail='auth_service not configured')
        ident = auth_service.authenticate_local(req.username, req.password)
        if ident is None:
            raise HTTPException(status_code=401, detail='invalid credentials')
        if x_session_id:
            sessions.destroy(x_session_id)
            auth_service.revoke_csrf(x_session_id)
        s = sessions.create(
            student_id=ident['student_id'] or ident['subject'],
            data_kind=store.data_kind,
            semester='2025-ODD',
            role=ident['role'],
        )
        csrf = auth_service.issue_csrf(s.session_id)
        return {'session_id': s.session_id, 'csrf_token': csrf, 'role': s.role, 'student_id': s.student_id}

    @app.post('/auth/logout')
    def auth_logout(x_session_id: str | None = Header(default=None), x_csrf_token: str | None = Header(default=None)):
        s = _require_sess(x_session_id)
        _require_csrf(s.session_id, x_csrf_token)
        sessions.destroy(s.session_id)
        if auth_service is not None:
            auth_service.revoke_csrf(s.session_id)
        return {'ok': True}

    @app.post('/session')
    def create_demo_session(req: SessionReq):
        if data_mode != 'demo':
            raise HTTPException(status_code=403, detail='demo session endpoint disabled in production')
        s = sessions.create(student_id=req.student_id, data_kind=store.data_kind, semester=req.semester)
        courses = store.registered_courses(s.student_id, s.semester) if hasattr(store, 'registered_courses') else []
        return {
            'session_id': s.session_id,
            'student_id': s.student_id,
            'data_kind': s.data_kind,
            'advisory_status': orchestrator.advisory_status,
            'rules_version': orchestrator.rules_version,
            'demo_only_auth': True,
            'selectable_semesters': ['2025-ODD', '2025-EVEN'],
            'registered_courses': courses,
        }

    @app.post('/chat')
    def chat(
        req: ChatReq,
        x_session_id: str | None = Header(default=None),
        x_csrf_token: str | None = Header(default=None),
    ):
        s = _require_sess(x_session_id)
        _require_csrf(s.session_id, x_csrf_token)
        _check_rate(s.session_id)
        if req.course is not None and not re.fullmatch(r'[A-Za-z0-9_-]{1,20}', req.course):
            raise HTTPException(status_code=400, detail='invalid course slot format')
        events: list[tuple[str, dict]] = []

        def emit(ev: str, payload: dict):
            events.append((ev, payload))

        res = orchestrator.handle_turn(
            s.session_id,
            req.question,
            course_override=req.course,
            semester_override=req.semester,
            topic_override=req.topic,
            emit=emit,
        )
        if res.get('kind') == 'error':
            events.append(('error', res))
        elif not events or events[-1][0] != 'result':
            events.append(('result', res))

        def gen():
            for ev, payload in events:
                yield f'event: {ev}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n'

        return StreamingResponse(gen(), media_type='text/event-stream')

    @app.post('/chat/correct')
    def correct(
        req: CorrectReq,
        x_session_id: str | None = Header(default=None),
        x_csrf_token: str | None = Header(default=None),
    ):
        s = _require_sess(x_session_id)
        _require_csrf(s.session_id, x_csrf_token)
        return orchestrator.correct_slot(s.session_id, req.turn, req.slot, req.value)

    @app.get('/history')
    def history(request: Request, x_session_id: str | None = Header(default=None)):
        s = _require_sess(x_session_id or request.cookies.get('session_id'))
        if 'text/html' in (request.headers.get('accept') or ''):
            turns = []
            if orchestrator.audit is not None:
                turns = [
                    {
                        'created_at': h.get('at', ''),
                        'topic': h.get('topic'),
                        'outcome': h.get('kind', ''),
                        'verdict': h.get('verdict'),
                    }
                    for h in s.history
                ]
            return templates.TemplateResponse(
                request,
                'history.html',
                {
                    'active_page': 'history',
                    'data_kind': s.data_kind,
                    'student_id': s.student_id,
                    'semester': s.semester,
                    'as_of': None,
                    'turns': turns,
                },
            )
        return {
            'data_kind': s.data_kind,
            'rules_version': orchestrator.rules_version,
            'advisory_status': orchestrator.advisory_status,
            'history': s.history,
        }

    @app.get('/', response_class=HTMLResponse)
    def ui_chat(request: Request, x_session_id: str | None = Header(default=None)):
        s = _ui_session(request, x_session_id)
        sug = _load_yaml(cfg_dir / 'suggestions.yml', {'chips': []}).get('chips', [])
        lk = store.lookup(s.student_id, s.semester, None) if hasattr(store, 'lookup') else None
        resp = templates.TemplateResponse(
            request,
            'chat.html',
            {
                'active_page': 'chat',
                'session_id': s.session_id,
                'student_id': s.student_id,
                'semester': s.semester,
                'data_kind': s.data_kind,
                'as_of': getattr(lk, 'as_of', None),
                'advisory_status': orchestrator.advisory_status,
                'rules_version': orchestrator.rules_version,
                'selectable_semesters': ['2025-ODD', '2025-EVEN'],
                'suggestions': sug,
            },
        )
        resp.set_cookie('session_id', s.session_id, httponly=True, samesite='lax')
        return resp

    @app.get('/record', response_class=HTMLResponse)
    def ui_record(request: Request, x_session_id: str | None = Header(default=None)):
        s = _ui_session(request, x_session_id)
        courses = store.registered_courses(s.student_id, s.semester) if hasattr(store, 'registered_courses') else []
        course = courses[0] if courses else None
        lk = store.lookup(s.student_id, s.semester, course)
        mf = _load_yaml(cfg_dir / 'missing_fields.yml', {'fields': {}}).get('fields', {})
        facts = getattr(lk, 'facts', {}) or {}
        bars = [
            {
                'label': 'Course attendance',
                'value': facts.get('course_record.course_attendance_percentage_last_working_day'),
                'threshold': 75,
            },
            {
                'label': 'Overall attendance',
                'value': facts.get('semester_record.overall_attendance_percentage_last_working_day')
                or facts.get('course_record.overall_attendance_percentage_last_working_day'),
                'threshold': 85,
            },
            {
                'label': 'Course CIA',
                'value': facts.get('course_record.cia_percentage'),
                'threshold': 40,
            },
        ]
        fact_rows = [
            {
                'label': mf.get(k, {}).get('label', k),
                'value': v,
                'owner': mf.get(k, {}).get('owner', 'TO_CONFIRM'),
            }
            for k, v in sorted(facts.items())
        ]
        return templates.TemplateResponse(
            request,
            'record.html',
            {
                'active_page': 'record',
                'data_kind': s.data_kind,
                'student_id': s.student_id,
                'semester': s.semester,
                'as_of': getattr(lk, 'as_of', None),
                'snapshot_sha256': getattr(lk, 'snapshot_sha256', ''),
                'bars': bars,
                'fact_rows': fact_rows,
            },
        )

    @app.post('/ui/result-card', response_class=HTMLResponse)
    async def ui_result_card(request: Request, x_session_id: str | None = Header(default=None)):
        s = _ui_session(request, x_session_id)
        payload = await request.json()
        mf = _load_yaml(cfg_dir / 'missing_fields.yml', {'fields': {}}).get('fields', {})
        missing_items = [
            {'label': mf.get(p, {}).get('label', p), 'owner': mf.get(p, {}).get('owner', 'TO_CONFIRM')}
            for p in (payload.get('missing') or [])
        ]
        return templates.TemplateResponse(
            request,
            'partials/result_card.html',
            {
                'result': payload,
                'data_kind': s.data_kind,
                'verdict_labels': VERDICT_LABELS,
                'verdict_icons': VERDICT_ICONS,
                'missing_items': missing_items,
            },
        )

    @app.get('/turn/{turn_ref}')
    def get_turn(turn_ref: str, x_session_id: str | None = Header(default=None)):
        s = _require_sess(x_session_id)
        if orchestrator.audit is None:
            raise HTTPException(status_code=404, detail='audit not configured')
        row = orchestrator.audit.get_by_id(turn_ref)
        if row is None or row['actor_id'] != s.student_id:
            raise HTTPException(status_code=404, detail='turn not found')
        return row

    @app.post('/feedback')
    def feedback(
        req: FeedbackReq,
        x_session_id: str | None = Header(default=None),
        x_csrf_token: str | None = Header(default=None),
    ):
        s = _require_sess(x_session_id)
        _require_csrf(s.session_id, x_csrf_token)
        entry = {'student_id': s.student_id, 'turn': req.turn, 'comment': req.comment, 'data_kind': s.data_kind}
        app.state.feedback.append(entry)
        return {'ok': True, 'data_kind': s.data_kind, 'rules_version': orchestrator.rules_version}

    return app
