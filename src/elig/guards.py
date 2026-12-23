"""E2.2 & E2.5: Fail-closed runtime guards and startup checks (never rewrite eligibility text)."""
import hashlib
import json
from pathlib import Path
import re
from . import prompts as P

NUM = re.compile(r'-?\d+(?:\.\d+)?')
CID = re.compile(r'R\d{2}-[A-Z0-9-]+')
NEUTRAL_FAILURE_TEXT = 'I could not produce a reliable answer. Your question was logged and the Examination Office has been notified.'


class GuardError(RuntimeError):
    """Raised when a model output fails runtime verification or startup checks fail."""


def numbers_ok(text: str, prompt: str) -> bool:
    return set(NUM.findall(text)) <= set(NUM.findall(prompt))


def ids_ok(text: str, prompt: str) -> bool:
    return set(CID.findall(text)) <= set(CID.findall(prompt))


def check_decide_output(out: dict, prompt: str, expected_clause: str) -> None:
    if out.get('clause') != expected_clause:
        raise GuardError(f'clause_mismatch: expected {expected_clause}, got {out.get("clause")!r}')
    if out.get('verdict') not in P.VERDICTS:
        raise GuardError(f'invalid_verdict: {out.get("verdict")!r}')
    expl = out.get('explanation', '')
    if not ids_ok(expl, prompt):
        raise GuardError('hallucinated_clause in DECIDE explanation')
    if not numbers_ok(expl, prompt):
        raise GuardError('hallucinated_number in DECIDE explanation')


def check_aggregate_output(out: dict, prompt: str) -> None:
    if out.get('verdict') not in P.VERDICTS:
        raise GuardError(f'invalid_verdict: {out.get("verdict")!r}')
    expl = out.get('explanation', '')
    if not numbers_ok(expl, prompt):
        raise GuardError('hallucinated_number in AGGREGATE explanation')
    if not ids_ok(expl, prompt):
        raise GuardError('hallucinated_clause in AGGREGATE explanation')


def check_startup(gguf_path: str | Path | None = None, expected_gguf_sha: str | None = None,
                  store_data_kind: str | None = None, data_mode: str | None = None,
                  rules_sha: str | None = None, expected_rules_sha: str | None = None) -> None:
    if gguf_path and expected_gguf_sha:
        actual = hashlib.sha256(Path(gguf_path).read_bytes()).hexdigest()
        if actual != expected_gguf_sha:
            raise GuardError(f'GGUF SHA-256 mismatch: expected {expected_gguf_sha}, got {actual}')
    if data_mode and store_data_kind:
        if data_mode == 'production' and store_data_kind != 'OFFICIAL':
            raise GuardError(f'DATA_MODE=production incompatible with store data_kind={store_data_kind}')
        if data_mode == 'demo' and store_data_kind != 'SYNTHETIC_DEMO':
            raise GuardError(f'DATA_MODE=demo incompatible with store data_kind={store_data_kind}')
    if rules_sha and expected_rules_sha and rules_sha != expected_rules_sha:
        raise GuardError(f'ACTIVE rules hash mismatch: expected {expected_rules_sha}, got {rules_sha}')
