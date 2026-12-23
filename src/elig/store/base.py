"""E1.2: FactStore protocol, Lookup dataclass, and provenance mode guard."""
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
from typing import Any, Literal, Protocol

DataKind = Literal['OFFICIAL', 'SYNTHETIC_DEMO']
DataMode = Literal['demo', 'production']


class ProvenanceError(RuntimeError):
    """Raised when synthetic/official provenance controls (C1-C8) are violated."""


@dataclass
class Lookup:
    found: bool
    facts: dict[str, Any]
    as_of: str | datetime | None
    data_kind: str
    snapshot_sha256: str


class FactStore(Protocol):
    data_kind: DataKind

    def lookup(self, student_id: str, semester: str, course: str | None) -> Lookup: ...


def canonical_facts_hash(facts: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(facts, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def check_data_mode(data_mode: DataMode, kinds_present: set[str], ids_present: set[str] | None = None) -> None:
    """Control C4: production refuses SYNTHETIC_DEMO or SYN-* ids; demo refuses OFFICIAL."""
    if data_mode == 'production':
        if 'SYNTHETIC_DEMO' in kinds_present:
            raise ProvenanceError('C4 violation: production mode refused store containing SYNTHETIC_DEMO rows')
        if ids_present and any(sid.startswith('SYN-') for sid in ids_present):
            raise ProvenanceError('C4 violation: production mode refused store containing SYN-* student_id')
    elif data_mode == 'demo':
        if 'OFFICIAL' in kinds_present:
            raise ProvenanceError('C4 violation: demo mode refused store containing OFFICIAL rows')
    else:
        raise ProvenanceError(f'Unknown DATA_MODE: {data_mode!r}')
