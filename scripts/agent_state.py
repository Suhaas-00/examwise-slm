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
PHASES.update({
    'E0': ('Stabilise core', ['07'], ['scripts/prompt_snapshot.py', 'spec/golden/prompt_snapshot.json', 'scripts/diagnose_gguf.py',
           'reports/parity_diagnosis.json', 'reports/stage_attribution.json', 'scripts/render_status.py', 'requirements.lock',
           'LICENSES.md', 'reports/eval_golden.json', 'reports/redteam.json', 'reports/final_release.json']),
    'E1': ('Data layer, provenance, synthetic cohort', ['07'], ['src/elig/store/base.py', 'src/elig/store/sqlite_store.py',
           'spec/schema_relational.sql', 'scripts/gen_v_facts.py', 'scripts/gen_synthetic_university.py', 'scripts/validate_cohort.py',
           'tests/test_store_contract.py', 'tests/test_provenance.py', 'tests/test_cohort.py']),
    'E2': ('Sessions, orchestrator, guards, cache, API', ['E1'], ['src/elig/session.py', 'src/elig/orchestrator.py', 'src/elig/guards.py',
           'src/elig/cache.py', 'src/elig/audit.py', 'src/elig/api/app.py', 'tests/test_session_slots.py', 'tests/test_guards_cache.py',
           'tests/test_conversations.py', 'spec/golden/conversations.yml', 'reports/runtime_smoke.json']),
    'E3': ('Web UI', ['E2'], ['web/templates/base.html', 'web/static/app.js', 'web/static/app.css', 'config/missing_fields.yml',
           'config/suggestions.yml', 'tests/test_ui_states.py']),
    'E4': ('Authentication, roles, audit chain', ['E2'], ['src/elig/auth.py', 'src/elig/rbac.py', 'src/elig/api/staff.py',
           'scripts/verify_audit_chain.py', 'tests/test_security.py', 'tests/test_rbac_matrix.py', 'spec/golden/security.yml']),
    'E5': ('Rules governance', ['E0'], ['spec/rules_versions.yml', 'scripts/rules_release.py', 'tests/test_rules_registry.py']),
    'E6': ('ERP integration, privacy, shadow and pilot', ['E0', 'E3', 'E4', 'E5'], ['scripts/etl_erp.py', 'config/etl_mapping.yml',
           'scripts/shadow_compare.py', 'scripts/oracle_replay.py', 'tests/test_etl.py', 'reports/shadow_report.json']),
    'E7': ('Model v2 (session-aware EXTRACT)', ['E6'], ['scripts/gen_multiturn.py', 'reports/eval_golden_v2.json', 'reports/clause_nonregression.json']),
})
NO_REBASELINE = {'08', '09', 'E0', 'E6', 'E7'}      # their evidence is a model run: it must be re-run, never re-hashed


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
    s = json.loads(ST.read_text())
    for n, v in PHASES.items():
        s['phases'].setdefault(n, {'name': v[0], 'status': 'pending', 'artifacts': {}})
    return s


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
    if cmd == 'rebaseline':   # rebaseline "<reason>" 02 03 04 ...
        reason, targets = argv[2], argv[3:]
        bad = [m for m in targets if m in NO_REBASELINE]
        if bad:
            block('E-ENH-FROZEN', bad[0], f'{bad} hold model-run evidence; re-run them, do not re-hash', 'rebaseline refused')
        for m in sorted(targets):
            arts = {}
            for pat in PHASES[m][2]:
                f = files([pat])
                if not f:
                    block('E-STATE-MISSING', m, f'artifact missing: {pat}')
                arts.update({x: sha(x) for x in f})
            s['phases'][m].update({'status': 'done', 'artifacts': arts, 'rebaselined': {'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'reason': reason}})
        for m, (_, deps, _) in PHASES.items():          # anything depending on a rebaselined phase that is not itself rebaselined goes stale
            if m not in targets and any(d in targets for d in deps) and s['phases'][m]['status'] == 'done':
                s['phases'][m]['status'] = 'stale'
        save(s); print('rebaselined', sorted(targets)); return 0
    print(__doc__); return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
