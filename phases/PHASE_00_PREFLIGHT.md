# PHASE 00: Preflight, Flags and Resource Intake

> Agent-only file. Read `SKILL.md` first. Follow literally. Any deviation is an error (SKILL.md section 7).

| | |
|---|---|
| Depends on | nothing |
| Produces | repo skeleton, `scripts/agent_state.py`, `scripts/preflight.py`, `.agent/preflight.json`, `.agent/resources.json` (a living record, not hashed), recorded decisions D1-D3 and D8 |
| Needs from user | answers to the Resource Manifest (SKILL.md section 4), the flags in `spec/FLAGS.md`, and decisions D1-D3, D8 |
| Exit gate | CP-00-1 to CP-00-5 all PASS |

## 1. Entry checks
None. This is the first phase.

## 2. Resources this phase needs
All of SKILL.md section 4. You send ONE message that lists R1-R9 in the RESOURCE REQUEST format, the flags, and the open decisions. Then STOP. When the user replies, start immediately on what they provided.

## 3. Steps

**S1. Create the skeleton** (no network):
```bash
mkdir -p .agent spec src/elig scripts tests data reports colab models/gguf
```
Create `src/elig/__init__.py` containing exactly one line: `"""Exam Eligibility SLM."""`

**S2. Create the state machine and preflight.** Create these two files with exactly this content.

**`scripts/agent_state.py`**

````python
#!/usr/bin/env python3
"""Phase state machine + error protocol for the coding agent. Usage:
  python scripts/agent_state.py init | status | check N | start N | complete N | override CODE N "reason" | approve KEY "note" | need KEY | error CODE N "message" ["evidence"]
Exit codes: 0 ok, 1 gate not satisfied, 2 BLOCKED (ERROR.md written; STOP and ask the user)."""
import glob, hashlib, json, sys, time
from pathlib import Path

ST, ERR = Path('.agent/state.json'), Path('.agent/ERROR.md')
PHASES = {
    '00': ('Preflight and resource intake', [], ['.agent/preflight.json']),
    '01': ('Spec contract, compiled rules and human verification', ['00'], ['spec/rules.yml', 'spec/rules.compiled.yml', 'spec/record_schema.json', 'spec/questions.json', 'src/elig/common.py', 'src/elig/validate.py', 'scripts/validate_spec.py']),
    '02': ('Oracle, prompts and sampling', ['01'], ['src/elig/oracle.py', 'src/elig/prompts.py', 'src/elig/sampling.py']),
    '03': ('Golden benchmark lock and arbitration', ['02'], ['spec/test.json', 'spec/test_extra.json', 'spec/decisions.yml', 'reports/golden_crosscheck.json']),
    '04': ('Training dataset', ['03'], ['data/train.jsonl', 'data/val.jsonl', 'data/holdout_extract.jsonl', 'data/dataset_manifest.json']),
    '05': ('Colab fine-tuning', ['04'], ['colab/train_colab.ipynb', 'reports/train_report.json']),
    '06': ('GGUF export and local load', ['05'], ['models/gguf/*.gguf', 'reports/gguf_smoke.json']),
    '07': ('Runtime pipeline', ['06', '02'], ['src/elig/runtime.py', 'src/elig/cli.py', 'src/elig/ui.py', 'reports/runtime_smoke.json']),
    '08': ('Evaluation and release gates', ['07', '03'], ['reports/eval_golden.json']),
    '09': ('Hardening and release', ['08'], ['reports/final_release.json', 'README.md']),
}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def files(pats):
    out = []
    for p in pats:
        out += sorted(glob.glob(p)) if '*' in p else ([p] if Path(p).exists() else [])
    return out


def load():
    if not ST.exists():
        sys.exit('no state: run init first')
    return json.loads(ST.read_text())


def save(s):
    ST.parent.mkdir(exist_ok=True); ST.write_text(json.dumps(s, indent=2))


def block(code, phase, msg, evidence=''):
    ERR.parent.mkdir(exist_ok=True)
    ERR.write_text(f'# AGENT ERROR {code}\n\n- phase: {phase}\n- time: {time.strftime("%Y-%m-%d %H:%M:%S")}\n'
                   f'- problem: {msg}\n\n## Evidence\n```\n{evidence}\n```\n\n## What I need from you\n'
                   'Reply with ONE of: FIX (you changed the input), OVERRIDE <reason> (proceed anyway, recorded), or ABORT.\n'
                   'I will not continue until you answer.\n')
    if ST.exists():
        s = load(); s['phases'][phase]['status'] = 'blocked'; s.setdefault('errors', []).append({'code': code, 'phase': phase, 'msg': msg}); save(s)
    print(ERR.read_text()); sys.exit(2)


def stale_check(s, n):
    bad = []
    for d in PHASES[n][1]:
        ph = s['phases'][d]
        if ph['status'] != 'done':
            bad.append(f'phase {d} is {ph["status"]}, not done')
            continue
        for path, h in ph['artifacts'].items():
            if not Path(path).exists() or sha(path) != h:
                bad.append(f'phase {d} artifact changed or missing: {path}')
    return bad


def main(argv):
    cmd = argv[1] if len(argv) > 1 else 'status'
    if cmd == 'init':
        s = {'schema': 1, 'phases': {n: {'name': v[0], 'status': 'pending', 'artifacts': {}} for n, v in PHASES.items()},
             'approvals': {}, 'decisions': {}, 'errors': []}
        save(s); print('initialised'); return 0
    s = load()
    if cmd == 'status':
        for n, p in s['phases'].items():
            print(f'{n} {p["status"]:<11} {p["name"]}')
        print('approvals:', ', '.join(s['approvals']) or 'none'); print('decisions:', s['decisions'] or 'none'); return 0
    if cmd == 'check':
        bad = stale_check(s, argv[2])
        if bad:
            block('E-STATE-STALE', argv[2], 'dependency not satisfied: invalidate and redo from the first stale phase', '\n'.join(bad))
        print(f'phase {argv[2]} dependencies OK'); return 0
    if cmd == 'complete':
        n = argv[2]
        bad = stale_check(s, n)
        if bad:
            block('E-STATE-STALE', n, 'cannot complete: dependency stale', '\n'.join(bad))
        arts = {}
        for pat in PHASES[n][2]:
            f = files([pat])
            if not f:
                block('E-STATE-MISSING', n, f'required artifact missing: {pat}')
            arts.update({x: sha(x) for x in f})
        s['phases'][n].update({'status': 'done', 'artifacts': arts, 'completed_at': time.strftime('%Y-%m-%d %H:%M:%S')})
        for m, (_, deps, _) in PHASES.items():  # completing/redoing a phase invalidates later phases
            if n in deps and s['phases'][m]['status'] == 'done':
                s['phases'][m]['status'] = 'stale'
        save(s); print(f'phase {n} complete ({len(arts)} artifacts hashed)'); return 0
    if cmd == 'start':
        bad = stale_check(s, argv[2])
        if bad:
            block('E-STATE-STALE', argv[2], 'cannot start: dependency stale', '\n'.join(bad))
        s['phases'][argv[2]]['status'] = 'in_progress'; save(s); print(f'phase {argv[2]} started'); return 0
    if cmd == 'approve':
        s['approvals'][argv[2]] = {'note': argv[3] if len(argv) > 3 else '', 'at': time.strftime('%Y-%m-%d %H:%M:%S')}
        save(s); print('recorded approval', argv[2]); return 0
    if cmd == 'need':
        if argv[2] not in s['approvals']:
            print(f'NOT APPROVED: {argv[2]}. Ask the user using the RESOURCE REQUEST template before proceeding.'); return 1
        print('approved'); return 0
    if cmd == 'override':
        s.setdefault('overrides', []).append({'code': argv[2], 'phase': argv[3], 'reason': argv[4], 'at': time.strftime('%Y-%m-%d %H:%M:%S')})
        s['phases'][argv[3]]['status'] = 'in_progress'; save(s); print('override recorded (appears in the final report)'); return 0
    if cmd == 'decide':
        s['decisions'][argv[2]] = argv[3]; save(s); print('decision recorded'); return 0
    if cmd == 'error':
        block(argv[2], argv[3], argv[4], argv[5] if len(argv) > 5 else '')
    print(__doc__); return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
````

**`scripts/preflight.py`**

```python
#!/usr/bin/env python3
"""Phase 00: offline environment report -> .agent/preflight.json. Makes NO network calls."""
import importlib.util, json, os, platform, shutil, sys
from pathlib import Path

def mem_gb():
    try:
        for l in open('/proc/meminfo'):
            if l.startswith('MemTotal'):
                return round(int(l.split()[1]) / 1048576, 1)
    except OSError:
        return None

mods = {m: importlib.util.find_spec(m) is not None for m in ('yaml', 'pytest', 'llama_cpp', 'gradio', 'pydantic')}
rep = {'python': platform.python_version(), 'python_ok': sys.version_info >= (3, 10), 'os': platform.platform(),
       'cpu_count': os.cpu_count(), 'ram_gb': mem_gb(), 'free_disk_gb': round(shutil.disk_usage('.').free / 1e9, 1),
       'modules_present': mods, 'notes': 'llama_cpp/gradio are only needed from Phase 06/07; pytest+yaml from Phase 01.'}
Path('.agent').mkdir(exist_ok=True); json.dump(rep, open('.agent/preflight.json', 'w'), indent=2)
print(json.dumps(rep, indent=2)); sys.exit(0 if rep['python_ok'] else 1)
```

**S3. Run preflight and initialise state.**
```bash
python scripts/preflight.py
python scripts/agent_state.py init
```
Exit code 1 from preflight means Python < 3.10: raise `E-ENV-PY`.

**S4. Confirm the spec files are the shipped ones.** The kit's `spec/` holds 9 files: the user's `rules.yml`, `record_schema.json`, `test.json`; the kit's `rules.compiled.yml`, `questions.json`, `test_extra.json`, `decisions.yml`; and the review documents `FLAGS.md`, `COMPILATION_REPORT.md`.
```bash
sha256sum spec/*
```
Shipped hashes: `rules.yml` = `ffb056a95219c5c44fb54b8a22a9242bcc199fd6b5fa597ef734b738116f9414`, `record_schema.json` = `a082c1d46b6b774a656dd49946a6265152e54823bfc8450736130e80c9f85e69`, `test.json` = `693533d1df42a5b726878428431593c68abdb4df7b509505f4893b00fff0e4be`, `rules.compiled.yml` = `6bce93700e8c3481754f639e2759530e494364a7311e0ee7cd97bea85e8dd796`, `questions.json` = `f56e0896654d26c76a0dd60269983fd76fa640faced843626d174417378abfad`, `test_extra.json` = `eedf2b63248f464ad7a0cc50d37c625dd773199d2430ff7521c8354cd1d618df`.
A different hash on one of the user's three files means they changed it since the kit was made: say so; it can invalidate the compiled rules. You never edit those three files (NN-10).

**S5. Read `spec/FLAGS.md` and `spec/COMPILATION_REPORT.md` completely** before you write to the user.

**S6. Send the intake message.** Include, in this order:
1. The six limits from SKILL.md section 1.
2. The flags, grouped *Blocks* (F-01, F-03), *Limits what the system can answer* (F-04, F-06, F-09, F-10, F-14), *Needs your sign-off* (F-12/D3, D8, F-13/D9), *Awareness* (F-02, F-05, F-07, F-08, F-11, F-15 to F-18), each with the user's options.
3. One RESOURCE REQUEST block each for R1, R2, R3, R4, R5 (`R5_pip` first), R7, R9; R8 only if backup was mentioned.
4. Decisions D1, D2, D3, D8 with defaults.
5. The sentence: "To see the whole pipeline on the AI drafts first, reply `RUN ON DRAFT`."
Then STOP.

**S7. Record the user's answers.** Write `.agent/resources.json` (paths and statuses only, never secrets):
```json
{
  "R1_flags": {"F-01": "pending|A|B|C", "F-03": "real_file|accept_draft", "F-04": "extend_schema|accept_limit", "F-06": "list_provided|pending", "F-10": "table_provided|policy_only"},
  "R2_formats": {"student_id": "example", "course_id": "example", "semester": "example", "course_catalogue": "provided|none"},
  "R3_colab": {"status": "will_operate"},
  "R4_drive_folder": {"status": "will_create", "name": "eligibility-slm"},
  "R5": {"pip": true, "model_download_in_colab": true, "docs_lookup": false},
  "R7_phrasings": {"status": "provided|skipped", "location": "docs/phrasings.txt"},
  "mode": "verified|draft"
}
```
Then record each approval and decision:
```bash
python scripts/agent_state.py approve R5_pip "<user's words>"
python scripts/agent_state.py approve R5_model_download "<user's words>"
python scripts/agent_state.py decide D1 "open-book"
python scripts/agent_state.py decide D2 "Qwen2.5-1.5B-Instruct license accepted"
python scripts/agent_state.py decide D3 "failure_first"
python scripts/agent_state.py decide D8 "NOT_APPLICABLE kept"
```
D1 answered closed-book, or D8 refused: raise `E-POLICY-001` (explain; do not build it).

**S8. Complete.**
```bash
python scripts/agent_state.py start 00
python scripts/agent_state.py complete 00
```

## 4. Tests
None in this phase.

## 5. Checkpoints

| ID | Command / evidence | PASS when |
|---|---|---|
| CP-00-1 | `python scripts/preflight.py` | prints `"python_ok": true`, exit 0 |
| CP-00-2 | `python scripts/agent_state.py status` | phases 00-09 listed; 00 `in_progress` or `done` |
| CP-00-3 | `cat .agent/resources.json` | R1.F-01 answered, R2 and R3 and R4 not pending, `mode` set |
| CP-00-4 | `python scripts/agent_state.py need R5_pip` | prints `approved` |
| CP-00-5 | `python scripts/agent_state.py status` | decisions D1, D2, D3, D8 recorded |

## 6. Errors

| Code | Condition | Action |
|---|---|---|
| `E-ENV-PY` | Python < 3.10 | stop, ask the user to install 3.10+ |
| `E-RES-MISSING` | no answer on F-01, or R2 missing | stop, re-ask |
| `E-RES-DENIED` | `R5_pip` refused | stop; nothing can be installed or tested |
| `E-POLICY-001` | closed-book requested, D8 refused, or an external API requested | stop, explain, ask for a compliant choice |
| `E-ENV-HW` | preflight shows RAM or disk too low for a ~1.5B Q4 GGUF | report the numbers, ask |

## 7. Exit
Phase report. Wait for nothing further unless a resource is still `pending`.
