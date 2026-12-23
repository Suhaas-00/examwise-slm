# Exam Eligibility SLM — Project Development Phases and Implementation Roadmap

> **Document Basis:** This roadmap reflects the actual 10-phase implementation architecture encoded in `scripts/agent_state.py` (`PHASES`), `.agent/state.json`, `phases/PHASE_00_PREFLIGHT.md` through `phases/PHASE_09_HARDENING_RELEASE.md`, and the verified artifacts in `spec/`, `src/elig/`, `scripts/`, `tests/`, `data/`, `models/`, and `reports/`.

---

## Table of Contents

1. [Overall Project Lifecycle](#1-overall-project-lifecycle)
2. [Phase Dependency Diagram](#2-phase-dependency-diagram)
3. [End-to-End Implementation Flowchart](#3-end-to-end-implementation-flowchart)
4. [Detailed Phase Breakdown (Phases 00–09)](#4-detailed-phase-breakdown-phases-0009)
   - [Phase 00: Preflight and Resource Intake](#phase-00-preflight-and-resource-intake)
   - [Phase 01: Spec Contract, Compiled Rules, and Human Verification](#phase-01-spec-contract-compiled-rules-and-human-verification)
   - [Phase 02: Oracle, Prompts, and Sampling](#phase-02-oracle-prompts-and-sampling)
   - [Phase 03: Golden Benchmark Lock and Arbitration](#phase-03-golden-benchmark-lock-and-arbitration)
   - [Phase 04: Training Dataset Generation](#phase-04-training-dataset-generation)
   - [Phase 05: Colab Fine-Tuning](#phase-05-colab-fine-tuning)
   - [Phase 06: GGUF Export and Local Load](#phase-06-gguf-export-and-local-load)
   - [Phase 07: Runtime Pipeline](#phase-07-runtime-pipeline)
   - [Phase 08: Evaluation and Release Gates](#phase-08-evaluation-and-release-gates)
   - [Phase 09: Hardening and Release](#phase-09-hardening-and-release)
5. [Milestones and Deliverables](#5-milestones-and-deliverables)
6. [Completed vs. Incomplete Phases](#6-completed-vs-incomplete-phases)
7. [Identified Implementation Gaps](#7-identified-implementation-gaps)
8. [Remaining Work](#8-remaining-work)
9. [Final Production-Readiness Checklist](#9-final-production-readiness-checklist)

---

## 1. Overall Project Lifecycle

The project is structured as a deterministic, hash-tracked 10-phase pipeline managed by `scripts/agent_state.py` and persisted in `.agent/state.json`. Each phase declares explicit upstream dependencies and required output artifacts. Completing or re-running an upstream phase hashes its artifacts (SHA-256) and automatically marks dependent downstream phases as `stale`, ensuring train/serve parity and preventing silent spec drift.

Currently:
- **Phases 00–07** are marked `done` in `.agent/state.json` (executed under delegated draft mode `MODE=draft`).
- **Phase 08** is marked `in_progress` because `reports/eval_golden.json` executed against `models/gguf/eligibility-slm.Q4_K_M.gguf` and **failed 6 of 9 release gates** (`passed: false`).
- **Phase 09** is marked `pending` and has not been executed.

---

## 2. Phase Dependency Diagram

```mermaid
flowchart LR
    P00["Phase 00: Preflight"] --> P01["Phase 01: Spec Contract"]
    P01 --> P02["Phase 02: Oracle, Prompts & Sampling"]
    P02 --> P03["Phase 03: Golden Lock & Arbitration"]
    P03 --> P04["Phase 04: Training Dataset"]
    P04 --> P05["Phase 05: Colab Fine-Tuning"]
    P05 --> P06["Phase 06: GGUF Export & Local Load"]
    P02 --> P07["Phase 07: Runtime Pipeline"]
    P06 --> P07
    P03 --> P08["Phase 08: Evaluation & Release Gates"]
    P07 --> P08
    P08 --> P09["Phase 09: Hardening & Release"]
```

---

## 3. End-to-End Implementation Flowchart

```mermaid
flowchart TD
    A["Inspect Env (preflight.py)"] --> B["Compile & Validate Spec (validate_spec.py)"]
    B --> C["Build Oracle, Prompts & Sampler (elig.oracle, prompts, sampling)"]
    C --> D["Cross-Check 183 Golden + 38 Extra Cases (crosscheck_golden.py)"]
    D --> E["Generate Leakage-Free Dataset (build_dataset.py)"]
    E --> F["Train Qwen2.5-1.5B QLoRA on Colab T4 (train_colab.ipynb)"]
    F --> G["Verify Train Report & GGUF Hashes (verify_train_report.py)"]
    G --> H["Smoke-Test Local GGUF Parity (smoke_gguf.py)"]
    H --> I["Seed SQLite & Test Offline Pipeline (seed_db.py, runtime_smoke.py)"]
    I --> J["Run Full Golden & Holdout Gates (eval_golden.py)"]
    J -->|Gates Pass| K["Red-Team, Licenses, Lockfile & Release Report (redteam.py, make_release_report.py)"]
    J -->|Gates Fail - Current State| L["Diagnose Parity / Retrain / Tune & Re-run Phase 05-08"]
```

---

## 4. Detailed Phase Breakdown (Phases 00–09)

### Phase 00: Preflight and Resource Intake
- **Objective:** Verify local Python environment, hardware resources, installed packages, and record user approvals/delegations before modifying or building artifacts.
- **Detailed Explanation:** Establishes baseline environment constraints offline without network calls and initializes `.agent/state.json` and `.agent/resources.json`.
- **Tasks and Implementation Activities:**
  1. Run `python scripts/agent_state.py init`.
  2. Run `python scripts/preflight.py` to probe Python version (`>= 3.10`), OS, CPU, RAM, free disk, and module availability (`yaml`, `pytest`, `llama_cpp`, `gradio`, `pydantic`).
  3. Record user delegation decisions (`R5_pip`, `R5_model_download`) in `.agent/state.json` and `.agent/resources.json`.
- **Relevant Modules, Files, and Components:** `scripts/preflight.py`, `scripts/agent_state.py`, `.agent/preflight.json`, `.agent/resources.json`, `.agent/state.json`.
- **Technologies and Dependencies:** Python stdlib (`importlib.util`, `json`, `os`, `platform`, `shutil`, `sys`).
- **Inputs and Outputs:** Input: host OS/Python environment. Output: `.agent/preflight.json`.
- **Internal Workflow:** Checks `sys.version_info >= (3, 10)`, inspects `/proc/meminfo` (if Linux), checks module specs, writes JSON report.
- **Dependencies on Other Phases:** None (root phase).
- **Testing and Validation Requirements:** Exit code `0` from `scripts/preflight.py`.
- **Completion Criteria:** `.agent/preflight.json` exists and is hashed in `.agent/state.json`.
- **Actual Implementation Status:** **Done** (`2026-11-23 11:12:55`). Note: original sandbox had only `yaml` installed; current Windows environment has all 5 modules installed.

---

### Phase 01: Spec Contract, Compiled Rules, and Human Verification
- **Objective:** Establish the machine-executable rule specification (`spec/rules.compiled.yml`), question templates (`spec/questions.json`), schema (`spec/record_schema.json`), and validation suite (`elig.validate`).
- **Detailed Explanation:** Translates the 42 human-authored ordinance clauses in `spec/rules.yml` into 38 executable clauses across 17 topics plus 4 `not_compiled` policy-only clauses, and validates all field paths, operators, numeric provenance, and question slots.
- **Tasks and Implementation Activities:**
  1. Author/compile `spec/rules.compiled.yml` and `spec/COMPILATION_REPORT.md`.
  2. Document open issues in `spec/FLAGS.md` (`F-00` through `F-18`) and draft `spec/questions.json` (because the user's `questions.json` was byte-identical to `test.json`).
  3. Implement `src/elig/common.py`, `src/elig/validate.py`, `scripts/validate_spec.py`, and `tests/test_spec.py`.
- **Relevant Modules, Files, and Components:** `spec/rules.yml`, `spec/rules.compiled.yml`, `spec/record_schema.json`, `spec/questions.json`, `spec/FLAGS.md`, `spec/COMPILATION_REPORT.md`, `src/elig/common.py`, `src/elig/validate.py`, `scripts/validate_spec.py`, `tests/test_spec.py`.
- **Technologies and Dependencies:** `PyYAML`, `pytest`.
- **Inputs and Outputs:** Inputs: `spec/rules.yml`, `spec/record_schema.json`. Outputs: `spec/rules.compiled.yml`, `spec/questions.json`, `reports/validation_report.txt`.
- **Internal Workflow:** `validate_spec.py` invokes `elig.validate.run_all()`, checks `E-*` errors, prints `F-*` flags, and exits `0` in `--allow-draft` mode.
- **Dependencies on Other Phases:** Phase 00.
- **Testing and Validation Requirements:** `python scripts/validate_spec.py --allow-draft` exits `0`; all 9 tests in `tests/test_spec.py` pass.
- **Completion Criteria:** All 7 required artifacts hashed in `.agent/state.json`.
- **Actual Implementation Status:** **Done (Draft Mode)** (`2026-11-23 11:13:29`). `rules.compiled.yml` remains `verified: false` (`--require-verified` still fails with `E-GATE-VERIFY`).

---

### Phase 02: Oracle, Prompts, and Sampling
- **Objective:** Build the deterministic rule oracle (for build-time labeling), shared prompt/schema builders (for train/serve parity), and synthetic record sampler.
- **Detailed Explanation:** Ensures that training data generation and runtime inference share identical prompt formatting (`elig.prompts`) while keeping `elig.oracle` and `elig.sampling` strictly isolated from runtime code.
- **Tasks and Implementation Activities:**
  1. Implement `src/elig/oracle.py` (`resolve_v`, `eval_cond`, `decide`, `aggregate`).
  2. Implement `src/elig/prompts.py` (`EXTRACT_SCHEMA`, `DECIDE_SCHEMA`, `AGGREGATE_SCHEMA`, `POLICY_SCHEMA`, and prompt builders).
  3. Implement `src/elig/sampling.py` (`sample_facts`, `snap`, `fit_scope`, `inject_nulls`, `sample_for_clause`).
  4. Write unit tests in `tests/test_core_unit.py`.
- **Relevant Modules, Files, and Components:** `src/elig/oracle.py`, `src/elig/prompts.py`, `src/elig/sampling.py`, `tests/test_core_unit.py`.
- **Technologies and Dependencies:** Python stdlib (`operator`, `json`, `random`, `re`).
- **Inputs and Outputs:** Inputs: `spec` bundle. Outputs: `decide()` / `aggregate()` dicts, formatted prompt strings, synthetic `facts` dicts.
- **Internal Workflow:** `sample_for_clause()` generates realistic boundary-heavy records; `oracle.decide()` labels them; `prompts.py` formats them without student free text in `DECIDE`/`AGGREGATE`.
- **Dependencies on Other Phases:** Phase 01.
- **Testing and Validation Requirements:** All 11 tests in `tests/test_core_unit.py` pass.
- **Completion Criteria:** `oracle.py`, `prompts.py`, and `sampling.py` hashed in `.agent/state.json`.
- **Actual Implementation Status:** **Done** (`2026-11-23 11:14:01`). Verified live via `pytest -q`.

---

### Phase 03: Golden Benchmark Lock and Arbitration
- **Objective:** Cross-check the 183 user-provided golden cases (`spec/test.json`) and 38 extra edge cases (`spec/test_extra.json`) against `elig.oracle` and arbitrate any disagreements.
- **Detailed Explanation:** Identifies discrepancies between the compiled rules and golden expectations before generating training data. Case 9 (`R04-MSE-REPEAT-LIMIT`) disagreed (`golden=INSUFFICIENT_RECORD` vs `oracle=ELIGIBLE`), and was recorded as accepted under delegation in `spec/decisions.yml`.
- **Tasks and Implementation Activities:**
  1. Author `spec/test_extra.json` (9 `S9xxx` fixtures, 38 `decide_cases_extra`, 23 `extract_cases`, 6 `policy_cases`, 15 `e2e_cases`, and `meta.gates`).
  2. Run `python scripts/crosscheck_golden.py` to generate `reports/golden_crosscheck.json`.
  3. Record Case 9 acceptance in `spec/decisions.yml`.
- **Relevant Modules, Files, and Components:** `spec/test.json`, `spec/test_extra.json`, `spec/decisions.yml`, `scripts/crosscheck_golden.py`, `reports/golden_crosscheck.json`, `tests/test_oracle_golden.py`.
- **Technologies and Dependencies:** `elig.oracle`, `elig.common`, `hashlib`.
- **Inputs and Outputs:** Inputs: `spec/test.json`, `spec/test_extra.json`, `spec/decisions.yml`. Output: `reports/golden_crosscheck.json`.
- **Internal Workflow:** Runs `oracle.decide()` on all 183 golden + 38 extra cases; fails if any disagreement is outside `accepted_golden_disagreements`.
- **Dependencies on Other Phases:** Phase 02.
- **Testing and Validation Requirements:** `crosscheck_golden.py` outputs `result: AGREE`; all 5 tests in `tests/test_oracle_golden.py` pass.
- **Completion Criteria:** `test.json`, `test_extra.json`, `decisions.yml`, and `golden_crosscheck.json` hashed in `.agent/state.json`.
- **Actual Implementation Status:** **Done (Delegated)** (`2026-11-23 11:14:43`). Human confirmation of Case 9 (`F-01`) and `meta.gates` (`PROPOSED_CONFIRM_AT_DECISION_D4`) remains open.

---

### Phase 04: Training Dataset Generation
- **Objective:** Generate deterministic, leakage-free training, validation, and holdout extraction datasets (`train.jsonl`, `val.jsonl`, `holdout_extract.jsonl`).
- **Detailed Explanation:** Synthesizes 4,936 training/validation chat-completion rows across `extract` (1,800), `decide` (1,689), `aggregate` (925), and `policy` (522), plus 244 `holdout_extract.jsonl` rows, while asserting zero overlap with golden or holdout prompts.
- **Tasks and Implementation Activities:**
  1. Run `python scripts/build_dataset.py` with `--seed 1234`, `--val-fraction 0.05`.
  2. Verify reproducibility, leakage assertions, verdict coverage, and token budget via `tests/test_build_dataset.py`.
- **Relevant Modules, Files, and Components:** `scripts/build_dataset.py`, `data/train.jsonl`, `data/val.jsonl`, `data/holdout_extract.jsonl`, `data/dataset_manifest.json`, `tests/test_build_dataset.py`.
- **Technologies and Dependencies:** `elig.oracle`, `elig.prompts`, `elig.sampling`, `elig.common`.
- **Inputs and Outputs:** Inputs: `spec/` files. Outputs: `data/train.jsonl` (4,690 rows), `data/val.jsonl` (246 rows), `data/holdout_extract.jsonl` (244 rows), `data/dataset_manifest.json`.
- **Internal Workflow:** Pre-computes golden prompts, samples balanced per-clause and per-topic records, generates policy/extract variants, splits 95/5, asserts no leakage, writes manifest with SHA-256 hashes.
- **Dependencies on Other Phases:** Phase 03.
- **Testing and Validation Requirements:** `leakage_check: PASSED`; all 5 tests in `tests/test_build_dataset.py` pass.
- **Completion Criteria:** All 4 `data/` files hashed in `.agent/state.json`.
- **Actual Implementation Status:** **Done** (`2026-11-23 11:15:31`).

---

### Phase 05: Colab Fine-Tuning
- **Objective:** Generate the Google Colab QLoRA training notebook, fine-tune `Qwen2.5-1.5B-Instruct` on a Tesla T4 GPU, and verify the returned training report and GGUF hashes.
- **Detailed Explanation:** Because the local environment lacks a training GPU, `scripts/make_colab_nb.py` builds a 10-cell notebook (`colab/train_colab.ipynb`) that verifies dataset SHA-256 hashes on Google Drive, trains with Unsloth (`r=16`, `epochs=2`, `lr=2e-4`, `train_on_responses_only`), exports `Q4_K_M` and `Q8_0` GGUFs, and writes `reports/train_report.json`.
- **Tasks and Implementation Activities:**
  1. Generate `colab/train_colab.ipynb` via `scripts/make_colab_nb.py`.
  2. Stage `colab_upload/eligibility-slm/` and execute notebook on Colab Tesla T4.
  3. Download GGUFs to `models/downloads/` and `reports/train_report.json`; validate via `python scripts/verify_train_report.py`.
- **Relevant Modules, Files, and Components:** `scripts/make_colab_nb.py`, `scripts/verify_train_report.py`, `colab/train_colab.ipynb`, `reports/train_report.json`, `New folder/eligibility-slm/`.
- **Technologies and Dependencies:** Google Colab (Tesla T4), `unsloth==2026.11.11`, `trl==1.15.0`, `transformers==5.17.0`, `peft==0.21.2`, `torch==2.14.1+cu130`, `datasets`.
- **Inputs and Outputs:** Inputs: `data/train.jsonl`, `data/val.jsonl`, `data/dataset_manifest.json`. Outputs: `reports/train_report.json`, `models/downloads/gguf_q4/*.gguf`, `models/downloads/gguf_q8/*.gguf`.
- **Internal Workflow:** Notebook checks SHA-256 -> loads 4-bit base model -> applies chat template & masks user turns -> trains 2 epochs (`train_runtime_s: 3325.582`, `final_train_loss: 0.0693`, `val_exact_match_first100: 0.96`) -> exports GGUFs -> `verify_train_report.py` confirms all hashes.
- **Dependencies on Other Phases:** Phase 04.
- **Testing and Validation Requirements:** `python scripts/verify_train_report.py` prints `TRAIN REPORT OK` and exits `0` (verified live).
- **Completion Criteria:** `colab/train_colab.ipynb` and `reports/train_report.json` hashed in `.agent/state.json`.
- **Actual Implementation Status:** **Done** (`2026-11-25 15:45:53`).

---

### Phase 06: GGUF Export and Local Load
- **Objective:** Place the quantized GGUF model in `models/gguf/` and verify local `llama-cpp-python` inference parity and latency against `data/val.jsonl`.
- **Detailed Explanation:** Tests whether the local `llama-cpp-python` runtime + JSON schema grammar reproduces the accuracy observed inside the Colab notebook.
- **Tasks and Implementation Activities:**
  1. Copy `Qwen2.5-1.5B-Instruct.Q4_K_M.gguf` to `models/gguf/eligibility-slm.Q4_K_M.gguf`.
  2. Run `python scripts/smoke_gguf.py --gguf models/gguf/eligibility-slm.Q4_K_M.gguf`.
- **Relevant Modules, Files, and Components:** `scripts/smoke_gguf.py`, `models/gguf/eligibility-slm.Q4_K_M.gguf`, `reports/gguf_smoke.json`.
- **Technologies and Dependencies:** `llama-cpp-python`, `elig.runtime.LlamaCppModel`.
- **Inputs and Outputs:** Inputs: GGUF file, `data/val.jsonl`, `reports/train_report.json`. Output: `reports/gguf_smoke.json`.
- **Internal Workflow:** Shuffles `val.jsonl` (`Random(7)`), evaluates 60 rows, computes `json_equal_rate`, `invalid_json`, `latency_mean_s`, and compares against `notebook_val_exact_match_first100`.
- **Dependencies on Other Phases:** Phase 05.
- **Testing and Validation Requirements:** `smoke_gguf.py` exits `0` when `invalid_json == 0`, `sha_in_train_report == True`, and `template_parity_suspect == False`.
- **Completion Criteria:** GGUF and `reports/gguf_smoke.json` hashed in `.agent/state.json`.
- **Actual Implementation Status:** **Marked `done` in `.agent/state.json` (`2026-11-25 21:04:42`), but `reports/gguf_smoke.json` recorded `template_parity_suspect: true`** (`json_equal_rate: 0.7833` vs notebook `0.96`, `latency_mean_s: 7.514s`).

---

### Phase 07: Runtime Pipeline
- **Objective:** Implement the production offline runtime (`Pipeline`, SQLite store, CLI, Gradio UI) and verify end-to-end execution with network sockets blocked.
- **Detailed Explanation:** Connects `EXTRACT` -> SQLite `lookup()` -> `DECIDE` loop -> `AGGREGATE` (or `POLICY` / clarifying `reply`) without ever importing `oracle.py` or `sampling.py`.
- **Tasks and Implementation Activities:**
  1. Implement `src/elig/runtime.py`, `src/elig/cli.py`, `src/elig/ui.py`, `cli.py`, `ui.py`, and `scripts/seed_db.py`.
  2. Seed `data/records.db` (97 fact rows for 9 `S9xxx` fixtures).
  3. Run `tests/test_runtime_pipeline.py` and `scripts/runtime_smoke.py --backend gguf --offline`.
- **Relevant Modules, Files, and Components:** `src/elig/runtime.py`, `src/elig/cli.py`, `src/elig/ui.py`, `cli.py`, `ui.py`, `scripts/seed_db.py`, `scripts/runtime_smoke.py`, `data/records.db`, `reports/runtime_smoke.json`, `tests/test_runtime_pipeline.py`.
- **Technologies and Dependencies:** `sqlite3`, `llama-cpp-python`, `gradio`, `socket` (for `--offline` enforcement).
- **Inputs and Outputs:** Inputs: natural-language question, `data/records.db`, GGUF model. Outputs: structured verdict/policy/reply dict, `reports/audit.jsonl`, `reports/runtime_smoke.json`.
- **Internal Workflow:** `Pipeline.answer()` executes `EXTRACT`, routes by intent/reply, queries SQLite, runs `DECIDE` per clause, runs `AGGREGATE`, and logs trace.
- **Dependencies on Other Phases:** Phase 06, Phase 02.
- **Testing and Validation Requirements:** All 7 tests in `tests/test_runtime_pipeline.py` pass; `runtime_smoke.py --offline` passes all 6 cases.
- **Completion Criteria:** Runtime files and `reports/runtime_smoke.json` hashed in `.agent/state.json`.
- **Actual Implementation Status:** **Marked `done` in `.agent/state.json` (`2026-11-25 21:09:57`), though `reports/runtime_smoke.json` shows `all_ok: false`** (4/6 passed; `XX-03` and `XX-14` failed on `Q4_K_M`). All 7 stub/AST unit tests in `test_runtime_pipeline.py` pass live.

---

### Phase 08: Evaluation and Release Gates
- **Objective:** Evaluate the fine-tuned GGUF model against the full golden, extra, holdout extraction, policy, and E2E benchmarks, enforcing zero hallucinations and zero invalid JSON.
- **Detailed Explanation:** Runs `scripts/eval_golden.py` (using `elig.evaluate.run_eval`) across 182 active golden cases (case 9 skipped), 38 extra decide cases, 23 extract cases, 244 holdout extract cases, 6 policy cases, and 15 E2E pipeline cases.
- **Tasks and Implementation Activities:**
  1. Implement `src/elig/evaluate.py`, `scripts/eval_golden.py`, and `tests/test_eval_harness.py`.
  2. Verify harness integrity with `--backend stub` (`tests/test_eval_harness.py`).
  3. Run `scripts/eval_golden.py --backend gguf --gguf models/gguf/eligibility-slm.Q4_K_M.gguf --out reports/eval_golden.json`.
- **Relevant Modules, Files, and Components:** `src/elig/evaluate.py`, `scripts/eval_golden.py`, `tests/test_eval_harness.py`, `reports/eval_golden.json`.
- **Technologies and Dependencies:** `elig.runtime`, `elig.prompts`, `elig.common`, `re`.
- **Inputs and Outputs:** Inputs: GGUF model, `spec/`, `data/holdout_extract.jsonl`. Output: `reports/eval_golden.json`.
- **Internal Workflow:** Evaluates all 6 sections, checks `numbers_ok()` and `ids_ok()`, compares rates against `spec/test_extra.json:meta.gates`.
- **Dependencies on Other Phases:** Phase 07, Phase 03.
- **Testing and Validation Requirements:** `test_eval_harness.py` (7 tests) passes; `eval_golden.py --backend gguf` exits `0` with `passed: true`.
- **Completion Criteria:** `reports/eval_golden.json` passes all 9 gates and is hashed in `.agent/state.json`.
- **Actual Implementation Status:** **In Progress (Blocked on Gate Failures).** `reports/eval_golden.json` exists and reports **`passed: false`**:
  - Passing gates (3/9): `policy` (`6/6 = 100%`), `halluc_clauses` (`0.0`), `invalid_json` (`0.0`).
  - Failing gates (6/9): `decide_golden` (`166/182 = 91.21%` < `1.0`), `decide_extra` (`33/38 = 86.84%` < `1.0`), `aggregate_e2e` (`8/15 = 53.33%` < `1.0`), `extract` (`12/23 = 52.17%` < `0.95`), `holdout_extract` (`80/244 = 32.79%` < `0.95`), `halluc_numbers` (`2/558 = 0.0036` > `0.0`).

---

### Phase 09: Hardening and Release
- **Objective:** Perform adversarial red-team testing, verify third-party licenses, pin exact dependencies, assemble the final release report, and finalize user documentation.
- **Detailed Explanation:** Final verification gate before shipping the local SLM system.
- **Tasks and Implementation Activities:**
  1. Run `python scripts/redteam.py --gguf models/gguf/eligibility-slm.Q4_K_M.gguf` (10 prompt-injection and out-of-scope attacks against `S9002`).
  2. Verify all licenses in `LICENSES.md` and pin package versions in `requirements.lock`.
  3. Fix and run `scripts/make_release_report.py` to generate `reports/final_release.json`.
  4. Update `README.md` and `PROJECT_STATUS.md` with verified final metrics.
- **Relevant Modules, Files, and Components:** `scripts/redteam.py`, `scripts/make_release_report.py`, `LICENSES.md`, `requirements.lock` (not yet created), `reports/redteam.json` (not yet created), `reports/final_release.json` (not yet created), `README.md`.
- **Technologies and Dependencies:** `elig.runtime`, `pip freeze` (for lockfile).
- **Inputs and Outputs:** Inputs: passing Phase 08 report, GGUF model, `.agent/state.json`. Outputs: `reports/redteam.json`, `reports/final_release.json`, `requirements.lock`, verified `LICENSES.md`.
- **Internal Workflow:** Executes adversarial suite -> checks zero `ELIGIBLE`/leakage/errors -> assembles `final_release.json`.
- **Dependencies on Other Phases:** Phase 08.
- **Testing and Validation Requirements:** `redteam.py` exits `0` (`failures == 0`).
- **Completion Criteria:** `reports/final_release.json` and `README.md` hashed in `.agent/state.json`.
- **Actual Implementation Status:** **Pending (Not Started).** Note: `scripts/make_release_report.py` currently has a bug on line 15 (`load_spec('spec/rules.yml')` instead of `load_spec('spec')`).

---

## 5. Milestones and Deliverables

| Milestone | Phases | Key Deliverables | Status |
|---|---|---|---|
| **M1: Specification & Oracle** | 00–03 | `rules.compiled.yml`, `questions.json`, `elig.oracle`, `elig.prompts`, `golden_crosscheck.json` | Completed (Draft / Delegated) |
| **M2: Dataset & Training** | 04–05 | `train.jsonl` (4,690), `val.jsonl` (246), `holdout_extract.jsonl` (244), `train_colab.ipynb`, `train_report.json` | Completed |
| **M3: Local GGUF Runtime** | 06–07 | `eligibility-slm.Q4_K_M.gguf`, `runtime.py`, `cli.py`, `ui.py`, `records.db` | Completed in state (with smoke warnings/failures) |
| **M4: Gate Evaluation** | 08 | `eval_golden.json` | **In Progress (Failed 6/9 gates)** |
| **M5: Production Release** | 09 | `redteam.json`, `final_release.json`, `requirements.lock`, verified `LICENSES.md` | **Pending** |

---

## 6. Completed vs. Incomplete Phases

- **Completed (`done` in `.agent/state.json`):** Phases `00`, `01`, `02`, `03`, `04`, `05`, `06`, `07`.
- **Incomplete (`in_progress`):** Phase `08` (model ran against `eval_golden.py` and failed 6 of 9 release gates).
- **Not Started (`pending`):** Phase `09` (blocked until Phase `08` passes).

---

## 7. Identified Implementation Gaps

1. **Gate Failures in Phase 08 (`reports/eval_golden.json`):** `extract` (`52.17%`), `holdout_extract` (`32.79%`), `aggregate_e2e` (`53.33%`), `decide_golden` (`91.21%`), `decide_extra` (`86.84%`), and `halluc_numbers` (`2` occurrences) are below gate thresholds.
2. **Local vs. Colab Parity Gap (`reports/gguf_smoke.json`):** `template_parity_suspect: true` (`0.7833` local `Q4_K_M` vs `0.96` Colab).
3. **Runtime Smoke Failures (`reports/runtime_smoke.json`):** `XX-03` and `XX-14` failed (`all_ok: false`).
4. **Script Bug (`scripts/make_release_report.py`):** Line 15 passes `'spec/rules.yml'` to `load_spec()` instead of `'spec'`.
5. **Unverified Human Governance Items:** `rules.compiled.yml` (`verified: false`), `decisions.yml` (delegated), `test_extra.json` gates (`PROPOSED_CONFIRM_AT_DECISION_D4`), `LICENSES.md` (`NOT VERIFIED`).
6. **Spec & Schema Coverage Gaps:** 10 `rule_fields` missing from `record_schema.json` (`F-04`), `course_type` missing (`F-09`), `R19` missing 70/30 programme list (`F-06`), `R10`/`R17`/`R44`/`R46` policy-only (`F-10`), 8 clauses with `<= 1` training row (`F-13`), placeholder IDs/formats (`F-14`).
7. **Outdated Project Docs:** `README.md` and `PROJECT_STATUS.md` predate Phase 05–08 execution.

---

## 8. Remaining Work

1. **Evaluate `Q8_0` GGUF & Debug Parity Gap:** Test `models/downloads/gguf_q8/Qwen2.5-1.5B-Instruct.Q8_0.gguf` with `smoke_gguf.py` and `eval_golden.py` to separate quantization loss from chat-template mismatch.
2. **Improve `EXTRACT` / `DECIDE` / `AGGREGATE` Performance:** Expand extraction training diversity (to fix `holdout_extract` 32.79%), address the 8 low-coverage clauses, and retrain in Phase 05 if needed.
3. **Re-run Phase 08:** Achieve `passed: true` on `reports/eval_golden.json` and obtain human confirmation on `meta.gates` (`CONFIRMED`).
4. **Fix `scripts/make_release_report.py`:** Update `load_spec('spec/rules.yml')` to `load_spec('spec')`.
5. **Execute Phase 09:** Run `scripts/redteam.py`, verify `LICENSES.md`, create `requirements.lock`, run `scripts/make_release_report.py`, and update `README.md` / `PROJECT_STATUS.md`.

---

## 9. Final Production-Readiness Checklist

- [x] Offline environment preflight completed (`Phase 00`)
- [x] Spec validation passing in draft mode (`scripts/validate_spec.py --allow-draft`)
- [x] All 44 unit/integration tests passing (`python -m pytest -q`)
- [x] Deterministic, leakage-free dataset built and verified (`Phase 04`)
- [x] Colab QLoRA fine-tuning completed and hashes verified (`Phase 05`, `verify_train_report.py`)
- [ ] **Human verification of `spec/rules.compiled.yml`** (`verified: true`, `--require-verified` passes)
- [ ] **GGUF template parity verified** (`template_parity_suspect: false` in `reports/gguf_smoke.json`)
- [ ] **Runtime offline smoke test passing** (`all_ok: true` in `reports/runtime_smoke.json`)
- [ ] **All 9 Phase 08 evaluation gates passing** (`passed: true` in `reports/eval_golden.json`)
- [ ] **Human confirmation of release gates** (`gates_confirmed_by_human: true`)
- [ ] **Adversarial red-team suite passing** (`failures: 0` in `reports/redteam.json`)
- [ ] **Bug in `scripts/make_release_report.py` fixed** (`load_spec('spec')`)
- [ ] **Third-party licenses verified** (`LICENSES.md`) and **dependencies pinned** (`requirements.lock`)
- [ ] **Final release report generated** (`reports/final_release.json`) and **Phase 09 marked `done`**
