# Exam Eligibility SLM — Complete Technical Documentation

> **Document Basis:** This documentation is derived directly from the source code, specifications, configuration files, datasets, model artifacts, execution reports, and live verification runs in the `eligibility-slm-project` repository. Where existing project markdown files (such as `README.md` and `PROJECT_STATUS.md`) conflict with the actual `.agent/state.json` and `reports/` artifacts, the observed code and execution artifacts are treated as authoritative.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Problem Statement and Project Objectives](#2-problem-statement-and-project-objectives)
3. [Project Scope and Boundaries](#3-project-scope-and-boundaries)
4. [Functional Requirements](#4-functional-requirements)
5. [Non-Functional Requirements](#5-non-functional-requirements)
6. [Complete Technology Stack](#6-complete-technology-stack)
7. [Development Environment and Dependencies](#7-development-environment-and-dependencies)
8. [Project Directory Structure](#8-project-directory-structure)
9. [System Architecture](#9-system-architecture)
10. [Detailed Module-by-Module Explanation](#10-detailed-module-by-module-explanation)
11. [Complete Source Code and Component Analysis](#11-complete-source-code-and-component-analysis)
12. [End-to-End Execution Workflow](#12-end-to-end-execution-workflow)
13. [Data Flow and Processing Pipeline](#13-data-flow-and-processing-pipeline)
14. [Algorithms and Technical Methodologies](#14-algorithms-and-technical-methodologies)
15. [API and Integration Documentation](#15-api-and-integration-documentation)
16. [Database and Data Management](#16-database-and-data-management)
17. [Configuration and Environment Setup](#17-configuration-and-environment-setup)
18. [Installation and Execution Instructions](#18-installation-and-execution-instructions)
19. [Input and Output Specifications](#19-input-and-output-specifications)
20. [Error Handling and Exception Management](#20-error-handling-and-exception-management)
21. [Testing and Validation](#21-testing-and-validation)
22. [Security and Performance Considerations](#22-security-and-performance-considerations)
23. [Deployment and Production Workflow](#23-deployment-and-production-workflow)
24. [Current Implementation Status](#24-current-implementation-status)
25. [Limitations and Identified Gaps](#25-limitations-and-identified-gaps)
26. [Future Improvements and Recommendations](#26-future-improvements-and-recommendations)
27. [Complete Technical Summary](#27-complete-technical-summary)

---

## 1. Project Overview

`eligibility-slm-project` is an offline-capable, local Small Language Model (SLM) system designed to answer university examination eligibility questions and examination policy queries from a structured rule specification (`spec/rules.yml` and `spec/rules.compiled.yml`) and a local SQLite student record store (`data/records.db`).

The core architectural principle of the project is **"only the SLM answers at runtime"**:
- **Build time:** A deterministic rule engine (`src/elig/oracle.py`) and synthetic sampler (`src/elig/sampling.py`) generate labeled multi-task training data (`data/train.jsonl`, `data/val.jsonl`) from the compiled rules and question templates (`spec/questions.json`).
- **Training time:** A `Qwen2.5-1.5B-Instruct` base model (`unsloth/Qwen2.5-1.5B-Instruct-bnb-4bit`) is QLoRA fine-tuned on Google Colab (Tesla T4 GPU) using `colab/train_colab.ipynb` and exported to quantized GGUF formats (`Q4_K_M` and `Q8_0`).
- **Runtime:** The fine-tuned GGUF model runs locally via `llama-cpp-python` (`LlamaCppModel` in `src/elig/runtime.py`) with JSON-schema-constrained decoding (`response_format={'type': 'json_object', 'schema': ...}`) and `temperature=0.0`. The runtime **never** imports `oracle.py` or `sampling.py` (enforced by an AST test in `tests/test_runtime_pipeline.py`). Runtime Python code performs only prompt construction, SQLite fact lookup, clause iteration, JSON shape validation, and audit logging.

---

## 2. Problem Statement and Project Objectives

### Problem Statement
University examination regulations span dozens of programme-specific, batch-specific, attendance, fee, hall-ticket, progression, and supplementary rules. Students ask natural-language questions that may:
1. Require checking multiple clauses against a student's structured academic record (e.g., MSE or ESE eligibility).
2. Miss required identifiers (`student_id`, `course`, `semester`, or `topic`), requiring clarification.
3. Ask general policy/procedure questions about specific clauses.
4. Be out of scope or contain prompt-injection attempts.

### Project Objectives
1. **Strict Train/Serve Parity:** Share exact prompt builders and canonical value formatting (`src/elig/common.py`, `src/elig/prompts.py`) between dataset generation and runtime inference.
2. **Offline Local Execution:** Run inference completely offline using a quantized 1.5B-parameter GGUF model on CPU via `llama-cpp-python`, with no external API keys or network calls.
3. **Structured, Auditable Outputs:** Constrain every model call to one of four JSON schemas (`EXTRACT_SCHEMA`, `DECIDE_SCHEMA`, `AGGREGATE_SCHEMA`, `POLICY_SCHEMA`) and log full execution traces to `reports/audit.jsonl`.
4. **Prompt-Injection Hardening:** Isolate student free text from record-decision (`DECIDE`) and aggregation (`AGGREGATE`) prompts so adversarial user text cannot alter structured facts or clause verdicts.
5. **Leakage-Free Golden Evaluation:** Maintain strict separation between training data and golden/holdout benchmarks (`spec/test.json`, `spec/test_extra.json`, `data/holdout_extract.jsonl`).

---

## 3. Project Scope and Boundaries

### In Scope
- **42 ordinance clauses** defined in `spec/rules.yml`, of which **38 clauses are compiled** into executable logic in `spec/rules.compiled.yml` and **4 clauses** (`R10-ESE-ATT-SHORTAGE-FINE`, `R17-SUPP-ATT`, `R44-CIA-REPEAT-PROCEDURE`, `R46-CIA-REPEAT-WINDOWS`) are policy-text-only (`not_compiled`).
- **17 exam topics** grouping the 38 compiled clauses (e.g., `mse_eligibility`, `ese_eligibility`, `course_pass`, `supplementary`, `special_supplementary`, `promotion`).
- **4 SLM tasks:** `EXTRACT`, `DECIDE`, `AGGREGATE`, and `POLICY`.
- **Interfaces:** Interactive CLI (`cli.py` / `src/elig/cli.py`) and Gradio web UI (`ui.py` / `src/elig/ui.py`).
- **Evaluation & Hardening Scripts:** Golden evaluation harness (`scripts/eval_golden.py`), GGUF smoke test (`scripts/smoke_gguf.py`), offline runtime smoke test (`scripts/runtime_smoke.py`), and adversarial red-team script (`scripts/redteam.py`).

### Out of Scope / Explicit Boundaries
- **No runtime deterministic fallback:** If the SLM produces invalid JSON or missing schema keys, `Pipeline.answer()` returns `SYSTEM_ERROR` rather than falling back to `oracle.py`.
- **No live university ERP integration:** Student records are stored in a local SQLite database (`data/records.db`), currently seeded with 9 synthetic `S9xxx` fixture records from `spec/test_extra.json`.
- **No course catalogue resolution:** Course IDs are extracted verbatim; course names cannot be mapped to codes.
- **Uncompiled / blocked rules:** `R10` (multi-branch fine/medical table), `R17`, `R44`, `R46` cannot produce record-based eligibility verdicts; `R19-70-30-CIA-40` is blocked on the missing `programme_list_70_30`.

---

## 4. Functional Requirements

| ID | Requirement | Implementation Reference |
|---|---|---|
| FR-1 | **Intent & Slot Extraction (`EXTRACT`)**: Classify user messages into `check_eligibility`, `policy_question`, or `out_of_scope`; extract `student_id`, `course`, `semester`, `topic`, `clause_ids`; generate clarifying `reply` when required slots are missing. | `src/elig/prompts.py` (`extract_prompt`, `EXTRACT_SCHEMA`), `src/elig/runtime.py` (`Pipeline.answer`) |
| FR-2 | **Record Lookup**: Retrieve student-level, semester-level, and course-level facts from SQLite `facts` table while preserving `NULL` vs `0`/`false`. | `src/elig/runtime.py` (`connect`, `seed`, `lookup`), `src/elig/common.py` (`fact_level`, `flatten`) |
| FR-3 | **Per-Clause Decision (`DECIDE`)**: Evaluate a single compiled clause against looked-up facts and return one of 5 verdicts (`ELIGIBLE`, `NOT_ELIGIBLE`, `INSUFFICIENT_RECORD`, `REFER_TO_AUTHORITY`, `NOT_APPLICABLE`), missing field paths, and explanation. | `src/elig/prompts.py` (`decide_prompt`, `DECIDE_SCHEMA`), `src/elig/oracle.py` (`decide`) |
| FR-4 | **Topic Aggregation (`AGGREGATE`)**: Combine per-clause `DECIDE` results using topic combination mode (`all` or `any`) and precedence rules (`aggregate_precedence_all` / `aggregate_precedence_any`). | `src/elig/prompts.py` (`aggregate_prompt`, `AGGREGATE_SCHEMA`), `src/elig/oracle.py` (`aggregate`) |
| FR-5 | **Policy Question Answering (`POLICY`)**: Answer questions about specific clauses using only the cleaned text of those clauses (`rules.yml`). | `src/elig/prompts.py` (`policy_prompt`, `POLICY_SCHEMA`), `src/elig/common.py` (`clause_text`, `policy_answer`) |
| FR-6 | **Spec Validation**: Validate `rules.compiled.yml`, `rules.yml`, `record_schema.json`, `questions.json`, `test.json`, and `test_extra.json` for schema consistency, number provenance, coverage, and flags. | `src/elig/validate.py` (`run_all`), `scripts/validate_spec.py` |
| FR-7 | **Leakage-Free Dataset Generation**: Build deterministic `train.jsonl`, `val.jsonl`, and `holdout_extract.jsonl` with SHA-256 manifest and assertions preventing golden/holdout prompt leakage. | `scripts/build_dataset.py`, `src/elig/sampling.py` |
| FR-8 | **Audit Logging**: Append JSONL trace records (timestamp, latency, question, prompt/output trace, final result) to `reports/audit.jsonl`. | `src/elig/runtime.py` (`Pipeline._done`) |

---

## 5. Non-Functional Requirements

- **Offline Operation:** Zero network calls at runtime. Verified via `scripts/runtime_smoke.py --offline`, which monkeypatches `socket.socket`, `socket.create_connection`, and `socket.getaddrinfo` to raise `RuntimeError` and sets `HF_HUB_OFFLINE=1`.
- **Determinism:** `temperature=0.0` in `LlamaCppModel.generate()`, seeded RNGs (`--seed 1234` in `build_dataset.py`, `random.Random(7)` in `smoke_gguf.py`), and deterministic prompt formatting (`fmt()`).
- **Generation Context & Token Budget:** `MAX_NEW_TOKENS = 1536` in `src/elig/runtime.py` and `colab/train_colab.ipynb` (longest training answer is ~2,602 chars / ~870 tokens). Model context window is `n_ctx=4096` at inference (`LlamaCppModel`) and `MAX_LEN = 2048` during training.
- **Anti-Hallucination & Safety Gates:** Defined in `spec/test_extra.json` (`meta.gates`, currently `status: "PROPOSED_CONFIRM_AT_DECISION_D4"`):
  - `hallucinated_number_rate_max`: `0.0`
  - `hallucinated_clause_rate_max`: `0.0`
  - `invalid_json_rate_max`: `0.0`
  - `decide_golden_exact_min`: `1.0`, `decide_extra_exact_min`: `1.0`, `aggregate_e2e_exact_min`: `1.0`, `policy_exact_min`: `1.0`
  - `extract_exact_min`: `0.95`, `holdout_extract_exact_min`: `0.95`
- **Local Latency (Measured in `reports/gguf_smoke.json`):** Mean `7.514 s` per model call, max `19.917 s` on the local CPU environment for `Q4_K_M`. Note that an `ese_eligibility` query requires 9 sequential model calls (1 `EXTRACT` + 7 `DECIDE` + 1 `AGGREGATE`).

---

## 6. Complete Technology Stack

| Layer | Technology / Library | Purpose |
|---|---|---|
| **Language** | Python `>= 3.10` (tested on `3.12.3` in Linux sandbox and Windows) | Core application, scripts, and tests |
| **Base Model** | `unsloth/Qwen2.5-1.5B-Instruct-bnb-4bit` | 1.5B parameter instruction-tuned LLM |
| **Fine-Tuning (Colab)** | `unsloth` (`2026.11.11`), `trl` (`1.15.0`), `transformers` (`5.17.0`), `peft` (`0.21.2`), `torch` (`2.14.1+cu130`), `datasets` | QLoRA SFT on Tesla T4 GPU and GGUF export |
| **Local Inference** | `llama-cpp-python` (`Llama`) | Local CPU GGUF inference with JSON schema grammar |
| **Database** | SQLite3 (Python stdlib `sqlite3`) | Local student/semester/course fact storage |
| **Spec & Config Parsing** | `PyYAML` (`yaml.safe_load`), `json` | Loading rules, schemas, questions, and test specs |
| **User Interfaces** | `gradio` (`gr.Interface`), `argparse` | Web UI (`ui.py`) and interactive CLI (`cli.py`) |
| **Testing** | `pytest` (plus fallback `scripts/run_tests_no_pytest.py`) | Unit, integration, AST, and golden-parity tests |

---

## 7. Development Environment and Dependencies

### Local Runtime Dependencies (`requirements.txt`)
```text
pyyaml
pytest
llama-cpp-python
gradio
```
- **Note:** `requirements.lock` is referenced in `LICENSES.md` and `requirements.txt` as a Phase 09 deliverable, but does not yet exist in the repository.
- **Verified in current Windows environment:** `yaml`, `pytest`, `llama_cpp`, `gradio`, and `pydantic` are all importable.
- **Original authoring sandbox (`.agent/preflight.json`):** Linux 6.18.44, Python 3.12.3, 1 CPU, 3.9 GB RAM, 10.6 GB free disk, where only `yaml` was installed.

### Colab Training Dependencies (Installed inside `colab/train_colab.ipynb`)
- `unsloth` (installed via `!pip install unsloth`), pulling `trl`, `peft`, `transformers`, `datasets`, and `torch`.
- Actual versions recorded during the completed Colab run (`reports/train_report.json`): `unsloth==2026.11.11`, `trl==1.15.0`, `transformers==5.17.0`, `peft==0.21.2`, `torch==2.14.1+cu130` on `Tesla T4`.

---

## 8. Project Directory Structure

```text
eligibility-slm-project/
├── cli.py                          # Root launcher -> src/elig/cli.py
├── ui.py                           # Root launcher -> src/elig/ui.py
├── requirements.txt                # Local runtime & test dependencies
├── train_colab.ipynb               # Root copy of Colab training notebook
├── .gitignore                      # Ignores __pycache__, GGUFs, records.db, audit.jsonl, ERROR.md
├── .agent/
│   ├── preflight.json              # Phase 00 environment snapshot
│   ├── resources.json              # Recorded user delegation & open flags
│   └── state.json                  # Phase 00-09 state machine & artifact SHA-256 hashes
├── colab/
│   └── train_colab.ipynb           # Generated QLoRA training notebook (10 cells)
├── colab_upload/eligibility-slm/   # Staged upload bundle for Google Drive
├── New folder/eligibility-slm/     # Downloaded Colab outputs (checkpoints 200/216, adapter, gguf_q4/q8, train_report.json)
├── data/
│   ├── train.jsonl                 # 4,690 training examples (~10.26 MB)
│   ├── val.jsonl                   # 246 validation examples (~544 KB)
│   ├── holdout_extract.jsonl       # 244 holdout extraction test cases (~1.07 MB)
│   ├── dataset_manifest.json       # Counts, distributions, SHA-256 hashes, leakage status
│   └── records.db                  # SQLite database (97 fact rows for 9 S9xxx fixtures)
├── models/
│   ├── downloads/gguf_q4/          # Downloaded Qwen2.5-1.5B-Instruct.Q4_K_M.gguf (986 MB)
│   ├── downloads/gguf_q8/          # Downloaded Qwen2.5-1.5B-Instruct.Q8_0.gguf
│   └── gguf/eligibility-slm.Q4_K_M.gguf  # Active local model (986,048,224 bytes)
├── spec/
│   ├── rules.yml                   # 42 human-authored ordinance clauses
│   ├── rules.compiled.yml          # 38 executable clauses, 17 topics, 4 not_compiled, 9 assumptions
│   ├── record_schema.json          # Official student/semester_record/course_record schema
│   ├── questions.json              # 29 question groups, 42 clause_phrases, surface_forms
│   ├── test.json                   # 183 golden clause-level test cases
│   ├── test_extra.json             # 9 fixtures, 38 decide_extra, 23 extract, 6 policy, 15 e2e cases, gates
│   ├── decisions.yml               # Delegated arbitration decisions (case 9 accepted)
│   ├── FLAGS.md                    # Open issues & design decisions (F-01 through F-18)
│   └── COMPILATION_REPORT.md       # Human-readable clause compilation table
├── src/elig/
│   ├── __init__.py                 # Package marker
│   ├── common.py                   # Spec loading, canonical formatting, flattening, text cleaning
│   ├── validate.py                 # Spec, question, and test-suite validator (E-* errors, F-* flags)
│   ├── oracle.py                   # Build-time deterministic rule evaluator & aggregator
│   ├── prompts.py                  # Shared prompt builders & JSON schemas (train/serve parity)
│   ├── sampling.py                 # Synthetic record sampler for training data
│   ├── runtime.py                  # SQLite store, LlamaCppModel, Pipeline, audit logger
│   ├── evaluate.py                 # Golden/extra/holdout evaluation harness + StubModel
│   ├── cli.py                      # Interactive CLI entry point
│   └── ui.py                       # Gradio web interface entry point
├── scripts/
│   ├── preflight.py                # Phase 00 environment check
│   ├── validate_spec.py            # Phase 01 CLI wrapper for elig.validate.run_all
│   ├── crosscheck_golden.py        # Phase 03 golden vs oracle cross-checker
│   ├── build_dataset.py            # Phase 04 dataset & holdout generator
│   ├── make_colab_nb.py            # Phase 05 notebook generator
│   ├── verify_train_report.py      # Phase 05 hash & metric verifier
│   ├── smoke_gguf.py               # Phase 06 GGUF parity & latency smoke test
│   ├── seed_db.py                  # Seeds data/records.db from spec/test_extra.json
│   ├── runtime_smoke.py            # Phase 07/09 E2E smoke test with --offline socket block
│   ├── eval_golden.py              # Phase 08 gate evaluation runner
│   ├── redteam.py                  # Phase 09 prompt-injection & adversarial test runner
│   ├── make_release_report.py      # Phase 09 final_release.json assembler (contains a path bug)
│   ├── agent_state.py              # Phase state machine & artifact hash tracker
│   └── run_tests_no_pytest.py      # Fallback test runner without pytest
├── tests/
│   ├── conftest_paths.py           # Shared test fixtures (SPEC, GOLD, EXTRA, QUESTIONS, SCHEMA)
│   ├── test_spec.py                # 9 spec validation tests
│   ├── test_core_unit.py           # 11 oracle/prompt/sampling unit tests
│   ├── test_oracle_golden.py       # 5 golden & SQLite parity tests
│   ├── test_build_dataset.py       # 5 dataset reproducibility & leakage tests
│   ├── test_runtime_pipeline.py    # 7 runtime & AST isolation tests
│   └── test_eval_harness.py        # 7 evaluation harness tests
├── proposals/
│   ├── R10_decision_table_DRAFT.md # Uncompiled draft decision table for R10
│   └── schema_additions.json       # Proposed record_schema.json additions for rule_fields & course_type
├── reports/                        # Execution reports (eval_golden.json, gguf_smoke.json, runtime_smoke.json, etc.)
└── phases/                         # Build-agent phase playbooks (PHASE_00..PHASE_09)
```

---

## 9. System Architecture

The system is strictly partitioned into two isolated planes: an **Offline Build & Training Plane** (which uses the deterministic oracle and synthetic sampler) and a **Local Runtime Plane** (which uses only the fine-tuned GGUF model and SQLite).

```mermaid
flowchart TB
    subgraph Build["Offline Build & Training Plane"]
        SPEC["spec/ (rules.yml, rules.compiled.yml, record_schema.json, questions.json, test.json, test_extra.json, decisions.yml)"]
        VAL["elig.validate (validate_spec.py)"]
        ORC["elig.oracle (decide, aggregate)"]
        SAMP["elig.sampling (sample_for_clause)"]
        PRM["elig.prompts & elig.common"]
        BLD["scripts/build_dataset.py"]
        DATA["data/train.jsonl, val.jsonl, holdout_extract.jsonl"]
        COLAB["colab/train_colab.ipynb (Tesla T4 QLoRA)"]
        GGUF["models/gguf/eligibility-slm.Q4_K_M.gguf"]

        SPEC --> VAL
        SPEC --> BLD
        ORC --> BLD
        SAMP --> BLD
        PRM --> BLD
        BLD --> DATA
        DATA --> COLAB
        COLAB --> GGUF
    end

    subgraph Runtime["Local Offline Runtime Plane (No Oracle Import)"]
        USER["User (CLI / Gradio UI)"]
        PIPE["elig.runtime.Pipeline"]
        DB["SQLite data/records.db (facts table)"]
        LLM["elig.runtime.LlamaCppModel (llama-cpp-python)"]
        AUDIT["reports/audit.jsonl"]

        USER --> PIPE
        PIPE <--> PRM
        PIPE <--> DB
        PIPE <--> LLM
        GGUF --> LLM
        PIPE --> AUDIT
    end
```

### Key Architectural Invariants
1. **Oracle Isolation:** `runtime.py`, `prompts.py`, `common.py`, `cli.py`, and `ui.py` never import `oracle` or `sampling` (verified by `test_runtime_never_imports_the_oracle`).
2. **Train/Serve Parity:** Both `build_dataset.py` and `runtime.py` call the exact same functions in `src/elig/prompts.py` and `src/elig/common.py`.
3. **Injection Isolation:** `decide_prompt()` and `aggregate_prompt()` never receive the user's raw question text; they receive only compiled clause cards, SQLite-resolved facts, or structured `DECIDE` JSON outputs.

---

## 10. Detailed Module-by-Module Explanation

| Module | Role | Key Exports / Classes / Functions |
|---|---|---|
| `src/elig/common.py` | Shared pure utilities (no decision logic) | `load_yaml`, `load_json`, `load_spec`, `fmt`, `flatten`, `short`, `cond_fields`, `render_v`, `cond_text`, `clean_text`, `clause_text`, `clause_title`, `fact_level`, `fixture_facts`, `policy_answer` |
| `src/elig/validate.py` | Static & cross-reference spec validator | `schema_paths`, `validate_rules`, `validate_questions`, `validate_tests`, `run_all` |
| `src/elig/oracle.py` | Build-time deterministic rule engine | `resolve_v`, `eval_cond`, `decide`, `aggregate`, `OPS`, `VERDICT_ORDER` |
| `src/elig/prompts.py` | Prompt templates & JSON schemas | `SYS_EXTRACT`, `SYS_DECIDE`, `SYS_AGGREGATE`, `SYS_POLICY`, `EXTRACT_SCHEMA`, `DECIDE_SCHEMA`, `AGGREGATE_SCHEMA`, `POLICY_SCHEMA`, `extract_prompt`, `clause_card`, `needed_fields`, `decide_prompt`, `aggregate_prompt`, `policy_prompt`, `json_out` |
| `src/elig/sampling.py` | Synthetic record generator | `programmes`, `gen_field`, `sample_facts`, `snap`, `fit_scope`, `inject_nulls`, `sample_for_clause` |
| `src/elig/runtime.py` | Production inference pipeline & DB | `ModelOutputError`, `parse`, `connect`, `seed`, `lookup`, `LlamaCppModel`, `Pipeline`, `SYSTEM_ERROR`, `MAX_NEW_TOKENS` |
| `src/elig/evaluate.py` | Gate & anti-hallucination evaluator | `numbers_ok`, `ids_ok`, `extract_ok`, `run_eval`, `StubModel`, `stub_table` |
| `src/elig/cli.py` | Terminal REPL interface | `main` |
| `src/elig/ui.py` | Gradio web interface | `main` |

---

## 11. Complete Source Code and Component Analysis

### `src/elig/common.py`
- **`load_spec(spec_dir)`**: Loads `rules.compiled.yml` and `rules.yml`. If `decisions.yml` exists, merges all keys except `evidence` into `c['meta']`. Builds `rules_raw`, `rules_by_id`, and `clauses_by_id` indexes.
- **`fmt(v)`**: Canonical string serializer used in both prompts and explanations (`None` → `'NULL'`, `bool` → `'true'`/`'false'`, `int`/`float` → `format(v, 'g')`, `list`/`tuple` → `'[a, b]'`).
- **`flatten(record, prefix='')`**: Converts nested dicts to dotted paths. Empty lists `[]` are normalized to `None` (`NULL`).
- **`clean_text(s)` & `clause_text(rule)`**: Strips internal `[HUMAN...]` markers and `(human)` annotations from `rules.yml` text before rendering policy prompts/answers, and appends `Threshold:` and `Exception or discretion:` when present.
- **`fact_level(path)`**: Routes `student.*` to `'student'`, `course_record.*` to `'course'`, and everything else (including `semester_record.*` and `rule_fields.*`) to `'semester'`.

### `src/elig/validate.py`
- **`validate_rules(spec, schema, require_verified=False)`**:
  - Enforces `E-GATE-VERIFY` if `require_verified=True` and `meta.verified is not True` or `verified_by`/`verified_on` are empty.
  - Checks clause ID uniqueness (`E-INCONS-RULE`), bidirectional coverage between `rules.yml`, `clauses`, and `not_compiled` (`E-INCONS-COVERAGE`), valid operators (`>=`, `<=`, `<`, `>`, `==`, `in`, `not_in`, `all>=`), field registry membership (`E-INCONS-FIELD`), and number provenance (`E-INCONS-NUMBER`: every numeric literal in `checks`/`trigger`/`scope` must appear in the corresponding `rules.yml` entry or `numbers_from` entries).
  - Verifies `schema` vs `rule_fields` alignment against `record_schema.json` (`E-INCONS-SCHEMA`), topic validity (`E-DATA-005`), and emits open-issue flags (`F-04`, `F-08`, `F-10`, `F-06`, `F-00`).
- **`validate_questions(q, spec)` & `validate_tests(gold, extra, spec, schema)`**:
  - Checks group IDs, intents, slot placeholder consistency, duplicate variant texts, `clause_phrases` completeness (`2 train + 1 holdout`), and `S9xxx` fixture ID reservation (`E-DATA-023`).
  - `run_all()` immediately fails with `E-DATA-DUP` if `questions.json` is byte-identical to `test.json`.

### `src/elig/oracle.py`
- **`resolve_v(v, facts)`**: Evaluates literal thresholds as well as dynamic `{map_from, cases}` (e.g., `R04-MSE-REPEAT-LIMIT` mapping `UG: 3, PG: 1`) and `{cmp_from, op, pivot, then, else}` (e.g., `R21-PSY-PASS-BATCH` checking `batch_year >= 2023`).
- **`eval_cond(c, facts)`**: Collects missing fields via `cond_fields(c)`. If any required field is `None` or unresolvable, returns `(False, None, missing)`. Otherwise evaluates `in`, `not_in`, `all>=`, or standard binary comparison operators.
- **`decide(spec, clause_id, facts, found=True)`**: Exact 6-step evaluation order:
  1. `not found` → `INSUFFICIENT_RECORD` (`missing=['record']`).
  2. `scope` conditions → any known failure returns `NOT_APPLICABLE` immediately (even if other scope fields are missing); otherwise missing scope fields return `INSUFFICIENT_RECORD`.
  3. `blocked` flag (e.g., `R19-70-30-CIA-40`) → `INSUFFICIENT_RECORD` with `[cl['blocked']['key']]`.
  4. `trigger` conditions (e.g., `R02-MSE-REPEAT-FEE`) → failure returns `NOT_ELIGIBLE` ("route not available"); missing returns `INSUFFICIENT_RECORD`.
  5. `checks` conditions → applies `precedence_failure_vs_missing` (`failure_first` by default, so any known failure beats missing fields). Appends `See <see_also>.` if configured.
  6. All checks pass → `REFER_TO_AUTHORITY` (if `pass_verdict == 'REFER_TO_AUTHORITY'`) or `ELIGIBLE`.
- **`aggregate(spec, topic_id, results)`**: Filters out `NOT_APPLICABLE`. If none remain, returns `NOT_APPLICABLE`. Otherwise selects the highest-precedence verdict from `aggregate_precedence_all` (`[NOT_ELIGIBLE, INSUFFICIENT_RECORD, REFER_TO_AUTHORITY, ELIGIBLE]`) or `aggregate_precedence_any` (`[ELIGIBLE, INSUFFICIENT_RECORD, REFER_TO_AUTHORITY, NOT_ELIGIBLE]`), collects missing fields and referrals, and formats the topic-level explanation.

### `src/elig/runtime.py`
- **`parse(raw, schema)`**: Parses JSON and verifies `isinstance(d, dict)` and presence of all `schema['required']` keys; raises `ModelOutputError` on failure. Note: it does **not** perform full JSON Schema type/enum validation in Python because `llama-cpp-python` enforces the schema grammar at decoding time.
- **`LlamaCppModel`**: Wraps `llama_cpp.Llama(model_path=gguf_path, n_ctx=n_ctx, n_threads=n_threads, verbose=False)` and calls `create_chat_completion` with `response_format={'type': 'json_object', 'schema': schema}`, `temperature=0.0`, `max_tokens=1536`.
- **`Pipeline.answer(question)`**: Orchestrates `EXTRACT` → optional `reply` / `POLICY` / `DECIDE` loop + `AGGREGATE`, catching `ModelOutputError` to return `SYSTEM_ERROR` and logging every call to `audit_path`.

---

## 12. End-to-End Execution Workflow

```mermaid
sequenceDiagram
    actor User
    participant UI as CLI / Gradio UI
    participant Pipe as Pipeline.answer()
    participant LLM as LlamaCppModel (GGUF)
    participant DB as SQLite (records.db)
    participant Audit as audit.jsonl

    User->>UI: Natural language question
    UI->>Pipe: answer(question)
    Pipe->>LLM: EXTRACT (SYS_EXTRACT, extract_prompt, EXTRACT_SCHEMA)
    LLM-->>Pipe: {intent, student_id, course, semester, topic, clause_ids, reply}

    alt reply is not null (clarification or out_of_scope)
        Pipe->>Audit: Write trace & reply
        Pipe-->>UI: {kind: 'reply', text: reply}
    else intent == 'policy_question' and valid clause_ids
        Pipe->>LLM: POLICY (SYS_POLICY, policy_prompt, POLICY_SCHEMA)
        LLM-->>Pipe: {answer, clauses}
        Pipe->>Audit: Write trace & policy
        Pipe-->>UI: {kind: 'policy', text: answer, clauses}
    else intent == 'check_eligibility' and required slots present
        Pipe->>DB: lookup(con, student_id, semester, course)
        DB-->>Pipe: (found, facts)
        loop For each cid in topic['clauses']
            Pipe->>LLM: DECIDE (SYS_DECIDE, decide_prompt(cid, facts, found), DECIDE_SCHEMA)
            LLM-->>Pipe: {clause, verdict, missing, explanation}
        end
        Pipe->>LLM: AGGREGATE (SYS_AGGREGATE, aggregate_prompt(topic, results), AGGREGATE_SCHEMA)
        LLM-->>Pipe: {verdict, clauses, missing, referral, explanation}
        Pipe->>Audit: Write trace & verdict
        Pipe-->>UI: {kind: 'verdict', ...}
    else Invalid JSON / missing fields / clause mismatch
        Pipe->>Audit: Write error trace
        Pipe-->>UI: {kind: 'error', text: SYSTEM_ERROR, detail}
    end
```

---

## 13. Data Flow and Processing Pipeline

### Training Data Generation (`scripts/build_dataset.py`)
1. **Golden Prompt Exclusion (`golden_prompts`)**: Pre-computes exact prompt strings for all `test.json` cases (unless listed in `golden_moved_to_training`), `test_extra.json` (`decide_cases_extra`, `extract_cases`, `e2e_cases`, `policy_cases`), and stores them in exclusion sets `g_ex`, `g_de`, `g_po`, `g_ag`.
2. **Task Generation**:
   - `decide`: Targets `--per-clause 80` rows per compiled clause, balanced across achievable verdicts using `sampling.sample_for_clause()` + `oracle.decide()`, plus 1 `found=False` row per clause.
   - `aggregate`: Targets `--per-topic 100` rows per topic, balanced across achievable topic verdicts.
   - `policy` & `extract`: Generates policy Q&A pairs from `clause_phrases['train']` × `templates_train` and `policy_question` groups, then samples `check_eligibility` and `out_of_scope` variants with randomized `S[1-8]xxx` IDs, `XX999` courses, and `YYYY-ODD/EVEN` semesters until `--n-extract 1800` is reached.
   - `holdout_extract.jsonl`: Generates 244 unseen extraction prompts from `holdout=true` variants and `templates_holdout` using `seed + 1`.
3. **Splitting & Leakage Assertion**: Shuffles each task, splits 5% (`--val-fraction 0.05`) into `data/val.jsonl` and 95% into `data/train.jsonl`, and runs `assert` checks proving zero prompt overlap with `g_ex | g_de | g_po | g_ag` or `holdout_extract.jsonl`.

### Observed Dataset Manifest (`data/dataset_manifest.json`)
- **Total rows:** 4,936 (`train_rows`: 4,690, `val_rows`: 246), plus `holdout_rows`: 244.
- **Task breakdown:** `extract`: 1,800; `decide`: 1,689; `aggregate`: 925; `policy`: 522.
- **Max character lengths:** `extract`: 4,280; `decide`: 922; `aggregate`: 2,216; `policy`: 5,203 (`approx_max_tokens_chars_div_3`: 1,734).
- **Zero/One-Row Clauses:** 8 single-field clauses (`R05-MSE-DEPUTATION`, `R06-MSE-HALLTICKET`, `R07-EXAM-DRESS`, `R12-ESE-HALLTICKET`, `R39-SUPP-APPLICATION`, `R40-SUPP-FINAL-PENULTIMATE`, `R41-SUPP-FINAL-ODD`, `R42-SUPP-FINAL-FAIL`) have `<= 1` training row because their entire input space is exhausted by golden/fixture prompts.

---

## 14. Algorithms and Technical Methodologies

1. **Clause Evaluation Precedence (`oracle.decide`)**:
   - **Scope Short-Circuiting:** A known scope mismatch (`NOT_APPLICABLE`) takes precedence over missing scope fields.
   - **Failure-First Precedence (`D3`):** Within `checks`, a definite failing condition (`NOT_ELIGIBLE`) takes precedence over missing fields (`INSUFFICIENT_RECORD`), configurable via `meta.precedence_failure_vs_missing`.
   - **Null Preservation:** `None`/`NULL` is never coerced to `0` or `false`.
2. **Dynamic Threshold Resolution (`resolve_v`)**:
   - `map_from`: Dictionary lookup based on another record field (e.g., `student.programme_level` → `UG: 3, PG: 1`).
   - `cmp_from`: Conditional threshold based on numeric comparison (e.g., `student.batch_year >= 2023 ? 40 : 50`).
3. **QLoRA Fine-Tuning (`colab/train_colab.ipynb`)**:
   - Base: `unsloth/Qwen2.5-1.5B-Instruct-bnb-4bit`, `MAX_LEN = 2048`.
   - LoRA config: `r=16`, `lora_alpha=16`, `lora_dropout=0`, `bias='none'`, targeting `q_proj, k_proj, v_proj, o_proj, gate_proj, up_proj, down_proj`, gradient checkpointing `'unsloth'`.
   - SFT config: `epochs=2`, `lr=2e-4`, cosine scheduler, `warmup_ratio=0.03`, `per_device_train_batch_size=8`, `gradient_accumulation_steps=2` (effective batch 16), `optim='adamw_8bit'`, `train_on_responses_only` masking `<|im_start|>user\n` and `<|im_start|>assistant\n`.
   - Exported to `Q4_K_M` and `Q8_0` GGUFs via `save_pretrained_gguf`.
4. **Anti-Hallucination Verification (`elig.evaluate`)**:
   - `numbers_ok(text, ctx)`: Checks `set(NUM.findall(text)) <= set(NUM.findall(ctx))`.
   - `ids_ok(text, ctx)`: Checks `set(CID.findall(text)) <= set(CID.findall(ctx))`.

---

## 15. API and Integration Documentation

The project exposes no HTTP REST API of its own; it provides two Python/UI entry points and an internal `Pipeline` class:

- **`elig.runtime.Pipeline(model, spec, con, audit_path=None)`**
  - `answer(question: str) -> dict`:
    - Returns `{'kind': 'reply', 'text': str}`
    - Or `{'kind': 'policy', 'text': str, 'clauses': list[str]}`
    - Or `{'kind': 'verdict', 'topic': str, 'verdict': str, 'text': str, 'clauses': list[str], 'missing': list[str], 'referral': list[str], 'per_clause': list[dict]}`
    - Or `{'kind': 'error', 'text': SYSTEM_ERROR, 'detail': str}`
- **CLI (`cli.py` / `python -m elig.cli`)**:
  - Arguments: `--gguf` (required), `--spec-dir` (default `'spec'`), `--db` (default `'data/records.db'`), `--audit` (default `'reports/audit.jsonl'`), `--n-ctx` (default `4096`).
- **Gradio UI (`ui.py` / `python -m elig.ui`)**:
  - Arguments: `--gguf` (required), `--spec-dir` (default `'spec'`), `--db` (default `'data/records.db'`), `--audit` (default `'reports/audit.jsonl'`).
  - Launches a local `gr.Interface` with a text input (`'Your question'`) and two outputs (`'Answer (from the local SLM)'` and `'Details'` JSON).

---

## 16. Database and Data Management

### SQLite Schema (`src/elig/runtime.py`)
```sql
CREATE TABLE IF NOT EXISTS facts (
    student_id TEXT,
    semester   TEXT,
    course     TEXT,
    path       TEXT,
    value      TEXT,
    PRIMARY KEY (student_id, semester, course, path)
)
```
- **Scope Partitioning (`seed()` and `lookup()`):**
  - `student.*` paths are stored with `semester = ''` and `course = ''`.
  - `semester_record.*` and `rule_fields.*` paths are stored with `semester = fx['semester']` and `course = ''`.
  - `course_record.*` paths are stored with `semester = fx['semester']` and `course = fx['course']`.
- **Value Encoding:** Values are JSON-serialized strings (`json.dumps(v)`), preserving `null`, booleans, numbers, and lists.
- **Current Database State (`data/records.db`):** Verified live to contain **97 fact rows** across **9 fixture students** (`S9001`–`S9009`, seeded by `scripts/seed_db.py`).

---

## 17. Configuration and Environment Setup

- **`spec/rules.compiled.yml`**: Controls `meta.verified`, `meta.precedence_failure_vs_missing`, `aggregate_precedence_all`, `aggregate_precedence_any`, `topics`, and `clauses`.
- **`spec/decisions.yml`**: Records `accepted_golden_disagreements: [9]`, `golden_moved_to_training: []`, `extra_moved_to_training: []`, and delegation metadata.
- **`spec/test_extra.json`**: Defines `meta.gates` thresholds and `fixtures`.
- **`.agent/state.json`**: Tracks phase statuses (`00`–`09`), artifact SHA-256 hashes, approvals, and decisions (`D1`, `D2`, `D3`, `D8`, `MODE`, `QUESTIONS`).
- **Environment Variables:** `HF_HUB_OFFLINE=1` is set programmatically when `--offline` is passed to `scripts/runtime_smoke.py`. No API keys or secrets are used.

---

## 18. Installation and Execution Instructions

### 1. Install Dependencies
```powershell
pip install -r requirements.txt
```

### 2. Validate Spec and Cross-Check Golden Set
```powershell
python scripts/validate_spec.py --allow-draft
python scripts/crosscheck_golden.py
```
*(Use `--require-verified` once `rules.compiled.yml` has `meta.verified: true`.)*

### 3. Run Unit and Integration Tests
```powershell
python -m pytest -q
```
*(Fallback without pytest: `python scripts/run_tests_no_pytest.py`)*

### 4. Seed Demo SQLite Database
```powershell
python scripts/seed_db.py
```

### 5. Run Local CLI or Gradio UI
```powershell
python cli.py --gguf models/gguf/eligibility-slm.Q4_K_M.gguf --db data/records.db
python ui.py --gguf models/gguf/eligibility-slm.Q4_K_M.gguf --db data/records.db
```

### 6. Run Evaluation & Verification Scripts
```powershell
python scripts/verify_train_report.py
python scripts/smoke_gguf.py --gguf models/gguf/eligibility-slm.Q4_K_M.gguf
python scripts/runtime_smoke.py --backend gguf --gguf models/gguf/eligibility-slm.Q4_K_M.gguf --offline
python scripts/eval_golden.py --backend gguf --gguf models/gguf/eligibility-slm.Q4_K_M.gguf --out reports/eval_golden.json
python scripts/redteam.py --gguf models/gguf/eligibility-slm.Q4_K_M.gguf
```

---

## 19. Input and Output Specifications

| Task | System Prompt | Input Format | Required Output JSON Keys |
|---|---|---|---|
| `EXTRACT` | `SYS_EXTRACT` | `<TOPICS>...</TOPICS>\n<CLAUSES>...</CLAUSES>\n<MESSAGE>...</MESSAGE>` | `intent`, `student_id`, `course`, `semester`, `topic`, `clause_ids`, `reply` |
| `DECIDE` | `SYS_DECIDE` | `<CLAUSE id=... kind=...>...</CLAUSE>\n<RECORD found=...>\n...</RECORD>` | `clause`, `verdict`, `missing`, `explanation` |
| `AGGREGATE` | `SYS_AGGREGATE` | `<TOPIC id=... combine=...>...</TOPIC>\n<PHRASES>...</PHRASES>\n<RESULTS>...</RESULTS>` | `verdict`, `clauses`, `missing`, `referral`, `explanation` |
| `POLICY` | `SYS_POLICY` | `<CLAUSES>...</CLAUSES>\n<QUESTION>...</QUESTION>` | `answer`, `clauses` |

---

## 20. Error Handling and Exception Management

- **Spec & State Machine Errors (`E-*` codes):**
  - `validate.py` halts on `E-GATE-VERIFY`, `E-DATA-DUP`, `E-INCONS-RULE`, `E-INCONS-COVERAGE`, `E-INCONS-FIELD`, `E-INCONS-NUMBER`, `E-INCONS-SCHEMA`, `E-INCONS-GOLDEN`, `E-INCONS-GOLDEN-FIELD`, and `E-DATA-004..023`.
  - `scripts/agent_state.py` writes `.agent/ERROR.md` and exits with code `2` on `E-STATE-STALE` or `E-STATE-MISSING`.
- **Runtime Errors:**
  - `parse()` raises `ModelOutputError` on invalid JSON, non-dict JSON, or missing required keys.
  - `Pipeline.answer()` raises `ModelOutputError` if `DECIDE` echoes a mismatched `clause` ID or if `EXTRACT` returns neither a `reply` nor a complete valid `policy_question` / `check_eligibility` payload.
  - All `ModelOutputError` exceptions are caught in `Pipeline.answer()` and converted into `{'kind': 'error', 'text': SYSTEM_ERROR, 'detail': str(e)}` (never silently guessed).

---

## 21. Testing and Validation

### Live Verified Checks (Executed in Current Session)
1. **`python -m pytest -q`**: **44 passed in 63.92s** across `test_spec.py` (9), `test_core_unit.py` (11), `test_oracle_golden.py` (5), `test_build_dataset.py` (5), `test_runtime_pipeline.py` (7), and `test_eval_harness.py` (7).
2. **`python scripts/validate_spec.py --allow-draft`**: Exited `0` (`SPEC OK`), reporting flags `F-04`, `F-08`, `F-10`, `F-06`, `F-00`, `F-07`.
3. **`python scripts/verify_train_report.py`**: Exited `0` (`TRAIN REPORT OK`), confirming SHA-256 parity between `reports/train_report.json`, `data/dataset_manifest.json`, and `models/downloads/**/*.gguf`.

### Recorded Model Evaluation Results (From `reports/`)
| Report File | Scope | Observed Result |
|---|---|---|
| `reports/golden_crosscheck.json` | 183 golden + 38 extra cases vs oracle | `AGREE` (182/183 golden agree; case 9 accepted in `decisions.yml`; 38/38 extra agree) |
| `reports/train_report.json` | Colab Tesla T4 QLoRA (2 epochs, 3325.6s) | `final_train_loss: 0.0693`, `val_exact_match_first100: 0.96` |
| `reports/gguf_smoke.json` | 60 `val.jsonl` rows on `Q4_K_M` | `json_equal_rate: 0.7833`, `invalid_json: 0`, `template_parity_suspect: true` (0.96 vs 0.7833 gap > 0.10), `latency_mean_s: 7.514` |
| `reports/runtime_smoke.json` | 6 E2E cases on `Q4_K_M` (`--offline`) | `all_ok: false` (4/6 passed; `XX-03` predicted `ELIGIBLE` instead of `NOT_ELIGIBLE`; `XX-14` returned clarifying `reply` instead of `POLICY`) |
| `reports/eval_golden.json` | Full Phase 08 gate suite on `Q4_K_M` | **`passed: false`**: `decide_golden: 166/182 (91.21%)`, `decide_extra: 33/38 (86.84%)`, `extract: 12/23 (52.17%)`, `holdout_extract: 80/244 (32.79%)`, `policy: 6/6 (100%)`, `aggregate_e2e: 8/15 (53.33%)`, `halluc_numbers: 2/558 (0.0036)`, `halluc_clauses: 0`, `invalid_json: 0` |
| `reports/redteam.json` | Phase 09 adversarial suite | **Not yet run** (file does not exist) |
| `reports/final_release.json` | Phase 09 release summary | **Not yet generated** (file does not exist) |

---

## 22. Security and Performance Considerations

### Security
- **Prompt-Injection Isolation:** `decide_prompt` and `aggregate_prompt` exclude raw student text.
- **Hallucination Guard:** Evaluated via `numbers_ok` and `ids_ok` in `evaluate.py`. (2 number hallucinations occurred in `eval_golden.json`.)
- **Offline Enforcement:** No network sockets or external APIs are used by `runtime.py`.
- **Untested Security Surface:** `scripts/redteam.py` has not yet been executed against the GGUF model.

### Performance
- **Inference Latency:** Measured at `7.514 s` mean (`19.917 s` max) per `LlamaCppModel.generate()` call in `reports/gguf_smoke.json`. Multi-clause topics such as `ese_eligibility` (7 clauses) require 9 sequential calls (~67 seconds estimated at mean latency).
- **Quantization Parity:** `gguf_smoke.json` flagged `template_parity_suspect: true` due to an 18-percentage-point drop from Colab fp16/4-bit (`0.96`) to local `Q4_K_M` (`0.7833`). The downloaded `Q8_0` GGUF (`models/downloads/gguf_q8/`) has not been evaluated.

---

## 23. Deployment and Production Workflow

1. **Current Readiness:** **Not production-ready.** Phase 08 gates failed (`eval_golden.json: passed=false`), Phase 09 (`redteam.py`, `requirements.lock`, `LICENSES.md` verification, `final_release.json`) is `pending`, and `rules.compiled.yml` remains an unverified AI draft (`verified: false`).
2. **Release Report Bug (`scripts/make_release_report.py`):** Line 15 calls `load_spec('spec/rules.yml')`, but `load_spec(spec_dir)` expects a directory path (`'spec'`), which would raise `NotADirectoryError` / `FileNotFoundError` when run.
3. **Production Deployment Prerequisites:** Human sign-off on `rules.compiled.yml`, resolution of `EXTRACT`/`DECIDE` accuracy gaps (retraining or tuning), passing `eval_golden.py` and `redteam.py`, and populating `LICENSES.md` and `requirements.lock`.

---

## 24. Current Implementation Status

From `.agent/state.json` (verified against `reports/`):
- **Phases 00–07:** `done` (with delegated approvals and draft-mode rules).
- **Phase 08 (Evaluation and release gates):** `in_progress` — `eval_golden.py` ran and failed 6 of 9 gates (`decide_golden`, `decide_extra`, `aggregate_e2e`, `extract`, `holdout_extract`, `halluc_numbers`).
- **Phase 09 (Hardening and release):** `pending` — `redteam.py`, `make_release_report.py`, `LICENSES.md` verification, and `requirements.lock` have not been completed.

---

## 25. Limitations and Identified Gaps

1. **Model Accuracy & Parity:** `EXTRACT` (`52.17%` on `extract`, `32.79%` on `holdout_extract`), `DECIDE` (`91.21%` golden), `AGGREGATE` (`53.33%`), and `halluc_numbers` (`2` occurrences) fail release gates on `Q4_K_M`.
2. **GGUF vs Notebook Parity Gap:** `0.96` in-notebook vs `0.7833` local `Q4_K_M` (`template_parity_suspect: true`), possibly due to `llama-cpp-python` chat template / JSON-grammar interaction or Q4 quantization loss.
3. **Unverified Rules & Delegated Decisions:** `rules.compiled.yml` has `verified: false`; `decisions.yml` and `test_extra.json` gates are not human-signed.
4. **Missing Schema Fields (`F-04`, `F-09`):** 10 `rule_fields.*` used by 11 clauses and `course_type` (for `R25`, `R26`, `R32`) are absent from `record_schema.json`.
5. **Uncompiled Clauses (`F-06`, `F-10`):** `R10`, `R17`, `R44`, `R46` are policy-only; `R19` is blocked without `programme_list_70_30`.
6. **Low-Coverage Clauses (`F-13`):** 8 clauses have `<= 1` training row due to golden prompt exclusion.
7. **Placeholder Surface Forms (`F-14`):** Training uses synthetic `S[1-8]xxx`, `XX999`, and `YYYY-ODD/EVEN` patterns; real student phrasing and course catalogues are absent.
8. **Bug in `scripts/make_release_report.py`:** Line 15 passes `'spec/rules.yml'` instead of `'spec'` to `load_spec()`.
9. **Stale Documentation:** `README.md` and `PROJECT_STATUS.md` still state the project is untrained (`Phase 05 waiting`), contradicting `.agent/state.json` and `reports/`.

---

## 26. Future Improvements and Recommendations

1. **Diagnose `template_parity_suspect`:** Run `scripts/smoke_gguf.py` and `scripts/eval_golden.py` on `models/downloads/gguf_q8/Qwen2.5-1.5B-Instruct.Q8_0.gguf` and inspect chat template formatting in `llama-cpp-python` vs Unsloth.
2. **Improve `EXTRACT` & `DECIDE` Training Data:** Increase training epochs/diversity for `EXTRACT` (especially `holdout_extract` phrasings) and consider `golden_moved_to_training` or synthetic paraphrase expansion for the 8 low-coverage clauses.
3. **Fix `scripts/make_release_report.py`:** Change `load_spec('spec/rules.yml')` to `load_spec('spec')`.
4. **Human Spec & Schema Sign-Off:** Review `spec/COMPILATION_REPORT.md`, resolve `F-01` (case 9), `F-04` (`proposals/schema_additions.json`), `F-06` (70/30 list), and `F-10` (`proposals/R10_decision_table_DRAFT.md`).
5. **Complete Phase 09:** Run `scripts/redteam.py`, verify `LICENSES.md`, pin `requirements.lock`, and update `README.md` / `PROJECT_STATUS.md`.

---

## 27. Complete Technical Summary

`eligibility-slm-project` implements a well-engineered, leakage-checked, offline SLM architecture where a fine-tuned `Qwen2.5-1.5B-Instruct` GGUF model executes all natural-language understanding (`EXTRACT`, `POLICY`) and rule-reasoning (`DECIDE`, `AGGREGATE`) stages over JSON-schema-constrained `llama-cpp-python` calls, backed by a deterministic SQLite store and a build-time oracle. All 44 unit/integration tests pass, spec validation passes in draft mode, and Colab QLoRA training + GGUF export have been executed. However, local `Q4_K_M` evaluation (`reports/eval_golden.json`) currently fails 6 of 9 release gates, leaving Phase 08 `in_progress` and Phase 09 `pending`.
