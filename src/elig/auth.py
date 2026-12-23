"""E4.1-E4.3: Local accounts (scrypt), IdentityProvider interface, identity mapping, CSRF, and rate limiting."""
from abc import ABC, abstractmethod
from collections import defaultdict
import hashlib
import hmac
import secrets
import time
from typing import Any


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode('utf-8'), salt=salt, n=16384, r=8, p=1)
    return f'{salt.hex()}:{dk.hex()}'


def verify_password(password: str, stored: str) -> bool:
    salt_hex, dk_hex = stored.split(':', 1)
    dk = hashlib.scrypt(password.encode('utf-8'), salt=bytes.fromhex(salt_hex), n=16384, r=8, p=1)
    return hmac.compare_digest(dk.hex(), dk_hex)


class IdentityProvider(ABC):
    @abstractmethod
    def authenticate(self, token: str) -> dict[str, Any]:
        """Validate an IdP token and return {subject, role, student_id, provider_kind}."""


class MockIdentityProvider(IdentityProvider):
    """Development/test-only mock OIDC adapter (NOT evidence about any real IdP)."""

    def __init__(self, subject_map: dict[str, tuple[str, str | None]]):
        self.subject_map = dict(subject_map)

    def authenticate(self, token: str) -> dict[str, Any]:
        if not token.startswith('mock-token-'):
            raise ValueError('invalid mock token')
        sub = token[len('mock-token-'):]
        if sub not in self.subject_map:
            raise ValueError('unknown subject')
        role, student_id = self.subject_map[sub]
        return {
            'subject': sub,
            'role': role,
            'student_id': student_id,
            'provider_kind': 'MOCK IdP: not evidence about the real provider',
        }


class AuthService:
    def __init__(self, idp: IdentityProvider | None = None):
        self.idp = idp
        self._users: dict[str, dict[str, Any]] = {}
        self.identity_map: dict[str, str] = {}
        self._csrf_tokens: dict[str, str] = {}
        self._rate_hits: dict[str, list[float]] = defaultdict(list)

    def add_local_user(self, username: str, password: str, *, role: str = 'student', student_id: str | None = None) -> None:
        self._users[username] = {
            'password_hash': hash_password(password),
            'role': role,
            'student_id': student_id,
        }
        if student_id:
            self.identity_map[username] = student_id

    def authenticate_local(self, username: str, password: str) -> dict[str, Any] | None:
        u = self._users.get(username)
        if not u or not verify_password(password, u['password_hash']):
            return None
        return {'subject': username, 'role': u['role'], 'student_id': u['student_id']}

    def issue_csrf(self, session_id: str) -> str:
        tok = secrets.token_urlsafe(24)
        self._csrf_tokens[session_id] = tok
        return tok

    def check_csrf(self, session_id: str, token: str | None) -> bool:
        expected = self._csrf_tokens.get(session_id)
        if not expected or not token:
            return False
        return hmac.compare_digest(expected, token)

    def revoke_csrf(self, session_id: str) -> None:
        self._csrf_tokens.pop(session_id, None)

    def allow_request(self, key: str, limit_per_min: int) -> bool:
        now = time.time()
        cutoff = now - 60.0
        hits = [t for t in self._rate_hits[key] if t >= cutoff]
        if len(hits) >= limit_per_min:
            self._rate_hits[key] = hits
            return False
        hits.append(now)
        self._rate_hits[key] = hits
        return True
