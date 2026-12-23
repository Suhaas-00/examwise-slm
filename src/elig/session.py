"""E2.1: Server-side conversation session store (opaque IDs, idle timeout, slot & correction memory)."""
from dataclasses import dataclass, field
import secrets
import time
from typing import Any


@dataclass
class Session:
    session_id: str
    student_id: str
    data_kind: str
    semester: str
    role: str = 'student'
    slots: dict[str, Any] = field(default_factory=dict)
    pending: dict[str, Any] | None = None
    history: list[dict[str, Any]] = field(default_factory=list)
    corrections: list[dict[str, Any]] = field(default_factory=list)
    last_active: float = field(default_factory=time.time)


class SessionStore:
    def __init__(self, idle_timeout_s: float = 1800.0):
        self.idle_timeout_s = idle_timeout_s
        self._sessions: dict[str, Session] = {}

    def create(self, student_id: str, data_kind: str, semester: str, role: str = 'student') -> Session:
        sid = secrets.token_urlsafe(24)
        s = Session(session_id=sid, student_id=student_id, data_kind=data_kind, semester=semester, role=role)
        self._sessions[sid] = s
        return s

    def get(self, session_id: str) -> Session | None:
        s = self._sessions.get(session_id)
        if s is None:
            return None
        if (time.time() - s.last_active) > self.idle_timeout_s:
            self.destroy(session_id)
            return None
        s.last_active = time.time()
        return s

    def destroy(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)
