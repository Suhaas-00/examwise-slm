"""Phase E7 (D-10): Session-aware EXTRACT prompt builder (v2).
Kept separate from v1 src/elig/prompts.py so v1 prompt snapshots and v1 GGUF weights remain unaffected until v2 is trained.
"""
from .common import fmt, clause_title
from .prompts import all_clause_ids, SYS_EXTRACT

PROMPT_FORMAT_VERSION_V2 = 'v2'
SYS_EXTRACT_V2 = 'TASK=EXTRACT_V2. Read the session state and student message, and reply with JSON only.'


def format_session_block(session_ctx: dict | None) -> str:
    ctx = session_ctx or {}
    lines = [
        f"topic={ctx.get('topic') or 'null'}",
        f"course={ctx.get('course') or 'null'}",
        f"semester={ctx.get('semester') or 'null'}",
        f"last_intent={ctx.get('last_intent') or 'null'}",
    ]
    return '<SESSION>\n' + '\n'.join(lines) + '\n</SESSION>'


def extract_prompt_v2(spec: dict, question: str, session_ctx: dict | None = None) -> str:
    topics = '\n'.join(f"{k} | {t['title']} | needs_course={fmt(t['needs_course'])}" for k, t in spec['topics'].items())
    index = '\n'.join(f'{cid} | {clause_title(spec, cid)}' for cid in all_clause_ids(spec))
    return (
        f'{format_session_block(session_ctx)}\n'
        f'<TOPICS>\n{topics}\n</TOPICS>\n'
        f'<CLAUSES>\n{index}\n</CLAUSES>\n'
        f'<MESSAGE>\n{question}\n</MESSAGE>'
    )
