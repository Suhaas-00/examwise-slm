# PHASE 06: GGUF Export Check and Local Load

> Agent-only file. Read `SKILL.md` first. Follow literally.

| | |
|---|---|
| Depends on | Phase 05 |
| Produces | `models/gguf/eligibility-slm.Q4_K_M.gguf`, `scripts/smoke_gguf.py`, `reports/gguf_smoke.json` |
| Needs from user | `R5_pip` (to install `llama-cpp-python`); a decision only if the smoke fails |
| Exit gate | CP-06-1 to CP-06-5 PASS |

## 1. Entry checks
```bash
python scripts/agent_state.py check 06
python scripts/agent_state.py start 06
python scripts/agent_state.py need R5_pip
```

## 2. Why this phase exists
The model the user ships is the **quantised GGUF run by llama-cpp-python on CPU**, not the notebook model. Two things commonly break silently here: the chat template differing from training, and quantisation changing numeric behaviour (this task compares numbers). This phase catches both before any evaluation, and it is also where you measure real CPU latency, which the user needs because one ESE question costs 9 model calls.

## 3. Steps

**S1. Install the runtime** (approved by `R5_pip`): `pip install llama-cpp-python` (CPU build). If a compiler is needed and it fails: `E-ENV-PKG` with the output. Do not switch runtime (NN-15).

**S2. Place the chosen file.**
```bash
cp models/downloads/gguf_q4/*.gguf models/gguf/eligibility-slm.Q4_K_M.gguf
sha256sum models/gguf/eligibility-slm.Q4_K_M.gguf   # must be listed in reports/train_report.json gguf_sha256
```

**S3. Create the smoke script.**

**`scripts/smoke_gguf.py`**

```python
#!/usr/bin/env python3
"""Phase 06: load the exported GGUF locally and compare outputs with val labels (JSON equality).
UNTESTED against a real GGUF in this kit (no llama-cpp in the authoring sandbox)."""
import argparse, hashlib, json, random, statistics, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from elig import prompts as P
from elig.runtime import LlamaCppModel

SCHEMAS = {P.SYS_EXTRACT: P.EXTRACT_SCHEMA, P.SYS_DECIDE: P.DECIDE_SCHEMA, P.SYS_AGGREGATE: P.AGGREGATE_SCHEMA, P.SYS_POLICY: P.POLICY_SCHEMA}
ap = argparse.ArgumentParser(); ap.add_argument('--gguf', required=True); ap.add_argument('--n', type=int, default=60)
ap.add_argument('--n-ctx', type=int, default=4096); ap.add_argument('--out', default='reports/gguf_smoke.json'); a = ap.parse_args()
rows = [json.loads(l) for l in open(ROOT / 'data' / 'val.jsonl', encoding='utf-8')]
random.Random(7).shuffle(rows); rows = rows[:a.n]
m = LlamaCppModel(a.gguf, n_ctx=a.n_ctx); hits = bad = 0; lat = []; by = {}
for r in rows:
    sysm, user, gold = (x['content'] for x in r['messages'])
    t = time.time(); raw = m.generate(sysm, user, SCHEMAS[sysm]); lat.append(time.time() - t)
    try:
        ok = json.loads(raw) == json.loads(gold)
    except ValueError:
        ok = False; bad += 1
    hits += ok; by.setdefault(sysm.split('.')[0], []).append(ok)
sha = hashlib.sha256(Path(a.gguf).read_bytes()).hexdigest()
rep = {'gguf': a.gguf, 'gguf_sha256': sha, 'n': len(rows), 'json_equal_rate': hits / len(rows), 'invalid_json': bad,
       'by_task': {k: sum(v) / len(v) for k, v in by.items()}, 'latency_mean_s': round(statistics.mean(lat), 3), 'latency_max_s': round(max(lat), 3)}
tr = ROOT / 'reports' / 'train_report.json'
if tr.exists():
    t = json.load(open(tr)); rep['notebook_val_exact_match_first100'] = t.get('val_exact_match_first100')
    rep['sha_in_train_report'] = sha in set((t.get('gguf_sha256') or {}).values())
    gap = (t.get('val_exact_match_first100') or 0) - rep['json_equal_rate']
    rep['template_parity_suspect'] = gap > 0.10  # PROPOSED tolerance; see PHASE_06
Path(a.out).parent.mkdir(exist_ok=True); json.dump(rep, open(a.out, 'w'), indent=2); print(json.dumps(rep, indent=2))
sys.exit(0 if bad == 0 and not rep.get('template_parity_suspect') and rep.get('sha_in_train_report', True) else 1)
```

**S4. Run it.**
```bash
python scripts/smoke_gguf.py --gguf models/gguf/eligibility-slm.Q4_K_M.gguf --n 60
```
It samples 60 rows of all four tasks from `data/val.jsonl`, generates with schema-constrained decoding at temperature 0, and compares **parsed JSON equality** with the labels. It reports the rate per task, invalid JSON count, latency per call, the GGUF sha256, and whether that hash is in `train_report.json`.

**S5. Interpret (do not hide results).**
- Pass: `invalid_json == 0`, `sha_in_train_report == true`, `template_parity_suspect == false`.
- `template_parity_suspect` is true when the notebook's `val_exact_match_first100` exceeds the GGUF's `json_equal_rate` by more than **0.10**. That tolerance is PROPOSED, not established: show both numbers and let the user judge.
- If suspect, try in order, re-running the smoke after each and reporting each result: (1) pass `chat_format='chatml'` in `LlamaCppModel.__init__` (Qwen uses ChatML; show the one-line diff first); (2) test the `Q8_0` file (removes quantisation as a suspect; if only Q8_0 passes, that is decision **D6**); (3) raise `E-ENV-TEMPLATE` with both rates, the per-task breakdown and three failing examples.
- Report the latencies. The user decides whether CPU latency is acceptable: per question it is roughly (2 + clauses in the topic) calls, up to 9. Do not judge it yourself.
- The smoke rate is **not** the release metric. Golden evaluation is Phase 08.

**S6. Complete.** `python scripts/agent_state.py complete 06`

## 4. Tests
`smoke_gguf.py` is the test. It has not run against a real GGUF in the authoring environment.

## 5. Checkpoints

| ID | Command | PASS when |
|---|---|---|
| CP-06-1 | `sha256sum models/gguf/*.gguf` | hash listed in `reports/train_report.json` |
| CP-06-2 | `python scripts/smoke_gguf.py ...` | exit 0 |
| CP-06-3 | `reports/gguf_smoke.json` | `invalid_json` = 0 |
| CP-06-4 | same | `template_parity_suspect` false, or the user accepted the gap in writing |
| CP-06-5 | same | `latency_mean_s`, `latency_max_s` and the per-task rates pasted in the report |

## 6. Errors

| Code | Condition | Action |
|---|---|---|
| `E-ENV-PKG` | `llama-cpp-python` fails to install/import | report output, ask |
| `E-ENV-TEMPLATE` | parity suspect after S5 | report, ask |
| `E-STATE-STALE` | hash not in `train_report.json` | wrong/corrupt file: ask the user to re-download |
| `E-ENV-HW` | out of memory at load | report RAM from preflight; ask whether to try a smaller `n_ctx` |

## 7. Exit
Phase report with the smoke numbers pasted.
