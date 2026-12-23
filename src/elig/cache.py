"""E2.3: Deterministic result cache for DECIDE/AGGREGATE (no PII in keys or values)."""
import hashlib


class ResultCache:
    def __init__(self):
        self._store: dict[str, str] = {}

    @staticmethod
    def make_key(system: str, prompt: str, model_sha256: str, rules_version: str, prompt_format_version: str) -> str:
        payload = '\n'.join((system, prompt, model_sha256, rules_version, prompt_format_version))
        return hashlib.sha256(payload.encode('utf-8')).hexdigest()

    def get(self, key: str) -> str | None:
        return self._store.get(key)

    def put(self, key: str, raw_json: str) -> None:
        self._store[key] = raw_json
