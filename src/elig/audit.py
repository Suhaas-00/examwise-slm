"""E2.4 + E4.6: Append-only audit log with SHA-256 hash chain, redaction, and configurable retention."""
import hashlib
import json
from pathlib import Path
import time
from typing import Any


def _canonical_json(obj: dict[str, Any]) -> str:
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def _compute_row_hash(prev_hash: str, row_without_hash: dict[str, Any]) -> str:
    payload = (prev_hash + _canonical_json(row_without_hash)).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


def verify_chain(path: str | Path) -> tuple[bool, int | None]:
    p = Path(path)
    if not p.exists():
        return True, None
    prev = 'GENESIS'
    for idx, line in enumerate(p.read_text(encoding='utf-8').splitlines()):
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get('prev_hash') != prev:
            return False, idx
        recorded = row.get('row_hash')
        body = {k: v for k, v in row.items() if k != 'row_hash'}
        expected = _compute_row_hash(prev, body)
        if recorded != expected:
            return False, idx
        prev = recorded
    return True, None


def redact_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        copy = dict(r)
        if 'question' in copy:
            copy['question'] = '[REDACTED]'
        out.append(copy)
    return out


class AuditLog:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._rows: list[dict[str, Any]] = []
        self._last_hash = 'GENESIS'
        if self.path.exists():
            for line in self.path.read_text(encoding='utf-8').splitlines():
                if line.strip():
                    r = json.loads(line)
                    self._rows.append(r)
                    self._last_hash = r.get('row_hash', self._last_hash)

    def record(
        self,
        *,
        session_id: str,
        actor_id: str,
        actor_role: str,
        data_kind: str,
        as_of: Any,
        snapshot_sha256: str,
        rules_version: str,
        model_sha256: str,
        prompt_format_version: str,
        question: str,
        outcome: str,
        result: dict[str, Any],
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        row = {
            'id': f'aud-{len(self._rows) + 1:06d}',
            'ts': time.time(),
            'session_id': session_id,
            'actor_id': actor_id,
            'actor_role': actor_role,
            'data_kind': data_kind,
            'as_of': as_of,
            'snapshot_sha256': snapshot_sha256,
            'rules_version': rules_version,
            'model_sha256': model_sha256,
            'prompt_format_version': prompt_format_version,
            'question': question,
            'outcome': outcome,
            'result': result,
            'prev_hash': self._last_hash,
        }
        if extra:
            row.update(extra)
        row_hash = _compute_row_hash(self._last_hash, row)
        row['row_hash'] = row_hash
        self._last_hash = row_hash
        self._rows.append(row)
        with open(self.path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')
        return row

    def get_by_id(self, row_id: str) -> dict[str, Any] | None:
        for r in self._rows:
            if r['id'] == row_id:
                return r
        return None

    def read_redacted(self) -> list[dict[str, Any]]:
        return redact_rows(self._rows)

    def purge_expired(self, retention_days: int | None) -> int:
        """Retention mechanism per D-12; no-op unless retention_days is explicitly configured."""
        if retention_days is None:
            return 0
        cutoff = time.time() - (retention_days * 86400)
        kept = [r for r in self._rows if float(r.get('ts', 0)) >= cutoff]
        removed = len(self._rows) - len(kept)
        if removed:
            self._rows = []
            self._last_hash = 'GENESIS'
            self.path.write_text('', encoding='utf-8')
            for r in kept:
                body = {k: v for k, v in r.items() if k not in ('prev_hash', 'row_hash')}
                body['prev_hash'] = self._last_hash
                body['row_hash'] = _compute_row_hash(self._last_hash, body)
                self._last_hash = body['row_hash']
                self._rows.append(body)
                with open(self.path, 'a', encoding='utf-8') as f:
                    f.write(json.dumps(body, ensure_ascii=False) + '\n')
        return removed
