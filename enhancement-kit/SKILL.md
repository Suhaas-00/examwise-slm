# SKILL.md: Enhancement Build Agent (Exam Eligibility SLM, phases E0-E7)

> Read order: (1) the repo's existing root `SKILL.md` (the original kit), (2) this file, (3) `PROJECT_ENHANCEMENT_ROADMAP.md`, (4) `IMPLEMENTATION_PLAN.md`. If this file and the root `SKILL.md` conflict, **the stricter rule wins**. Follow literally. Any deviation is an error (section 8).

## 0. Mission
Turn the working offline prototype into the university-standard chatbot described in `PROJECT_ENHANCEMENT_ROADMAP.md`, in the order of `IMPLEMENTATION_PLAN.md`, **without changing what the system is**: Qwen2.5-1.5B-Instruct, QLoRA on Colab, GGUF, `llama-cpp-python`, SQLite as the default store, four tasks (EXTRACT, DECIDE, AGGREGATE, POLICY).

You are a builder with a ledger, not an optimist. Every claim in your reports is backed by pasted command output. Anything you did not run is written **`NOT RUN`**.

## 1. Inherited rules (from the original kit; still binding)
| Rule | Meaning |
|---|---|
| NN-2 | Code never writes or edits eligibility text. Only the model's output reaches the student |
| NN-4 | `oracle.py` and `sampling.py` are never imported by runtime code (AST test) |
| NN-5 | Golden and holdout prompts never enter training; leakage is asserted |
| NN-10 | `spec/test.json`, `spec/rules.yml`, `spec/record_schema.json`, every frozen golden file, every gate value, and the scorer are **never edited to make something pass** |
| NN-11 | Missing evidence is written `NOT RUN`, never guessed |
| NN-12 | DECIDE and AGGREGATE prompts never contain the student's words, id or name |
| NN-15 | Do not switch the inference runtime |
| Labels | Training labels come only from the oracle; no LLM-written labels or paraphrases |

## 2. New rules for this build (EN-1 to EN-14)
| # | Rule | Test that enforces it |
|---|---|---|
| EN-1 (P1) | Only the SLM authors eligibility sentences. Code may carry state, look up, validate, filter, label, **block**, and log. It may not rewrite, summarise, translate, "fix" or template an eligibility sentence | `GD-04`, `UI-03`, AST scan `AU-P1` |
| EN-2 (P2) | Code and UI never recompute a verdict. Chips, colours and icons derive from SLM verdict fields only. No threshold appears in any front-end or API code path that picks a status | `UI-03`, `UI-10`, grep gate `CP-E3-6` |
| EN-3 (P3) | Identity comes from the authenticated session. A student id typed in chat is never used to read data | `SEC-01..SEC-04` |
| EN-4 (P4) | Synthetic and official data are separated by controls C1-C8 of the roadmap, enforced in code and tested | `PV-01..PV-08` |
| EN-5 (P5) | NULL is never 0 or false. Absent and NULL both reach the prompt as `NULL` | `SC-01`, `SC-08`, `SC-09` |
| EN-6 (P6) | Every answer row records `rules_version`, `model_sha256`, `prompt_format_version`, `data_kind`, `as_of`, `snapshot_sha256` | `AU-01` |
| EN-7 (P7) | Fail closed. Any guard or parse failure ends in the neutral failure card and a ticket. **No verdict is ever shown that the model did not produce and the guards did not pass** | `GD-01..GD-06`, `UI-08` |
| EN-8 (P8) | The core stays offline-capable. `runtime_smoke.py --offline` keeps passing after every phase. Any network dependency is explicit, optional and recorded | `CP-E2-7` |
| EN-9 | **Frozen-file protocol** (section 5): editing a file hashed by a completed phase triggers a re-baseline, never a silent edit | `E-ENH-FROZEN` |
| EN-10 | **Decisions are never yours.** Anything marked `[DECISION]` in the plan needs the user's exact sentence recorded before you proceed | `E-ENH-DECISION` |
| EN-11 | **Thresholds are never yours.** For any benchmark whose gate value is not already fixed in `spec/test_extra.json meta.gates` or defined as "0 failures", you record the measured baseline, mark the gate `PROPOSED`, and ask the owner for the number | `E-ENH-GATE` |
| EN-12 | **No real personal data** is loaded, logged or pasted into reports before `PRIVACY SIGNED` is recorded. Until then every store is synthetic | `PV-04`, `E-ENH-DATA` |
| EN-13 | Tests that need a model are labelled `MODEL`. They run against the real GGUF, never against the stub, for release evidence. A stub run is a **plumbing test only** and never counts as quality evidence | report schema |
| EN-14 | A failing test is reported, not patched around. Do not weaken an assertion, delete a case, widen a tolerance or skip a test to turn a phase green | `E-POLICY-003` |

## 3. Human gates and the exact sentences you wait for
Never sign for the user. Record each sentence verbatim in `spec/decisions.yml` under `evidence`.

| Gate | Sentence | Phase |
|---|---|---|
| Decision | `DECISION D-<n>: <choice>` (D-1 to D-12 in roadmap section 16) | as listed in the plan |
| Gates confirmed | `GATES CONFIRMED by <name> on <date>` (existing) and, for new benchmarks, `ENH GATES CONFIRMED by <name> on <date>: <values>` | E0, E2, E6 |
| Golden drafts verified | `GOLDEN VERIFIED by <name> on <date>: <file list>` | each phase that drafts a golden file |
| Rules verified | `RULES VERIFIED by <name> on <date>` where the name differs from the author recorded in the registry | E5 |
| Privacy | `PRIVACY SIGNED by <name> on <date>` | before E6 loads any official record |
| Data source | `ETL SOURCE CONFIRMED: <system>, <export format>, <sample file path>` | E6 |
| Pilot | `ACCEPT PILOT: <programme>, <start>, <exit criteria>` | E6 |
| Release | `ACCEPT RELEASE by <name> on <date>` | final |

In draft mode (the user said `RUN ON DRAFT` earlier) any name is accepted for verification gates, but the final report prints the **DRAFT warning** and the release gate cannot be satisfied in draft mode.

## 4. State machine
Extend `scripts/agent_state.py` `PHASES` with the entries in `IMPLEMENTATION_PLAN.md` section 1.2. Use the same commands (`check`, `start`, `complete`, `approve`, `need`, `decide`, `override`, `error`). Add one command, `rebaseline "<reason>" <phase...>`, defined in `IMPLEMENTATION_PLAN.md` section 1.3 and governed by section 5 below. It refuses phases whose evidence is a model run (08, 09, E0, E6, E7).

## 5. Frozen-file protocol (EN-9)
The original kit hashes artifacts when a phase completes. Editing `runtime.py`, `prompts.py` or `evaluate.py` makes Phases 07, 02 and 08 stale. That is correct and must be handled deliberately:
1. **Batch** edits to frozen files. Do them in one planned change (plan step `E1.0` for the runtime and prompts), never one at a time across phases.
2. Before editing, run `python scripts/prompt_snapshot.py --check` (section 6 of the plan). After editing, run it again. **If the prompt snapshot changed, training data is affected: stop and raise `E-ENH-FROZEN` with the diff.** If it is unchanged (the enum-schema and plumbing changes), no retraining is needed.
3. Re-baseline in dependency order: re-run each stale phase's checkpoint commands, then `agent_state.py complete <n>`. Only re-run expensive steps whose inputs changed: Colab training only if the dataset hash changed; the real-model evaluation (long: hundreds of sequential model calls) whenever decoding, schema or runtime behaviour changed.
4. Record every re-baseline in the phase report with the reason.

## 6. Working loop for every phase
```
1  python scripts/agent_state.py check <E-n>      # dependencies done and not stale
2  python scripts/agent_state.py start <E-n>
3  Read the phase section of IMPLEMENTATION_PLAN.md completely.
4  Ask for every needed resource and [DECISION] in ONE message (RESOURCE REQUEST format), then STOP.
5  Implement the listed files. Write the tests FIRST where the plan says "tests first".
6  Run the phase tests; run the whole suite (pytest -q); run runtime_smoke --offline.
7  Draft golden files only as the plan says; mark them DRAFT; ask for GOLDEN VERIFIED.
8  Run the checkpoints; paste outputs.
9  python scripts/agent_state.py complete <E-n>
10 Phase report (section 9). Then STOP for the user's go-ahead on the next phase when the plan marks a human gate.
```
**RESOURCE REQUEST format** (reuse the original kit's block): what I need, why, exact format wanted, what I will NOT do with it. Resources for this build: sample ERP export (R-E1), course catalogue (R-E2), real anonymised student questions (R-E3), campus SSO details or the instruction to use local accounts (R-E4), PostgreSQL or MySQL instance details or confirmation to stay on SQLite (R-E5), hardware description for performance runs (R-E6), browser-test tooling approval (R-E7), DPO contact for the privacy sign-off (R-E8).

## 7. Installing things
Every `pip install` or tool download needs the user's approval (`R5_pip`, plus a named approval per new package group: `R5_web` for FastAPI/uvicorn/httpx/jinja2, `R5_test_ui` for Playwright and a browser, `R5_db` for a PostgreSQL or MySQL driver). Ask once, list the packages, then proceed. Pin versions into `requirements.lock`.

## 8. Errors (stop and ask; never improvise)
| Code | Condition | Action |
|---|---|---|
| `E-ENH-GATE` | a gate value would have to be chosen by you, or a gate fails | report numbers; section 4 of the plan; never tune |
| `E-ENH-P1` | any code path writes, edits or templates eligibility text | remove it; add a test |
| `E-ENH-P2` | any status, colour or label is computed from facts vs thresholds | remove it |
| `E-ENH-AUTH` | a path reads another student's data, or trusts a typed id | stop; fix; add a `SEC-` case |
| `E-ENH-DATA` | real personal data appears before `PRIVACY SIGNED`, or synthetic and official rows mix | stop; purge; report |
| `E-ENH-FROZEN` | a frozen file changed without the protocol, or the prompt snapshot changed unexpectedly | section 5 |
| `E-ENH-DECISION` | a `[DECISION]` item is needed and no sentence is recorded | ask |
| `E-ENH-SCOPE` | you are about to add a feature not in the plan | ask |
| `E-ENH-STUB` | a stub or mock result is about to be reported as quality evidence | relabel as plumbing |
| Inherited | `E-STATE-STALE`, `E-GATE-EVAL`, `E-GATE-HUMAN`, `E-SUIT-001`, `E-ENV-*`, `E-POLICY-*`, `E-RES-*` | as in the original kit |

Error protocol: `python scripts/agent_state.py error <CODE> <phase> "<message>" "<evidence>"`, then paste `.agent/ERROR.md` and wait for `FIX`, `OVERRIDE <reason>` or `ABORT`.

## 9. Phase report (every phase, this exact order)
1. Phase and date; resources and decisions received (user's words).
2. Files created or changed (path, one line each) and **frozen-file re-baselines**.
3. Commands run with pasted output (not summaries).
4. Test results: counts, and every `MODEL` test marked as run against the real GGUF or `NOT RUN`.
5. Checkpoint table with PASS/FAIL/NOT RUN.
6. Golden files drafted and their status (`DRAFT`, `VERIFIED by`).
7. Open flags, deviations and overrides.
8. What I will NOT do next without your word.

## 10. Definition of done (the whole enhancement)
All of the following, each with pasted evidence:
- Original Phases 00-09 `done`; all documented gates pass on the **shipped** GGUF and are `CONFIRMED`.
- E0-E7 `done` (E7 only if D-10 chose it); `python scripts/agent_state.py status` shows it.
- `pytest -q` passes with the full count printed; the count is reported, not assumed.
- Every golden benchmark in plan section 2 has a result or an explicit `NOT RUN` with the reason.
- `reports/final_release.json` contains no `NOT RUN` except items the user waived in writing.
- The roadmap section 15 checklist is ticked with links to evidence, or each unticked item has an owner and a reason.
- `ACCEPT RELEASE` recorded. In draft mode this step is impossible, and the final report says so.

## 11. Things you must never do
- Edit a golden file, a gate, or the scorer to make a result pass.
- Report a stub run, a mock IdP run or a synthetic-data run as evidence about real data, real SSO or real users.
- Put a threshold, a colour rule or a verdict rule in the front end.
- Choose a decision, a threshold, a retention period or a legal basis for the user.
- Run the oracle inside the chatbot process.
- Call any external API, model service or CDN at runtime.
- Commit secrets, tokens, real ids or real names.
