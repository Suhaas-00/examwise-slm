"""E4.5-E4.6: Staff lookup-on-behalf and redacted audit log routes."""
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from ..rbac import is_allowed


class StaffLookupReq(BaseModel):
    student_id: str
    semester: str = '2025-ODD'
    course: str | None = None
    reason: str = ''


def make_staff_router(require_sess, require_csrf, orchestrator, store) -> APIRouter:
    router = APIRouter()

    @router.post('/staff/lookup')
    def staff_lookup(
        req: StaffLookupReq,
        x_session_id: str | None = Header(default=None),
        x_csrf_token: str | None = Header(default=None),
    ):
        s = require_sess(x_session_id)
        require_csrf(s.session_id, x_csrf_token)
        if not is_allowed(s.role, 'staff_lookup_on_behalf'):
            raise HTTPException(status_code=403, detail='forbidden')
        if not req.reason.strip():
            raise HTTPException(status_code=400, detail='reason required for staff lookup')

        lk = store.lookup(req.student_id, req.semester, req.course)
        if orchestrator.audit is not None:
            orchestrator.audit.record(
                session_id=s.session_id,
                actor_id=s.student_id,
                actor_role=s.role,
                data_kind=store.data_kind,
                as_of=getattr(lk, 'as_of', None),
                snapshot_sha256=getattr(lk, 'snapshot_sha256', ''),
                rules_version=orchestrator.rules_version,
                model_sha256=orchestrator.model_sha256,
                prompt_format_version=getattr(orchestrator, 'prompt_format_version', '1'),
                question=f'[staff_lookup_request] {req.reason.strip()}',
                outcome='staff_lookup_request',
                result={'on_behalf_of': req.student_id},
                extra={'on_behalf_of': req.student_id, 'reason': req.reason.strip()},
            )
            orchestrator.audit.record(
                session_id=s.session_id,
                actor_id=s.student_id,
                actor_role=s.role,
                data_kind=store.data_kind,
                as_of=getattr(lk, 'as_of', None),
                snapshot_sha256=getattr(lk, 'snapshot_sha256', ''),
                rules_version=orchestrator.rules_version,
                model_sha256=orchestrator.model_sha256,
                prompt_format_version=getattr(orchestrator, 'prompt_format_version', '1'),
                question='[staff_data_access]',
                outcome='staff_data_access',
                result={'on_behalf_of': req.student_id, 'found': getattr(lk, 'found', False)},
                extra={'on_behalf_of': req.student_id, 'reason': req.reason.strip()},
            )
        return {
            'on_behalf_of': req.student_id,
            'banner': f'Viewing on behalf of {req.student_id}',
            'data_kind': store.data_kind,
            'found': getattr(lk, 'found', False),
            'facts': getattr(lk, 'facts', {}),
            'as_of': getattr(lk, 'as_of', None),
        }

    @router.get('/audit')
    def read_audit(x_session_id: str | None = Header(default=None)):
        s = require_sess(x_session_id)
        if not is_allowed(s.role, 'read_audit_full'):
            raise HTTPException(status_code=403, detail='forbidden')
        if orchestrator.audit is None:
            return {'rows': []}
        return {'rows': orchestrator.audit.read_redacted()}

    return router
