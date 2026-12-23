#!/usr/bin/env python3
"""E0.5: Regenerate README.md status line/table and PROJECT_STATUS.md from .agent/state.json and reports/*.json."""
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(p: Path):
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except (FileNotFoundError, ValueError):
        return None


def main(root=None):
    base = Path(root) if root is not None else ROOT
    st = _load(base / '.agent' / 'state.json') or {'phases': {}, 'decisions': {}}
    tr = _load(base / 'reports' / 'train_report.json')
    gg = _load(base / 'reports' / 'gguf_smoke.json')
    ev = _load(base / 'reports' / 'eval_golden.json')

    if tr:
        status_line = f"**Status: trained (final loss {tr.get('final_train_loss', 'n/a'):.4f}, notebook val {tr.get('val_exact_match_first100', 'n/a')}).** Read `PROJECT_STATUS.md` for current evaluation and phase status."
    else:
        status_line = "**Status: generated, model missing.** Read `PROJECT_STATUS.md` first."

    readme_path = base / 'README.md'
    if readme_path.exists():
        lines = readme_path.read_text(encoding='utf-8').splitlines()
        new_lines = []
        replaced = False
        for ln in lines:
            if ln.startswith('**Status:'):
                new_lines.append(status_line)
                replaced = True
            else:
                new_lines.append(ln)
        if not replaced:
            new_lines.insert(0, status_line)
        readme_path.write_text('\n'.join(new_lines) + '\n', encoding='utf-8')

    rows = [f"| {n} | {p.get('name', '')} | {p.get('status', '')} |" for n, p in st.get('phases', {}).items()]
    md = [
        f"# PROJECT STATUS ({time.strftime('%Y-%m-%d')})",
        "",
        status_line,
        "",
        "## Phase table",
        "| Phase | Name | Status |",
        "|---|---|---|",
        *rows,
        "",
        "## Reports",
        f"- `train_report.json`: {'present' if tr else 'NOT RUN'}",
        f"- `gguf_smoke.json`: {gg.get('json_equal_rate') if gg else 'NOT RUN'}",
        f"- `eval_golden.json`: {'passed=' + str(ev.get('passed')) if ev else 'NOT RUN'}",
        "",
    ]
    (base / 'PROJECT_STATUS.md').write_text('\n'.join(md), encoding='utf-8')


if __name__ == '__main__':
    main()
    print('Updated README.md and PROJECT_STATUS.md')
