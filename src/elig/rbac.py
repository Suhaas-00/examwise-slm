"""E4.4: Role-based access control backed by spec/golden/rbac_matrix.yml."""
from functools import lru_cache
from pathlib import Path
import yaml

_MATRIX_PATH = Path(__file__).resolve().parents[2] / 'spec' / 'golden' / 'rbac_matrix.yml'


@lru_cache(maxsize=1)
def _load_matrix() -> dict:
    return yaml.safe_load(_MATRIX_PATH.read_text(encoding='utf-8')) or {}


def is_allowed(role: str, capability: str) -> bool:
    caps = _load_matrix().get('capabilities', {})
    role_map = caps.get(capability, {})
    return bool(role_map.get(role, False))
