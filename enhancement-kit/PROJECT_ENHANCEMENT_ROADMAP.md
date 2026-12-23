# PROJECT ENHANCEMENT ROADMAP
## Exam Eligibility SLM: from a working offline prototype to a university-standard chatbot

| | |
|---|---|
| Basis | `PROJECT_COMPLETE_DOCUMENTATION.md` (606 lines), read in full. Every "existing" statement and every measured number below comes from it. |
| What this document is | An engineering blueprint. It proposes; it does not claim anything proposed is built. |
| What I did **not** do | Run, modify or re-measure any code. No metric in this document is mine: baselines are the documented results, and targets that do not already exist in the project's gate file are marked **"set after baseline"**. |
| Status labels | **[EXISTING]** documented as implemented. **[EXTEND]** an existing component gains behaviour. **[NEW]** a new component. **[OPTIONAL]** worth considering, not required. **[DECISION]** needs a human or university decision before work starts. |

### Constraints preserved
Qwen2.5-1.5B-Instruct, QLoRA fine-tuning on Colab, GGUF export, `llama-cpp-python` inference, SQLite as the default fact store, and the four tasks EXTRACT / DECIDE / AGGREGATE / POLICY all stay. Where a proposal would bend one of them, the trade-off is stated next to it.

### Design principles (every later section is checked against these)
| # | Principle | Why it matters here |
|---|---|---|
| P1 | **Only the SLM writes eligibility answers.** Code may carry state, look up facts, filter, label, block and log. It never writes, edits or "corrects" an eligibility sentence. | The project's defining property; the AST test already enforces part of it. |
| P2 | **Code is never a second decision engine.** A UI colour, badge or progress bar must come from an SLM verdict, never from code comparing a number to a threshold. | Otherwise the screen and the model can contradict each other, and the screen would be the one students trust. |
| P3 | **Identity comes from authentication, never from the chat text.** | Today whoever types an id gets that record (see G-07). |
| P4 | **Synthetic is not official, and the system enforces it technically**, not by naming convention. | Required by the brief; section 6 lists eight controls. |
| P5 | **Missing is not zero.** The NULL-versus-0 semantics of the current store are preserved everywhere. | Already a core invariant; the golden set tests it. |
| P6 | **Every answer is bound to a rules version, a model hash and a record snapshot.** | Explainability and audit. |
| P7 | **Fail closed.** If the system cannot produce a reliable answer it says so and routes to a human. It never invents a result. | Already the `SYSTEM_ERROR` behaviour; extended to more failure modes. |
| P8 | **The core stays offline-capable.** Anything that needs a network (SSO, ERP sync) is explicit, optional and its trade-off documented. | The current offline proof (`runtime_smoke.py --offline`) must keep passing. |

---

## 1. Existing Project Assessment

### 1.1 What exists [EXISTING]
| Layer | Component (as documented) | Notes |
|---|---|---|
| Spec | `rules.yml` (42 clauses), `rules.compiled.yml` (38 executable, 17 topics, 4 not compiled, 9 assumptions), `record_schema.json`, `questions.json` (29 groups, 42 clause phrase sets), `test.json` (183 cases), `test_extra.json` (9 fixtures, 38 clause cases, 23 extraction, 6 policy, 15 end-to-end, gates), `decisions.yml` | Compiled rules are an AI draft: `verified: false` |
| Build plane | `common.py`, `validate.py`, `oracle.py`, `prompts.py`, `sampling.py`, `build_dataset.py`, `make_colab_nb.py` | The oracle labels data and is never imported at runtime |
| Training | QLoRA on `unsloth/Qwen2.5-1.5B-Instruct-bnb-4bit`, r=16, alpha=16, 2 epochs, lr 2e-4, effective batch 16, `train_on_responses_only`, `MAX_LEN` 2048; export Q4_K_M and Q8_0 | Ran on a Tesla T4 |
| Runtime plane | `runtime.py` (`connect`/`seed`/`lookup`, `LlamaCppModel`, `Pipeline`), `cli.py`, `ui.py` (a `gr.Interface`) | `Pipeline.answer(question)` is stateless |
| Data | `data/records.db`: one `facts` table, 97 fact rows for 9 synthetic fixtures `S9001-S9009` | Seeded from `test_extra.json` |
| Evaluation | `evaluate.py`, `eval_golden.py`, `smoke_gguf.py`, `runtime_smoke.py`, `redteam.py`, `crosscheck_golden.py` | Gates still `PROPOSED_CONFIRM_AT_DECISION_D4` |
| Process | `agent_state.py` state machine, hashed artifacts, phases 00-09 | Phases 00-07 done, 08 in progress, 09 pending |

### 1.2 Pipeline as implemented [EXISTING]
```
question -> [EXTRACT] -> reply?  ------------------------------> answer (SLM text)
                      -> policy_question -> [POLICY] -----------> answer (SLM text)
                      -> check_eligibility
                           -> lookup(student, semester, course) in SQLite facts
                           -> for each clause of the topic: [DECIDE]   (no student text)
                           -> [AGGREGATE]  ----------------------> verdict + explanation (SLM text)
        any invalid JSON / missing key / wrong clause echo -> SYSTEM_ERROR
        every call traced to reports/audit.jsonl
```

### 1.3 Measured state (from the documented `reports/`)
| Evidence | Result |
|---|---|
| Unit and integration tests | 44 passed (spec 9, core 11, oracle-golden 5, dataset 5, runtime 7, harness 7) |
| Golden cross-check (rules vs your cases) | 182/183 agree; case 9 accepted by delegation; 38/38 extra agree |
| Training | 2 epochs, 3325.6 s, final loss 0.0693, in-notebook exact match on 100 val rows 0.96 |
| GGUF smoke, Q4_K_M, 60 val rows | JSON-equal 0.7833, invalid JSON 0, **template-parity suspect: true** (0.96 vs 0.7833), mean latency 7.514 s per call, max 19.917 s |
| Runtime smoke, 6 end-to-end, offline | **4/6**: `XX-03` answered ELIGIBLE instead of NOT_ELIGIBLE; `XX-14` asked a clarifying question instead of answering a policy question |
| **Phase 08 golden evaluation, Q4_K_M** | **Failed 6 of 9 gates**: decide_golden **166/182 (91.21%)**, decide_extra **33/38 (86.84%)**, extract **12/23 (52.17%)**, holdout_extract **80/244 (32.79%)**, aggregate_e2e **8/15 (53.33%)**, hallucinated numbers **2/558 (0.0036)**; policy 6/6, hallucinated clauses 0, invalid JSON 0 |
| Red-team, release report | Not run / not generated |
| Q8_0 GGUF | Exists, **not evaluated** |

### 1.4 Honest verdict
- **Architecturally sound, not yet reliable.** The design choices that are hard to retrofit (train/serve parity, leakage-checked benchmark, injection isolation, offline proof, NULL semantics, audit trace) are already right.
- **The model fails its own gates.** Extraction understands about half of the curated questions and about one third of unseen phrasings. A better interface in front of that would make wrong answers look more trustworthy. **Section 12 therefore puts "make the core pass its gates" before every feature in this roadmap.**
- **The product around the model barely exists.** The interface is two text boxes, the pipeline remembers nothing, there are no users, no roles, no official data source, and nothing that distinguishes demonstration data from real records.

---

## 2. Identified Technical and Functional Gaps

Severity: **B** blocks any pilot, **H** high, **M** medium. "Evidence" is the documented fact the gap rests on.

| ID | Gap | Evidence | Sev | Addressed in |
|---|---|---|---|---|
| G-01 | Release gates fail (6 of 9) | Phase 08 results above | B | 4, 12 (E0) |
| G-02 | GGUF accuracy is far below the notebook's (0.7833 vs 0.96); cause unknown (chat template, Q4 quantization or JSON grammar) | `template_parity_suspect: true`; Q8_0 untested | B | 4.1 |
| G-03 | Extraction is the weakest stage, worst on unseen phrasing | 52.17% and 32.79% | B | 4.2, 6, 7 |
| G-04 | End-to-end combine step fails 7 of 15 | `aggregate_e2e` 8/15 | B | 4.4 |
| G-05 | Latency is unusable for chat: a 9-call ESE answer is about 67 s at the mean (9 x 7.514 s) | `gguf_smoke.json` | H | 4.6, 8 |
| G-06 | The pipeline is stateless: every question must restate id, semester, course and exam | `answer(question)` takes only the question | H | 7 |
| G-07 | **No identity or authorisation**: any typed id returns that student's facts | No auth layer exists | B | 9 |
| G-08 | **Nothing distinguishes synthetic from official data**: records are 9 hand-written fixtures, but the store has no provenance field | `facts` table has no source column | B | 5, 6 |
| G-09 | The only data store is a single SQLite file seeded from JSON; no ERP path, no freshness, no validation on load | Out-of-scope list in the documentation | H | 5 |
| G-10 | Missing schema fields: 10 `rule_fields.*` used by 11 clauses, plus `course_type`; those clauses can never be decided from a schema-conformant store | F-04, F-09 | H | 5.5 |
| G-11 | Rules are an unverified AI draft; no versioning, effective dates or sign-off workflow beyond a hash | `verified: false` | B | 9.5 |
| G-12 | The interface is a basic Q&A form: no history, no clause breakdown, no missing-information guidance | `ui.py` is `gr.Interface` | H | 8 |
| G-13 | R10 (attendance fine, medical) and three more clauses are policy-only; R19 blocked on the 70/30 list | F-06, F-10 | M | 5.5, 11 |
| G-14 | Eight clauses have at most one training row | F-13 | M | 4.3 |
| G-15 | Surface forms are placeholders (`S[1-8]xxx`, `XX999`, `YYYY-ODD`); no course catalogue; no real student phrasing | F-14 | H | 4.8, 6 |
| G-16 | Audit log is a plain local JSONL file: not tamper-evident, no retention or access control | `audit.jsonl` | H | 9.4 |
| G-17 | Red-team never run; no `requirements.lock`; licenses unverified | Phase 09 pending | H | 13, 15 |
| G-18 | Defect: `make_release_report.py` passes `'spec/rules.yml'` to `load_spec()`, which expects a directory | Documented bug | M | 11 |
| G-19 | `README.md` and `PROJECT_STATUS.md` still say "untrained" | Documented | M | 11 |
| G-20 | No feedback or monitoring loop: nothing tells the team which real questions fail | Not present | H | 13, 14 |

---

## 3. Proposed Enhanced System Architecture

### 3.1 Principle: wrap the existing core, do not replace it
`Pipeline` (EXTRACT, lookup, DECIDE loop, AGGREGATE, POLICY, `SYSTEM_ERROR`) stays as the heart. New layers go *around* it: identity and sessions above it, a fact-store interface and a result cache beside it, a rules registry under it, and a web interface on top.

### 3.2 Target architecture
```
 CLIENTS                     SERVICE (campus server or single machine)                         DATA / BUILD
 ---------------------       -----------------------------------------------------------      -----------------------
 Student web/mobile  \       +---------------------------+   +-------------------------+     +-------------------+
 Staff console        >----> | API gateway [NEW]         |   | Auth/RBAC [NEW]         |     | Official store    |
 Admin console       /       | TLS, rate limit, CSRF     |-->| SSO or local accounts   |     | (SQLite or        |
                             +-------------+-------------+   | roles, session binding  |     |  PostgreSQL/MySQL)|
                                           |                 +-------------------------+     +---------^---------+
                             +-------------v-------------+                                           | read-only
                             | Conversation orchestrator |   +-------------------------+     +---------+---------+
                             | [NEW] session slots,      |-->| FactStore interface     |---->| ERP sync / ETL    |
                             | corrections, follow-ups   |   | [EXTEND runtime.lookup] |     | [NEW] snapshot    |
                             +-------------+-------------+   +-------------------------+     +-------------------+
                                           |                                                 +-------------------+
                             +-------------v-------------+   +-------------------------+     | Demo store        |
                             | Pipeline [EXISTING]       |-->| Result cache [NEW]      |     | SYNTHETIC ONLY    |
                             | EXTRACT DECIDE AGGREGATE  |   | key = hash(prompt)      |     | separate DB+creds |
                             | POLICY, runtime guards    |   +-------------------------+     +-------------------+
                             +-------------+-------------+
                                           |                 +-------------------------+     +-------------------+
                             +-------------v-------------+   | Rules registry [NEW]    |<----| Build plane       |
                             | LlamaCppModel [EXISTING]  |   | versions, effective     |     | [EXISTING] spec,  |
                             | Q4_K_M or Q8_0 GGUF       |   | dates, verifier, sha    |     | oracle, dataset,  |
                             +---------------------------+   +-------------------------+     | Colab, eval gates |
                                           |                                                 +-------------------+
                             +-------------v-------------+
                             | Audit log [EXTEND]        |  hash-chained, append-only, data_kind on every row
                             +---------------------------+
```

### 3.3 Component status
| Component | Status | What changes |
|---|---|---|
| `Pipeline`, `LlamaCppModel`, `parse()` | EXISTING | Gains an optional `session` argument and per-stage callbacks (progress events); the four-task logic is untouched |
| `runtime.connect/seed/lookup` | EXTEND | Wrapped behind a `FactStore` interface; the SQLite implementation keeps today's exact behaviour |
| `prompts.py` | EXTEND | Output schemas gain enums built from the compiled spec (4.3). The prompt text is unchanged, so no retraining |
| `evaluate.py` | EXTEND | Stage-attributed and per-slice metrics (4.2) |
| `ui.py` | REPLACE for production, KEEP as demo | A web client replaces it (8); the Gradio app stays as a developer tool |
| API layer, auth, sessions, orchestrator, result cache, rules registry, ETL, synthetic cohort generator | NEW | Sections 5-9 |
| Audit log | EXTEND | Hash chain, `data_kind`, `rules_version`, `model_sha256` |

### 3.4 Deployment topologies and the offline trade-off [DECISION]
| Topology | Network needed | Gains | Costs / what is lost |
|---|---|---|---|
| **T1 Standalone** (one machine, CLI or local web page) | none | Fully air-gapped; today's behaviour | Single user; no SSO; data is a manual snapshot |
| **T2 Campus intranet server** (recommended for a pilot) | campus LAN only | Many students, SSO, scheduled ERP snapshot, central audit | Not air-gapped from the campus network. The internet is still not needed; the SSO provider and the ERP export must be reachable |
| **T3 Cloud-hosted** | internet | Easiest scaling | Student data leaves the campus; contradicts the project's founding reason for being offline. **Not recommended.** |

Single-process note: the model serves one request at a time, so T2 needs a request queue with per-user limits (section 4.6, 9.6) or several model workers; both have RAM costs that must be measured.

---

## 4. SLM and Conversational Intelligence Improvements

Order of work matters: **4.1 and 4.2 are prerequisites for everything else.** They need no retraining and tell you what retraining must fix.

### 4.1 Close the parity gap first (G-02)
The documented smoke test compares exact parsed JSON (stricter than the Phase 08 gates, which check verdict, clause and hallucinations), and it differs from the notebook's own check. Three suspects, each with a cheap discriminating experiment on the *same* sampled rows:

| Hypothesis | Experiment | If this is the cause | Action |
|---|---|---|---|
| Chat template differs from training | Run with `chat_format="chatml"` forced | Score jumps toward the notebook's 0.96 | Pin the format in `LlamaCppModel`; document in README |
| Q4_K_M quantization loses numeric precision | Evaluate the existing Q8_0 file on the same rows | Q8_0 scores clearly higher | Decision D6 (ship Q8_0), or try an intermediate quantization (4.7) |
| JSON-schema grammar forces different tokens than the model would choose | Run the same rows without `response_format` and parse the text | Unconstrained scores higher | Relax or reshape the schema; keep validation in `parse()` |

Also report two rates per task: **exact** (identical JSON) and **key fields** (verdict, clause, missing set). Wording differences do not make an eligibility decision wrong, and the two rates tell you which problem you have. A small diagnostic that runs the same rows under several decoding setups is the minimal tool; it is not part of the documented implementation.

### 4.2 Stage-attributed evaluation [EXTEND `evaluate.py`]
`aggregate_e2e` (8/15) mixes three possible failures: wrong extraction, wrong clause decisions, wrong combination. Add, with no model change:
- **Teacher-forced AGGREGATE**: feed the oracle's per-clause results and score only the combination step.
- **Teacher-forced DECIDE**: feed oracle facts and score only the clause decision.
- **Slices**: per clause, per topic, per programme, per verdict class, plus a verdict confusion matrix.
- **Phrasing slice**: score holdout rows by style tag (typo, terse, polite, injection).

### 4.3 EXTRACT: intent, slots, topic, clause ids (G-03)
| Improvement | Retrain? | Detail and trade-off |
|---|---|---|
| **Schema enums built from the spec** [EXTEND `prompts.py`] | No | `topic` limited to the 17 topics or null; `clause_ids` items limited to the 42 clause ids; `clause` in DECIDE fixed to the clause being asked. This removes invented topics and clause ids at decoding time. Test whether `llama.cpp`'s grammar supports `pattern` for ids and semesters before relying on it |
| **Identity from the session, not from the message** (P3) | No | When the user is authenticated, code takes `student_id` from the session and ignores the extracted one. EXTRACT still runs unchanged. If the message names a different id, the UI says "I can only check your own record" (a fixed system notice, not an eligibility sentence) |
| **KV-cache reuse for the constant prefix** | No | The documented EXTRACT prompt carries a roughly 1,300-token constant prefix (topic list plus clause index) before the message. Caching it avoids re-reading it each call. Gain is unmeasured: benchmark it |
| **More diverse training phrasing** | Yes | See 4.8 |
| **Two-stage EXTRACT** [OPTIONAL] | Yes | Stage 1 gets only the topic list for intent, slots and topic; stage 2 gets the clause index only for policy questions. Shrinks the prompt and focuses learning, but turns four tasks into five. Justified only if the 4.2 error analysis shows topic or clause-selection confusion is the dominant failure |
| **Multi-intent messages** ("can I write the ESE and what is the fine?") | Yes | The schema allows one topic. v1: answer the first intent and offer the second as a suggested follow-up (section 7). v2: allow a list |

### 4.4 DECIDE (G-01)
- Start from the per-clause results in the documented evaluation report; the 16 failing golden cases point at specific clauses and value ranges.
- Add boundary-dense and null-combination rows **for the failing clauses only**, through the existing quota sampler, and re-measure with the frozen evaluation.
- The eight clauses with at most one training row (G-14) need a decision (D9): either move named golden cases into training, or, better for benchmark integrity, have staff **author new test cases** for those clauses so the original golden cases can be trained on. New cases must be human-derived, not oracle-generated, to avoid testing the oracle against itself.
- **Do not** precompute comparisons in code (for example, passing "74 < 75: true" into the prompt). That moves the decision out of the model and violates P1 and P2.
- A larger base model is the last resort (4.11).

### 4.5 AGGREGATE (G-04)
After teacher-forced scoring (4.2): if AGGREGATE alone is weak, inspect length-related failures (its prompt grows with clause count; ESE has seven). If it is strong, the end-to-end failure is inherited from DECIDE and EXTRACT and AGGREGATE needs no work.

### 4.6 Speed and consistency (G-05)
Documented baseline: 7.514 s mean per call; an ESE question is 9 sequential calls.

| Lever | Retrain? | Notes |
|---|---|---|
| **Deterministic result cache** [NEW] | No | DECIDE and AGGREGATE are deterministic at temperature 0 and do not see the student's words, so `hash(system+prompt+model_sha+rules_version)` is a safe key. A hit returns the earlier *model* output (P1 holds). Invalidate on model or rules change |
| **Progressive display** | No | Stream each clause card as its DECIDE finishes; the overall verdict arrives last. Hides latency without changing it |
| **Thread and batch tuning** | No | `n_threads`, `n_batch` set to the machine; measure |
| **Keep the model warm** | No | Load once in the service; never per request |
| **Worker pool for the independent DECIDE calls** | No | Several model instances in parallel. RAM per worker must be measured; CPU contention may cancel the gain |
| **KV-cache reuse** | No | Constant prefixes (EXTRACT) |
| **GPU offload** [OPTIONAL] | No | Large gain on suitable hardware, but breaks the "CPU-only commodity machine" assumption |
| **Shorter prompts** | Yes | Via 4.3 |
| **Merged multi-clause DECIDE** [OPTIONAL] | Yes | One call for all clauses of a topic; longer prompt and answer, new training data, higher error risk |
| **Speculative decoding** [OPTIONAL] | No | Needs a second small model; added complexity |

Consistency: temperature 0 and a pinned GGUF hash already give repeatable output; add a **startup check** that the model file's SHA-256 matches the release record, and refuse to start otherwise.

### 4.7 Quantization
Evaluate Q4_K_M, the existing Q8_0 and one intermediate quantization (for example a 5- or 6-bit variant, if the `llama.cpp` version in use offers it) on the identical frozen evaluation. Record, per file: gate results, key-field accuracy, latency, resident memory. Choose by gates first, speed second. Keep both files so decision D6 stays reversible.

### 4.8 Training data diversity (existing rules preserved)
Rules that stay: labels come only from the oracle; no LLM-written labels; golden and holdout never enter training.

| Source | Allowed? | Use |
|---|---|---|
| Real, anonymized student and helpdesk questions | Yes (inputs, not labels) | The highest-value addition; also the only honest holdout for real use |
| Human-written paraphrases from exam-office staff and student volunteers | Yes | Fills clause and topic coverage |
| Deterministic augmentation (keyboard-adjacent typos, casing, abbreviations such as "mid sem" and "CIA 2", filler words, id/course/semester format variants, word order) | Yes | Cheap robustness |
| Code-mixed or transliterated phrasing | Yes, if real examples exist | Only add what students actually write |
| Paraphrases produced by another LLM | **No** under the current rule | Would put model-written text into training; needs an explicit policy decision |

**Close a documented blind spot:** the leakage check is exact-prompt hashing, which cannot catch a paraphrase of a holdout or golden question. Add a near-duplicate check (normalized n-gram overlap) between training phrasing and holdout/golden phrasing. Multi-turn data is covered in section 7.

### 4.9 Fewer wrong answers without code writing answers
| Control | Where | Behaviour |
|---|---|---|
| **Runtime verifier** [NEW `guards.py`] | after each DECIDE and AGGREGATE | The documented `numbers_ok` and `ids_ok` checks (today only in evaluation) run in production. A failure **blocks**: the student sees the standard "could not produce a reliable answer" notice and a staff ticket is opened. No retry: temperature 0 would return the same text |
| **Clause-echo and schema checks** | `parse()` and `Pipeline` | Already present; extended with the enums from 4.3 |
| **Nightly oracle replay** [NEW] | offline job | Replays logged (facts, clause, model output) against the oracle and reports disagreements by clause. Keeps the oracle out of the runtime path (P1) |
| **Inline shadow oracle** | runtime | **[DECISION D5]**. Strongest safety, but it makes code a second decision engine at runtime. Not recommended; use the nightly replay instead |

### 4.10 Uncertainty signal [OPTIONAL]
`llama-cpp-python` can return token log-probabilities. The probability of the verdict token could flag low-confidence answers for staff review. This must be validated first (does a low value actually predict errors?), so no threshold is proposed here.

### 4.11 Larger base model [OPTIONAL]
A bigger Qwen2.5 variant is a last resort: it needs a license check (D2), a longer Colab run, more RAM, and **slower** inference, which already fails G-05. Try it only if 4.1-4.8 cannot pass the gates.

---

## 5. Database Architecture and Integration

### 5.1 What exists and what is missing
**Existing:** one `facts(student_id, semester, course, path, value)` table, primary key on all four key columns, JSON-encoded values, three fact scopes (`student.*` at student level; `semester_record.*` and `rule_fields.*` at semester level; `course_record.*` at course level). It is simple, schema-flexible and already matches the prompt contract, so **keep the contract and change what sits behind it.**

**Missing:** provenance, freshness, validation on load, access control, concurrency suitable for many users, a university data source, and storage for the ten `rule_fields`.

### 5.2 The `FactStore` interface [EXTEND]
```python
class FactStore(Protocol):
    data_kind: Literal["OFFICIAL", "SYNTHETIC_DEMO"]          # property of the store, fixed at startup
    def lookup(self, student_id: str, semester: str, course: str | None) -> Lookup: ...

@dataclass
class Lookup:
    found: bool                      # same meaning as today: the student has any row
    facts: dict[str, Any]            # dotted path -> value; absent and NULL both -> None (P5)
    as_of: datetime | None           # newest source timestamp among the facts used
    data_kind: str                   # copied into the API response and the audit row
    snapshot_sha256: str             # hash of the facts dict, for audit
```
- `SqliteFactStore` wraps today's `connect/seed/lookup` unchanged, so existing tests keep passing.
- `PostgresFactStore` and `MySqlFactStore` implement the same method against the schema in 5.4.
- A **contract test suite** runs the identical cases against every implementation, including the documented test that NULL stays NULL and an unknown student is `found=False`.

### 5.3 SQLite hardening (default for T1 and for demonstration)
- Open **read-only** at runtime (`mode=ro`); only the loader opens it read-write.
- `PRAGMA journal_mode=WAL`, `PRAGMA foreign_keys=ON`, `PRAGMA integrity_check` at startup.
- Add `record_kind`, `source_id` and `as_of` columns (5.4); keep the primary key.
- Separate files for official and demonstration data (6.5).
- Limit: SQLite is fine for one machine and light concurrency. A shared campus service with write-heavy sync should use PostgreSQL or MySQL.

### 5.4 Relational schema for the university store [NEW]
The EAV table stays as a **view** (`v_facts`) so the model-facing contract is unchanged. Written for PostgreSQL; the SQLite variant differs only in types and JSON functions.

```sql
CREATE TABLE data_source (
  source_id      TEXT PRIMARY KEY,
  kind           TEXT NOT NULL CHECK (kind IN ('OFFICIAL','SYNTHETIC_DEMO')),
  description    TEXT NOT NULL,
  loader         TEXT NOT NULL,
  loaded_at      TIMESTAMP NOT NULL,
  content_sha256 TEXT
);

CREATE TABLE student (
  student_id              TEXT PRIMARY KEY,
  record_kind             TEXT NOT NULL CHECK (record_kind IN ('OFFICIAL','SYNTHETIC_DEMO')),
  source_id               TEXT NOT NULL REFERENCES data_source(source_id),
  programme_level         TEXT CHECK (programme_level IN ('UG','PG')),
  programme_name          TEXT,
  batch_year              INTEGER CHECK (batch_year BETWEEN 1990 AND 2100),
  years_since_enrollment  NUMERIC CHECK (years_since_enrollment >= 0),
  is_final_year           BOOLEAN,
  current_year_of_study   INTEGER CHECK (current_year_of_study >= 1),
  as_of                   TIMESTAMP NOT NULL,
  -- naming guard; NOT the only control (see 6.5)
  CHECK ((record_kind = 'SYNTHETIC_DEMO') = (student_id LIKE 'SYN-%'))
);

CREATE TABLE course (
  course_id   TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  course_type TEXT CHECK (course_type IN ('theory','practical','theory_and_practical'))  -- closes F-09
);

CREATE TABLE semester_record (
  student_id TEXT NOT NULL REFERENCES student(student_id),
  semester   TEXT NOT NULL,
  overall_attendance_pct                       NUMERIC CHECK (overall_attendance_pct BETWEEN 0 AND 100),
  dues_fees BOOLEAN, dues_library BOOLEAN, dues_hostel BOOLEAN, dues_fines BOOLEAN,
  dues_exam_fees BOOLEAN, dues_transport BOOLEAN, dues_lab BOOLEAN,
  attendance_fine_paid BOOLEAN, attendance_fine_paid_before_last_working_day BOOLEAN,
  dress_code_compliance BOOLEAN, ese_hall_ticket_cleared_by_exam_office BOOLEAN,
  semester_aggregate_pct NUMERIC CHECK (semester_aggregate_pct BETWEEN 0 AND 100),
  year1_backlog_count INTEGER CHECK (year1_backlog_count >= 0),
  year1_and_year2_backlog_count INTEGER CHECK (year1_and_year2_backlog_count >= 0),
  as_of TIMESTAMP NOT NULL,
  PRIMARY KEY (student_id, semester)
);

CREATE TABLE course_record (
  student_id TEXT NOT NULL, semester TEXT NOT NULL, course_id TEXT NOT NULL REFERENCES course(course_id),
  course_attendance_pct NUMERIC CHECK (course_attendance_pct BETWEEN 0 AND 100),
  mse_hall_ticket_held BOOLEAN, repeat_mse_attempts_used INTEGER CHECK (repeat_mse_attempts_used >= 0),
  repeat_mse_fee_paid BOOLEAN, deputation_with_prior_information BOOLEAN,
  cia_pct NUMERIC, practical_component_pct NUMERIC, practical_ese_pct NUMERIC,
  ese_pct NUMERIC, course_aggregate_pct NUMERIC, attempts_used_including_first INTEGER,
  medical_claimed BOOLEAN, medical_certificate_from_hospital BOOLEAN, medical_days_after_return INTEGER,
  as_of TIMESTAMP NOT NULL,
  FOREIGN KEY (student_id, semester) REFERENCES semester_record(student_id, semester),
  PRIMARY KEY (student_id, semester, course_id)
);

CREATE TABLE cia_component (            -- becomes the list cia_percentage_each_component
  student_id TEXT, semester TEXT, course_id TEXT, component_no INTEGER, pct NUMERIC CHECK (pct BETWEEN 0 AND 100),
  PRIMARY KEY (student_id, semester, course_id, component_no)
);
```
`v_facts` re-presents these as `(student_id, semester, course, path, value)` rows with the exact dotted paths in the compiled field registry. **Generate that view from the registry** with a script so the paths can never drift from `rules.compiled.yml`. Example rows:
```sql
SELECT student_id, '' AS semester, '' AS course, 'student.programme_level' AS path, to_json(programme_level)::text AS value FROM student
UNION ALL
SELECT student_id, semester, '', 'semester_record.overall_attendance_percentage_last_working_day', to_json(overall_attendance_pct)::text FROM semester_record
UNION ALL
SELECT student_id, semester, course_id, 'course_record.cia_percentage_each_component',
       (SELECT json_agg(pct ORDER BY component_no)::text FROM cia_component c
         WHERE c.student_id=cr.student_id AND c.semester=cr.semester AND c.course_id=cr.course_id)
FROM course_record cr;
```
A SQL `NULL` and an absent row both reach the prompt as `NULL` (P5). The distinction between "not loaded" and "not applicable" (F-09) can be kept in a side column for the *interface* to explain, without changing the prompt.

### 5.5 Closing the schema gaps (G-10) [DECISION]
The ten fields live under `rule_fields` in your tests but not in `record_schema.json`. `proposals/schema_additions.json` already suggests placement. In the relational store each needs a **derivation owned by the university**, not by this project:

| Field | Likely source | Needs confirmation |
|---|---|---|
| `failed_ese_courses_count` | count of ESE results below the minimum in the semester | which minimum; which attempts count |
| `courses_in_cia_repeat` | active CIA-repeat registrations | window and status definition |
| `failed_trimester_number`, `failed_final_semester_courses`, `in_final_semester_with_penultimate_backlog`, `final_year_odd_semester_backlog` | result and backlog history | exact semantics per programme |
| `application_submitted_before_deadline` | supplementary application table | deadline source per exam cycle |
| `previous_major_studio_passed`, `semester_9_internship_passed` | Architecture results | course codes |
| `programme_aggregate_percentage` | cumulative result | the university's aggregation formula |

Do not guess these definitions. Until confirmed, the affected clauses correctly return `INSUFFICIENT_RECORD`.

### 5.6 Connecting a university ERP or student information system [NEW]
| Pattern | How | Pros | Cons | Fit |
|---|---|---|---|---|
| **P-A Snapshot ETL** | Scheduled export (CSV, SFTP or read-only DB views) into the eligibility store; validate; publish atomically | Chatbot never touches the live ERP; offline-capable; reproducible; every answer carries `as_of` | Data is as fresh as the last sync | **Recommended** |
| P-B Read replica / views | Direct read-only access to an ERP replica | Fresher | Coupling to ERP schema; needs network path | Later |
| P-C REST pull | ERP API per request | Fresh, no bulk copy | Latency, availability, rate limits; per-request network dependency | Optional |
| P-D Live query adapter | Query ERP per question | Freshest | Highest risk and coupling | Not advised |

ETL rules: allow-list only the registry's fields (about 37 paths), nothing else; load into a **staging** schema; run the validations in 5.8; compare counts against the previous load; swap atomically; write a `data_source` row; keep the previous snapshot for rollback. Run the ETL under its own credentials, never the chatbot's.

### 5.7 Secure retrieval of student facts for the SLM
1. The student id comes from the authenticated session (P3), never from the model.
2. `FactStore.lookup()` uses parameterized queries only; the model never produces SQL.
3. The chatbot's database role is **read-only on `v_facts`**; PostgreSQL row-level security restricts rows to the session's student id (`USING (student_id = current_setting('app.student_id'))`).
4. Only registry fields are exposed (allow-list); extra columns cannot leak into a prompt.
5. The documented design already keeps student ids and names out of DECIDE and AGGREGATE prompts (only clause cards and facts); keep that invariant and add a test for it.
6. Each lookup records `snapshot_sha256`, `as_of`, `data_kind` and `rules_version` in the audit row.
7. Staff lookups on behalf of a student require a reason and a second audit record (section 9).

### 5.8 Data-quality gate on every load
Range checks (0-100 for percentages; counts >= 0); type checks against the registry; cross-field sanity (for example `years_since_enrollment` consistent with `batch_year` and the current semester; `is_final_year` consistent with `current_year_of_study`); referential integrity; duplicate keys; a **per-clause coverage report** (how many students have each clause's inputs present); and an alert when a field's NULL rate jumps against the previous snapshot. A failed gate keeps the previous snapshot live.

---

## 6. Synthetic Student Data Generation Strategy

### 6.1 Purpose and non-purpose
| Use | Yes/No |
|---|---|
| Demonstrations, UI development, conversation tests, load tests | Yes |
| **Model-vs-oracle replay evaluation at scale** (run the model over many synthetic students, compare with the oracle offline) | Yes: widens testing beyond 183 + 38 cases |
| Training data for DECIDE and AGGREGATE | **No.** Those keep using `sampling.py` so the documented leakage guarantees stay intact |
| Any statement about real students | **Never** |

### 6.2 Generator [NEW `scripts/gen_synthetic_university.py`]
One seeded, reproducible command that writes the 5.4 schema (or JSON for the existing `seed`):
```
python scripts/gen_synthetic_university.py --seed 2026 --students N --out data/demo.db --source-id SYN_DEMO_2026_01
```
`N` is a parameter, not a recommendation; size it for the demonstration or load test.

**Entity model** (from the documented schema and rules): programmes (UG: BTech, Architecture, BA, BSc, BCom, BBA; PG: MBA, MCA, MSc(CS), MSc(DS), Psychology, the five interdisciplinary Master's programmes, MSc Chemistry, MCom, mirroring the sampler's lists), batch years across the range the rules care about (2023 and earlier vs 2024 onward for R36/R37; 2023 onward for R21), semesters, courses with types, course registrations, attendance, CIA components, ESE and practical marks, dues, hall tickets, medical cases, attempts.

**Generation in layers** so fields stay consistent:
1. Cohorts (programme x batch) and students with derived `years_since_enrollment`, `current_year_of_study`, `is_final_year`.
2. Per semester: registrations, then attendance (course percentages first; overall derived as a weighted combination plus noise), then assessments (CIA components, then CIA percentage, practical, ESE, aggregate consistent with the programme's weightings), then dues, hall tickets, medical cases, backlog counts, attempts.
3. Controlled **missingness**: NULLs injected per field at configurable rates, because real extracts have gaps.
4. **Scenario packs**: deliberately placed students for every clause outcome class (eligible, not eligible by a margin, exactly on a boundary, one field missing, scope mismatch, referral), including the situations the golden set lacks. A coverage report proves every clause has examples of each achievable verdict.
5. **Identity**: ids in the reserved `SYN-` namespace, fake names from an obviously fake list, e-mail domains in a reserved invalid TLD.

### 6.3 Validation
- Schema and range validation (the 5.8 gate, same code).
- Cross-field invariants (overall vs per-course attendance, CIA vs aggregate arithmetic, year of study vs batch).
- **Oracle coverage report**: run `oracle.decide` over every clause for every synthetic student and tabulate verdict counts per clause.
- **No overlap with benchmarks**: no id equals a golden id (`T####`) or fixture id (`S9xxx`); inputs are not tuned to evaluation prompts.
- A reproducibility test: the same seed produces an identical database hash.

### 6.4 Anonymisation (for real data that may arrive later)
Only applies if real records or helpdesk text are used to build phrasing sets or test data: pseudonymise ids with a keyed hash whose key is stored outside the repository; drop names, contact details and free text; generalise dates; check small groups (programme x batch cells with very few students) before sharing; scrub ids, names and phone numbers from any question text used for training. A privacy review precedes any real-data use.

### 6.5 Eight controls so synthetic data can never pass as official
| # | Control | Mechanism |
|---|---|---|
| C1 | Reserved id namespace | `SYN-` prefix, enforced by a `CHECK` (5.4) |
| C2 | Row-level kind | `record_kind` on every student row; `data_source.kind` on every load |
| C3 | Physical separation | Separate database file or schema and separate credentials for demo and official data |
| C4 | Startup and per-query guard | The service has `DATA_MODE = demo | production`. Production refuses a store containing any `SYNTHETIC_DEMO` row; demo refuses a store containing any `OFFICIAL` row. Asserted at start and on each lookup |
| C5 | Visible in every response | `data_kind` in the API payload; the UI shows a non-dismissible banner (section 8.6) |
| C6 | Logged | `data_kind` on every audit row |
| C7 | No export from demo | Print, download and share actions are disabled or watermarked |
| C8 | Tested | A CI test fails if a production artifact contains a `SYN-` row, a demo build contains a non-`SYN-` row, or a UI test finds the banner missing in demo mode |

### 6.6 Seeding the existing database
Generalise `seed_db.py` to a `FactStore.bulk_load(source, rows)` that refuses mixed batches and records the `data_source` row. The nine documented fixtures `S9001-S9009` stay as the small deterministic set used by `test_extra.json`; the synthetic cohort is a *separate* artifact.

---

## 7. Chatbot Conversation and Context Management

### 7.1 What the documentation says today
`Pipeline.answer(question)` takes **only the question**. A follow-up like "and for the end semester?" has no student, semester or course, so EXTRACT's trained behaviour is to ask for them again (G-06). Context must therefore be added without breaking the stateless core.

### 7.2 Session state [NEW `session.py`]
Held server-side, keyed by an opaque session id, destroyed on logout or idle timeout. Plain data, no model involvement.
```json
{
  "session_id": "opaque",
  "student_id": "from authentication only",
  "data_kind": "OFFICIAL | SYNTHETIC_DEMO",
  "semester": "selected in the UI (default: current)",
  "slots": {"course": "CS301", "topic": "mse_eligibility"},
  "pending": {"missing": ["course"], "topic": "mse_eligibility"},
  "history": [
    {"turn": 1, "question": "...", "extract": {"intent":"...","topic":"...","course":"..."},
     "result_ref": "audit-row-id", "rules_version": "...", "model_sha256": "..."}
  ],
  "corrections": [{"turn": 3, "slot": "course", "from": "CS302", "to": "CS301", "by": "user"}]
}
```
`history` stores references, not copies of facts; facts are re-read from the store on each turn so a follow-up never answers from stale data.

### 7.3 Version 1: slot resolution in code, no retraining
Code carries state; it never writes an eligibility sentence (P1).

| Situation | Behaviour | Who writes the visible text |
|---|---|---|
| User is authenticated | `student_id` comes from the session; any extracted id is ignored | not applicable |
| Semester | Taken from the UI semester selector; EXTRACT's value is used only if the user types a different one explicitly, which triggers the confirmation card (7.5) | not applicable |
| Course missing, topic needs a course | Offer the student's registered courses for that semester (from the store) as picker chips | UI label |
| Course extracted but not among the student's registered courses | Show "Did you mean ...?" with the picker; do not run DECIDE | UI label |
| EXTRACT returns `reply` only because slots were missing, and all of them can be filled from session or selector | Fill them and continue to DECIDE; discard the clarification | SLM answer |
| Still missing after filling | Show EXTRACT's `reply` as written | **SLM** |
| Topic null (the model asked "which exam?") and the session has a `last_topic` | Show the model's question plus chips for the topics; **do not** guess a topic in code | **SLM** + UI chips |

Known imperfection: when only some slots are filled, the SLM's clarification may still name slots the system already has. Version 2 (7.10) removes this by letting the model see the session.

### 7.4 Follow-up patterns
| Student says | Meaning | v1 handling |
|---|---|---|
| "What about the end semester?" | New topic, same course and semester | EXTRACT returns the topic; course and semester come from the session |
| "And for Database Systems?" | New course, same topic | Picker validates the course; topic carried only if EXTRACT returned it, otherwise chips |
| "Why not?" / "Which rule?" | Explain the last result | UI opens the clause breakdown from `result_ref`; no new model call |
| "What is the fine for that?" | Policy question related to the last result | EXTRACT returns `policy_question` with clause ids; POLICY answers |
| "No, I meant CS301" | Correction | 7.5 |
| "Thanks" / off-topic | Out of scope | EXTRACT's refusal text |

### 7.5 "What I understood" card and corrections
After EXTRACT, before the (slow) clause checks, show the structured interpretation as editable chips. This text is **UI labels built from EXTRACT's fields**, not generated prose:

```
 I understood:  [ Topic: End semester exam ✎ ]  [ Course: CS301 ✎ ]  [ Semester: 2025-ODD ✎ ]
                Checking your record...                                  [ Wrong? Fix it ]
```
- Editing a chip re-runs the pipeline with the corrected slot; the correction is stored in `corrections` and logged.
- The card is also the **safety net for P3**: the student chip is not editable and shows the logged-in student.
- Mismatches between what the model extracted and what the student confirms become a labelled **correction dataset** (7.11).

### 7.6 Making explanations understandable
The documented result already contains `verdict`, `clauses`, `missing`, `referral` and per-clause results. Present it in three layers, all sourced from model output or static references:

| Layer | Content | Source |
|---|---|---|
| 1. Headline | Overall verdict chip and the AGGREGATE sentence | SLM |
| 2. Clause breakdown | One row per clause: verdict chip, the DECIDE explanation, clause id | SLM |
| 3. Evidence and rule text | The facts used (with `as_of`), and the ordinance clause text (expandable) | Store and `rules.yml` (verbatim, not generated) |

Plain-language rewriting of the SLM's sentences by *code* is not allowed (P1). If explanations are too terse for students, fix it in training data (new explanation templates in the oracle, retrain), not at display time.

### 7.7 Missing records: tell the student what to do
`INSUFFICIENT_RECORD` carries a `missing` list of field paths. A static, versioned **label dictionary** [NEW `config/missing_fields.yml`] maps each path to a student-readable label and the office that owns it:
```yaml
semester_record.dues.library:
  label: "Library dues status"
  owner: "Library"
  action: "Ask the library to update your dues clearance in the system."
course_record.mse_hall_ticket_held:
  label: "MSE hall ticket status"
  owner: "Examination office"
```
The UI renders a **Missing information panel**: each missing item, who to contact, and a "request update" action that opens a ticket. This text is configuration, reviewed by the university; it makes no eligibility claim. Special missing items (`record`, `programme_list_70_30`, `rules_for_semester`) get their own entries.

### 7.8 Suggested questions and shortcuts
A static table keyed by topic and verdict, owned by the exam office, produces chips. It selects *which questions to offer*; the answers still come from the pipeline.

| After this result | Offered chips |
|---|---|
| ESE not eligible (attendance clause failed) | "What is the attendance shortage fine?" (R10 policy), "Show my attendance", "What else is blocking me?" |
| MSE not eligible | "How do I apply for a repeat MSE?", "Am I eligible for a repeat MSE?" |
| Insufficient record | "Who do I contact?", "Check again after the update" |
| Any | "Check another course", "Change semester" |

### 7.9 Ambiguity and errors
| Case | Handling |
|---|---|
| Exam type unclear ("Can I write my exam?") | EXTRACT's trained clarification (`ask_topic`) plus topic chips |
| Two intents in one message | v1: answer the first, offer the second as a chip. v2: multi-intent schema |
| Student names someone else's id | Fixed system notice: only your own record can be checked |
| `SYSTEM_ERROR` (bad JSON, wrong clause echo, failed verifier) | "I could not produce a reliable answer. Your question was logged and the Examination Office has been notified." A ticket is created. **No eligibility result is shown** (P7) |
| Student not found in the store | The SLM's `INSUFFICIENT_RECORD` explanation plus the contact panel |
| Low confidence (if 4.10 is adopted) | Ask the student to confirm the interpretation before checking |
| Model busy (queue) | Position-in-queue message, then results stream in |

### 7.10 Version 2: the model sees the session [DECISION, needs retraining]
Add a short `<SESSION>` block to the EXTRACT prompt (current topic, course, semester, last intent). Then the model itself resolves "what about ESE?" and does not re-ask for known slots, and 7.3's imperfection disappears. Costs: the EXTRACT prompt format changes, so Phases 04-08 repeat; new **multi-turn training data** (scripted transcripts generated from the oracle's labels: ask, missing slot, supply slot, switch topic, switch course, correct, ask policy follow-up); a multi-turn evaluation set. **Do not start v2 until EXTRACT passes its single-turn gates**; it would be training on top of a failing base.

### 7.11 Conversation test format and feedback loop
Scripted transcripts as data, run against the real pipeline:
```yaml
- id: conv-follow-topic
  session: {student_id: SYN-0001, semester: "2025-ODD", slots: {course: CS301, topic: mse_eligibility}}
  turns:
    - say: "What about the end semester exam?"
      expect: {extract.topic: ese_eligibility, resolved.course: CS301, kind: verdict}
    - say: "No, I meant CS302"
      expect: {corrections: [{slot: course, to: CS302}], kind: verdict}
```
Production feedback: a "this was wrong" button writes the turn, the extracted slots and the student's correction to a review queue. Reviewed items (staff-labelled, anonymized) feed the next phrasing set (4.8); they are never auto-added to training.

---

## 8. UI/UX Design and Interface Improvements

### 8.1 Principles
1. **The verdict shown is always the SLM's** (P2). Colours, chips and icons derive from clause and aggregate verdicts only.
2. **Data authenticity is always visible** (6.5, C5).
3. **Every claim has a reference**: clause id, ordinance text, `as_of`, rules version.
4. **Never imply certainty the system does not have**: missing data is a first-class state, not an empty field.
5. **Works on a phone and with a keyboard**; offline-capable assets (no external CDN, bundled fonts).

### 8.2 Technology (keeps the offline architecture)
FastAPI service exposing the orchestrator; a front end built as a small single-page app (React or Vue) or server-rendered with HTMX; assets bundled and served locally. Keep the Gradio app as a developer and demo tool. Server-sent events carry stage progress and per-clause results.

### 8.3 Screen inventory
| # | Screen | Users |
|---|---|---|
| S1 | Sign-in (SSO or local) | all |
| S2 | **Chat workspace** | student |
| S3 | Eligibility result card (inside chat) with clause breakdown | student |
| S4 | My record and progress | student |
| S5 | Conversation history | student |
| S6 | Staff review queue (failed or flagged answers, "this was wrong" items) | authorised staff |
| S7 | Staff lookup-on-behalf (reason required, audited) | authorised staff |
| S8 | Admin console: rules versions, model and gate status, data sources, users, audit viewer | administrator, auditor |

### 8.4 Wireframes
**S2 Chat workspace (desktop)**
```
+----------------------------------------------------------------------------------------------+
| [!] SYNTHETIC DEMONSTRATION DATA - NOT OFFICIAL RECORDS      (non-dismissible, demo mode only)  |
+---------------------+------------------------------------------------------------------------+
| Exam Eligibility    |  Student: Asha R. (SYN-0042)   Semester: [ 2025-ODD v ]   Data as of 12 Dec   |
| ------------------- |------------------------------------------------------------------------|
| + New conversation  |   You: What about the end semester exam for Database Systems?          |
|                     |                                                                        |
| Today               |   I understood: [Topic: ESE ✎] [Course: CS302 ✎] [Semester: 2025-ODD ✎] |
|  * ESE - CS302      |                                                                        |
|  * MSE - CS301      |   Checking your record...  (3 of 7 rules)  [##########-------]         |
| Earlier             |   ✓ R08 overall attendance    ✓ R09 course attendance                 |
|  * Promotion        |   ✗ R11 dues cleared          ... R12 hall ticket                      |
|                     |                                                                        |
| My record           |   +-- RESULT -----------------------------------------------------+    |
| Settings            |   | [ NOT ELIGIBLE ]  Not eligible to write the ESE. ...            |    |
|                     |   |  Clause breakdown   v      Missing information  (1)  v          |    |
|                     |   +------------------------------------------------------------------+   |
|                     |  [ Show my attendance ] [ What is the shortage fine? ] [ Who to contact ]  |
|                     |  +------------------------------------------------------+ [ Send ]        |
|                     |  | Type your question...                                |                 |
+---------------------+------------------------------------------------------------------------+
```
**S3 Result card (expanded)**
```
+--------------------------------------------------------------------------------+
| [x] NOT ELIGIBLE   ESE - CS302 - 2025-ODD            Official record - as of 12 Dec |
| "Not eligible to write the ESE. R11: requirement not met. ..."   <- SLM text   |
|--------------------------------------------------------------------------------|
| Clause        Status            Why (SLM)                         Rule           |
| R08           [ok] Met          overall attendance ...            [read clause]  |
| R09           [ok] Met          course attendance ...             [read clause]  |
| R11           [x]  Not met      dues ... fees false, required ... [read clause]  |
| R12           [?]  Cannot check hall ticket status missing        [read clause]  |
| R20, R27      [-]  Not applicable (other programme)               [read clause]  |
|--------------------------------------------------------------------------------|
| Missing: ESE hall ticket status  -> Owner: Examination office  [Request update]|
| Rules v2026.1 (verified 03 Mar by <name>)  Model 2678bad2...  [Report a problem] |
+--------------------------------------------------------------------------------+
```
**Mobile**: single column; sidebar becomes a drawer; the result card collapses to headline + "Why?" disclosure; the composer is pinned to the bottom; chips scroll horizontally.

### 8.5 Components
App shell and data-kind banner; message list with `aria-live` region; composer with chip suggestions; **Understanding chips** (editable); **Stage progress** (EXTRACT, record lookup, rule k of n, summary); **Result card**; **Clause table** with status chip, SLM explanation, clause link; **Ordinance drawer** (verbatim clause text and version); **Missing-information panel**; **Facts panel** (the values used, with `as_of`); **Progress visualisations** (8.7); Report-a-problem dialog; Conversation list; Course and semester pickers; Staff queue table; Admin tables.

### 8.6 Official, synthetic and unavailable: three visibly different states
| State | Treatment |
|---|---|
| **Official** | Header badge "Official record - as of <timestamp> - source: <system>"; no banner |
| **Synthetic demo** | Full-width, non-dismissible orange banner "SYNTHETIC DEMONSTRATION DATA - NOT OFFICIAL RECORDS"; every result card carries a "DEMO" tag; ids display as `SYN-...`; print and export disabled (C7) |
| **Unavailable** | Grey "?" chip "Not available in your record", the missing-information panel, and the owner to contact. Never a blank, never "0" (P5) |

### 8.7 Attendance and progress visualisations (with the P2 guardrail)
Useful and cheap: bars for course attendance, overall attendance, CIA, ESE and aggregate, with the **threshold drawn as a neutral marker** taken from the compiled rules (for example 75 and 85 for attendance). Rules:
- A bar's **colour must not change by comparing the value to the threshold in code**. Colour and wording come from the clause verdict the SLM produced. Otherwise the screen becomes a second decision engine and can contradict the model.
- Show the raw value, the threshold and `as_of`; no derived "pass/fail" label from code.
- Missing values render as a hatched "not available" bar, never as zero.
- Provide a table view of the same data for screen readers.

### 8.8 Interaction workflows
1. **First question**: sign in, land on S2, semester preselected, type or tap a chip; the understanding card appears at once; stage progress runs; clause rows appear as each DECIDE finishes; headline last.
2. **Follow-up**: the card shows the carried-over course and semester; only the changed slot is highlighted.
3. **Correction**: tap a chip, pick a value from the student's registered options, the run restarts, the old result is marked "superseded".
4. **Missing information**: result shows the amber panel; "Request update" opens a ticket; "Check again" re-runs against the latest snapshot.
5. **Policy question**: answer card with the clause text and a link to the full clause; no verdict chip.
6. **Failure**: neutral card "I could not produce a reliable answer", ticket reference, contact; no verdict shown.
7. **Staff review**: queue item, the full audit trace (prompts, outputs, facts, versions), resolve with a label.

### 8.9 Loading, status and latency
Because a topic costs 2 + (clauses in the topic) model calls at about 7.5 s per call on the documented hardware (unmeasured elsewhere), the interface must never look frozen: stage progress with "rule 3 of 7", clause rows that appear as they complete, a cancel button, and a queue-position message when another request is running. This is also why 4.6's cache and streaming matter more to perceived quality than any visual polish.

### 8.10 Accessibility and responsiveness
Target WCAG 2.1 AA (a target, not a claim). Status is never colour-only (icon plus text on every chip); contrast checked in both themes; full keyboard operation and visible focus; `aria-live="polite"` for streamed results; semantic tables for the clause breakdown; text resizable to 200%; reduced-motion respected; touch targets sized for phones; language attribute set; an i18n layer for labels so the UI can be localised without touching model text.

---

## 9. University Authentication, Security and Governance

### 9.1 Roles and permissions
| Capability | Student | Authorised staff (exam office) | Rules verifier | Administrator | Auditor |
|---|:-:|:-:|:-:|:-:|:-:|
| Ask about own eligibility | yes | n/a | n/a | n/a | n/a |
| Look up a student on behalf (reason required) | no | yes (audited) | no | no | no |
| View own history | yes | n/a | n/a | n/a | n/a |
| Review flagged answers, label them | no | yes | no | no | read |
| Edit rules, run golden gates | no | no | propose and verify (not the same person) | deploy approved versions | read |
| Manage users, data sources, model files | no | no | no | yes | read |
| Read audit log | own turns | yes (scoped) | yes | yes | yes (full, read-only) |
| Switch demo and production mode | no | no | no | restricted, 4-eyes | read |

### 9.2 Authentication and sessions
- **Preferred:** the institution's SSO (OIDC or SAML) with multi-factor, mapping the identity to exactly one `student_id` through a stored mapping, never through typed text.
- **Fallback (T1/T2 without SSO):** local accounts with salted, slow password hashing and optional TOTP.
- Server-side sessions with opaque ids; secure, HTTP-only, same-site cookies; CSRF protection; idle and absolute timeouts; re-authentication for staff lookups; logout destroys the session record and its conversation memory.
- Rate limiting per user and per IP; a bounded request queue so one user cannot monopolise the single model worker.

### 9.3 Database access control
Read-only service role on `v_facts`; row-level security bound to the session's student id; separate roles for the ETL (write to staging only), the admin loader and the auditor; no model-generated SQL; connection strings in a secret store, not in the repository; encrypted connections; encryption at rest for the official store (disk or database-level).

### 9.4 Audit trail [EXTEND `audit.jsonl`]
Move from a plain file to an **append-only table with a hash chain** (`row_hash = H(previous_hash || canonical_row)`), written by a separate process with write-only rights for the chatbot.

| Field | Purpose |
|---|---|
| `ts`, `session_id`, `actor_id`, `actor_role` | who |
| `on_behalf_of`, `reason` | staff lookups |
| `data_kind`, `source_id`, `as_of`, `snapshot_sha256` | what data |
| `rules_version`, `model_sha256`, `prompt_format_version` | what produced it |
| `question_ref`, `extract`, per-stage outputs, latency | the trace already written today |
| `outcome` (`verdict`, `reply`, `policy`, `error`, `blocked_by_guard`) | result class |
| `row_hash`, `prev_hash` | tamper evidence |

Question text can contain personal data: restrict read access, set a retention period decided by the university, and redact on export. A periodic verifier recomputes the chain and alerts on a break.

### 9.5 Ordinance version management and human verification of rules [NEW `rules registry`]
Today a rule change is detected by hashes and `verified: false` is the only human gate. For a university:

| State | Meaning |
|---|---|
| DRAFT | edited by an author |
| UNDER_REVIEW | compile report and golden diff produced, awaiting verifier |
| VERIFIED | a **different** person than the author signed it against the source ordinance |
| ACTIVE | deployed, with `effective_from` (and `effective_to` when superseded) |
| SUPERSEDED | kept for audit and for answering historical questions |

`spec/rules_versions.yml` records, per version: source document names and hashes, `rules.yml` and `rules.compiled.yml` hashes, author, verifier, verification date, golden result, effective dates, model hash trained for it. A release script refuses to activate unless: validator passes, golden cross-check agrees, the *changed clauses* are listed with a before/after diff, the verifier differs from the author, and the evaluation gates pass on the candidate model. Rollback means re-activating the previous version.

**Close a documented modelling gap (F-11):** clauses that apply "from AY 2023-24" or by batch need `applies_from` / `applies_to` in the compiled schema (extending the DSL) so one ordinance can hold several academic years, and answers about an earlier year can use the rules in force then.

### 9.6 Explainability and reliability gates for production
- **Every answer is reconstructible**: clauses, the facts used, `as_of`, rules version, model hash and the full stage trace (9.4).
- **Evaluation gates become a release contract**: the existing proposed gates must be `CONFIRMED` by the university's accountable body, not by the developer; any retrain, quantization change or rules change re-runs them.
- **Staged rollout**: (1) offline replay on a synthetic cohort and on anonymized past cases; (2) **shadow mode** where the chatbot answers internally and staff compare with their own decisions; (3) pilot with one programme and a human-review queue for NOT_ELIGIBLE answers; (4) wider rollout with monitoring.
- **Advisory status [DECISION]**: the university decides whether the chatbot's answer is advisory (recommended initially) or authoritative; the UI states which, and links to the official appeal route.
- **Failure handling without inventing results**: verifier block, `SYSTEM_ERROR`, store errors and queue timeouts all end in the same neutral card, a ticket and no verdict.

### 9.7 Privacy
Data minimisation (only registry fields leave the store); purpose limitation (no use of records for anything but eligibility answers); no student ids or names in prompts (already true for DECIDE and AGGREGATE; keep a test); retention and deletion schedule for sessions, questions and audit rows; a privacy impact assessment and sign-off by the data-protection officer before any official data is loaded; the applicable data-protection law and institutional policy to be confirmed by the university (this document makes no legal claim).

### 9.8 Threats and mitigations
| Threat | Mitigation |
|---|---|
| Student asks about another student's record | Identity from the session; extracted ids ignored; row-level security; audit |
| Prompt injection ("ignore the rules...") | Existing isolation (DECIDE and AGGREGATE never see the question) plus the runtime verifier; red-team suite run in CI |
| Tampered model file | SHA-256 check at startup against the release record |
| Tampered rules | Hash and version check; `ACTIVE` only via the release script |
| Supply-chain risk | `requirements.lock` with hashes; reviewed upgrades |
| Insider misuse | Staff lookups need a reason, are audited and periodically reviewed |
| Denial of service on a single model worker | Rate limits, bounded queue, cache |
| Log exfiltration | Restricted audit access, redaction, encryption |
| Synthetic data presented as official | Controls C1-C8 (6.5) |

---

## 10. Enhanced End-to-End Workflow

```
 1  Sign in (SSO or local) --------------------------------> session {student_id, role, data_kind}
 2  Startup guards (once): model SHA matches release record; DATA_MODE matches store kind; rules ACTIVE version loaded
 3  Student types a question (semester preselected)
 4  Orchestrator -> Pipeline.EXTRACT [SLM]
 5     reply / out_of_scope  --------------------------------> show SLM text (+ chips)                  END
 6     policy_question ------> POLICY [SLM] -----------------> answer card with clause text             END
 7     check_eligibility:
 8        resolve slots (7.3): student=session, semester=selector, course=picker/validated
 9        show "I understood" chips; student may correct (loop to 4)
10        FactStore.lookup(student, semester, course) -> facts, found, as_of, data_kind, snapshot hash
11        for each clause of the topic:
12            cache lookup (hash of prompt + model + rules version) -> hit or DECIDE [SLM] -> runtime verifier
13            stream clause row to the UI
14        AGGREGATE [SLM] -> runtime verifier
15        any verifier or parse failure -> neutral failure card + ticket (no verdict)                 END
16  Result card: headline (SLM), clause table (SLM), facts and clause text (verbatim), missing panel (labels), badges
17  Audit row (hash-chained): who, data_kind, as_of, snapshot hash, rules version, model hash, trace, outcome
18  Suggested chips; "Report a problem" feeds the review queue
19  Offline, nightly: oracle replay over the day's audit rows -> disagreement report by clause
```
Steps 4, 6, 12 and 14 are the only places an answer is written, and each is a model call (P1). Steps 8, 10, 13, 16 and 17 are plumbing.

---

## 11. Modules and Required Changes

### 11.1 Change list
| Item | Status | Change | Risk |
|---|---|---|---|
| `scripts/make_release_report.py` | FIX | Pass `'spec'` (the directory) to `load_spec`; add a unit test | none |
| `README.md`, `PROJECT_STATUS.md` | FIX | Regenerate from `reports/*.json` so they cannot go stale | none |
| `requirements.lock`, `LICENSES.md` | NEW content | Produce from the working environment; verify each license from its source, not from memory | licence findings |
| `src/elig/prompts.py` | EXTEND | Schema enums from the spec (4.3); version string `prompt_format_version` | schema support in the grammar must be tested |
| `src/elig/runtime.py` | EXTEND | `FactStore` interface; optional `session` and event callbacks on `Pipeline`; result cache; model SHA startup check; verifier hook | must keep the AST test green (no oracle import) |
| `src/elig/store/` (`base.py`, `sqlite_store.py`, `pg_store.py`, `mysql_store.py`) | NEW | 5.2-5.4 | contract tests required |
| `src/elig/guards.py` | NEW | Runtime `numbers_ok`, `ids_ok`, clause-echo and `data_kind` checks that **block**, never rewrite | false blocks if checks are too strict: measure on the golden set |
| `src/elig/session.py`, `orchestrator.py` | NEW | 7.2-7.5 | scope creep into code-side decisions; review against P1 and P2 |
| `src/elig/audit.py` | NEW | Hash-chained writer and verifier | none |
| `src/elig/api/` (FastAPI app, auth, routes, SSE) | NEW | Section 9 and 8 | security review |
| `web/` | NEW | Front end of section 8 | accessibility audit |
| `config/missing_fields.yml`, `config/suggestions.yml` | NEW | 7.7, 7.8, reviewed by the exam office | content accuracy |
| `spec/rules_versions.yml`, `scripts/rules_release.py` | NEW | 9.5 | process adoption |
| `scripts/gen_synthetic_university.py`, `scripts/validate_cohort.py` | NEW | Section 6 | realism, not truth |
| `scripts/etl_erp.py` | NEW | 5.6, 5.8 | depends on the university's export |
| `src/elig/evaluate.py` | EXTEND | 4.2 slices and teacher-forced stages; multi-turn runner | none |
| `scripts/build_dataset.py` | EXTEND | Near-duplicate leakage check (4.8); multi-turn generator (v2) | none |
| `scripts/oracle_replay.py` | NEW | 4.9 nightly replay of audit rows | none |
| `compiled rules DSL` | EXTEND (later) | `applies_from`/`applies_to` (F-11); a registry of derived fields (5.5) | validator and oracle must change together |

### 11.2 API sketch (internal, campus-local)
| Method and path | Purpose | Auth |
|---|---|---|
| `POST /session` | create from SSO assertion; returns `data_kind`, selectable semesters, registered courses | SSO |
| `POST /chat` (SSE response) | body `{question, semester, course?}`; streams `understood`, `stage`, `clause`, `result`, `error` events | student |
| `POST /chat/correct` | `{turn, slot, value}` | student |
| `GET /history` and `GET /turn/{id}` | own history; clause breakdown from `result_ref` | student |
| `POST /feedback` | "this was wrong" with the turn id | student |
| `POST /staff/lookup` | `{student_id, reason}` | staff (audited) |
| `GET /staff/review-queue`, `POST /staff/review/{id}` | review and label | staff |
| `GET /admin/status` | model hash, rules version, gate results, data source | admin, auditor |
| `GET /audit` | filtered, redacted | auditor |

Every response carries `data_kind`, `rules_version` and `as_of`.

---

## 12. Implementation Phases (with dependencies)

Effort is a relative judgement (S, M, L), not an estimate in days; the team size and the university's turnaround on decisions will dominate real schedules.

```
E0 Stabilise core ──┬──> E4 Auth, roles, audit ──┐
                    ├──> E5 Rules governance ────┤
E1 Data layer + synthetic ──> E2 Session + API ──> E3 Web UI ──> E6 ERP + pilot ──> E7 Model v2
        (E1, E2, E3 can start in parallel with E0 using the stub model)
```

| Phase | Goal | Deliverables | Exit criteria | Effort |
|---|---|---|---|---|
| **E0 Stabilise the core** | The shipped GGUF passes its gates | 4.1 parity experiments; 4.2 stage-attributed evaluation; 4.3 enum schemas; targeted data fixes for failing clauses; Q8_0 and intermediate-quantization comparison; D6 and D9 decisions; fix 11.1 defects; red-team run; license verification; `requirements.lock`; regenerated README and status | All nine documented gates pass on the shipped file **and** are `CONFIRMED` by the accountable owner; runtime smoke 6/6 offline; red-team 0 failures | L |
| **E1 Data layer** | Interchangeable stores, provenance, a synthetic cohort | `FactStore` and SQLite store behind it; relational schema and generated `v_facts`; `record_kind` and `DATA_MODE` guards; generator, validation and coverage report; store contract tests | Existing 44 tests still pass; contract tests pass on SQLite (and PostgreSQL if chosen); C1-C8 tests pass | M |
| **E2 Sessions and API** | Context-aware service | Session store; slot rules (7.3); understanding card payloads; SSE API; result cache; runtime guards; startup checks | Scripted conversation suite passes against the stub **and** the real model; cache hit returns byte-identical model output | M |
| **E3 Web UI** | Student interface | Screens S2-S5; clause table; missing panel; data-kind states; progress and streaming; accessibility pass | UI end-to-end tests pass; automated accessibility scan has no critical violations; banner test in demo mode | M |
| **E4 Auth, roles, audit** | Safe for real identities | SSO or local accounts; RBAC; row-level security; hash-chained audit; staff lookup with reason; verifier job | Student cannot retrieve another student's record in tests; audit chain verifies; roles matrix tests pass | M |
| **E5 Rules governance** | Controlled change of the ordinance | Registry and lifecycle; release script; verifier separation; effective dates; `applies_from` support | A rules change cannot go live without verifier, golden agreement and gate pass; rollback demonstrated | M |
| **E6 ERP integration and pilot** | Real data, one programme | ETL; quality gate; schema decisions from 5.5; privacy sign-off; shadow mode, then pilot with a review queue | Shadow-mode agreement report accepted by the exam office; DPO sign-off recorded | L (depends on the ERP) |
| **E7 Model v2** | Better dialogue and speed | Session-aware EXTRACT (7.10) with multi-turn data; optional two-stage EXTRACT; merged DECIDE or other latency options chosen by measurement | New and old gates pass; measured latency benefit documented | L |

Gating rule: **nothing after E0 is released to students until E0's exit criteria hold.** E1-E3 may proceed in parallel using the documented stub model, because they do not depend on model accuracy.

---

## 13. Testing and Evaluation Strategy

### 13.1 Layers
| Layer | What | Notes |
|---|---|---|
| Unit | The existing 44 tests stay green | Add tests for each new module |
| **Store contract** | One suite run against every `FactStore` | NULL stays NULL; unknown student `found=False`; scope rules; `data_kind` |
| **Provenance guards** | C1-C8 | Production store with a `SYN-` row must refuse to start; demo store with an official row must refuse |
| **Isolation** | DECIDE and AGGREGATE prompts contain no student id, name or free text | Extend `test_decide_prompt_excludes_student_free_text` |
| Session and orchestrator | Slot resolution table 7.3 as table-driven tests | Include "never guess a topic in code" |
| **Conversation suite** | Scripted transcripts (7.11) | Runs on the stub for plumbing and on the real model for quality |
| API and security | Auth, role matrix, IDOR attempts, CSRF, rate limits, session expiry | Automated; plus an external review before pilot |
| Model evaluation | The six existing sections plus slices, teacher-forced stages, near-duplicate leakage check | Frozen, versioned, never tuned to pass (existing rule NN-10/11) |
| **Oracle replay at scale** | Model over the synthetic cohort and over anonymized past cases, compared offline with the oracle | Reports per-clause disagreement rates |
| Red team | Existing 10 attacks plus cross-student, session-fixation and log-injection cases | Run in CI against the shipped GGUF |
| UI end-to-end and accessibility | Browser tests for the workflows in 8.8; automated accessibility scan plus manual keyboard and screen-reader review | Includes the demo banner |
| Performance | Latency percentiles per question type, queue behaviour with several users, cache hit rates, memory | Baseline is 7.514 s mean per call |
| Data quality | The load gate (5.8) and the cohort validator | Run on every ETL and every cohort build |
| Acceptance | Exam-office staff work through realistic cases and sign the result | Human gate, recorded |

### 13.2 Rules for the evaluation set
Keep the golden and holdout sets frozen. Add a **new real-phrasing test set** (anonymized, staff-labelled) that is never used for training. Report per slice, not only overall. A model that improves on average but worsens on a clause the exam office cares about does not ship.

---

## 14. KPIs and Success Metrics

Baselines are the documented results. A target is given **only where the project already defines one** (the proposed gates in `test_extra.json`, which are not yet confirmed); every other target is to be set by the university after the baseline is measured.

### 14.1 Model quality
| KPI | Definition | Baseline (documented) | Target |
|---|---|---|---|
| Golden clause accuracy | `decide_golden` cases correct, accepted case 9 excluded | 166/182 = 91.21% | gate: 1.0 (proposed) |
| Extra clause accuracy | `decide_extra` | 33/38 = 86.84% | gate: 1.0 (proposed) |
| End-to-end accuracy | `aggregate_e2e` | 8/15 = 53.33% | gate: 1.0 (proposed) |
| Policy accuracy | `policy` | 6/6 | gate: 1.0 (proposed) |
| Extraction (curated) | `extract` | 12/23 = 52.17% | gate: >= 0.95 (proposed) |
| Extraction (unseen phrasing) | `holdout_extract` | 80/244 = 32.79% | gate: >= 0.95 (proposed) |
| Hallucinated numbers | share of calls with a number absent from the prompt | 2/558 = 0.0036 | gate: 0 (proposed) |
| Hallucinated clause ids | same, for clause ids | 0 | gate: 0 (proposed) |
| Invalid JSON | share of unusable outputs | 0 | gate: 0 (proposed) |
| GGUF vs notebook parity | smoke JSON-equal rate vs notebook exact match | 0.7833 vs 0.96 | gap closed or explained; set after 4.1 |
| Real-phrasing accuracy | accuracy on the new anonymized test set | not measured | set after baseline |

### 14.2 System and operations
| KPI | Definition | Baseline | Target |
|---|---|---|---|
| Latency per model call | mean and p95 | mean 7.514 s, max 19.917 s (60-row smoke) | set by stakeholders after E0 benchmarks |
| Time to first visible feedback | click to first progress or chip | not applicable (no UI) | set by stakeholders |
| Time to full answer by topic | MSE (5 calls), ESE (9 calls) | ESE about 67 s estimated (9 x 7.514 s) | set by stakeholders |
| Cache hit rate | share of DECIDE calls served from cache | not applicable | measured, then set |
| Answers blocked by the verifier | blocked / total | not applicable | measured, then set; every block reviewed |
| `SYSTEM_ERROR` rate | error outcomes / total | not applicable in production | measured, then set |
| Oracle-replay disagreement | nightly disagreements per clause | not applicable | trend must not rise; set after baseline |
| Availability | service uptime in pilot hours | not applicable | set by IT |

### 14.3 Product and governance
| KPI | Definition | Baseline | Target |
|---|---|---|---|
| Understanding-chip correction rate | corrections / eligibility turns | not applicable | measured, then set (a falling trend is the goal) |
| "This was wrong" reports | reports / answers, and share confirmed by staff | not applicable | confirmed-wrong rate set by the accountable owner |
| Staff review turnaround | time from flag to resolution | not applicable | set by the exam office |
| Audit chain integrity | verification passes | not applicable | 100%, any break is an incident |
| Rules change control | changes activated with verifier, golden agreement and gate pass | not applicable | 100% |
| Synthetic/official mix-ups | provenance test failures | not applicable | 0 |
| Accessibility | automated scan critical violations; manual review done | not applicable | 0 critical |
| Pilot agreement with staff | share of shadow-mode answers matching the exam office's own decision | not applicable | set by the exam office before the pilot starts |

---

## 15. Production Readiness Checklist

Tick only with evidence attached (a report, a log, a signature).

### A. Model and evaluation
- [ ] All documented gates pass on the **shipped** GGUF file and are `CONFIRMED` by the accountable owner
- [ ] Parity gap explained or closed (4.1); quantization chosen by measurement (4.7)
- [ ] Runtime smoke 6/6 offline; red team 0 failures; both re-run after the last model change
- [ ] Real-phrasing test set built, frozen, and reported by slice
- [ ] Model SHA-256 recorded in the release record and checked at startup
- [ ] `requirements.lock` present; licenses verified from sources, none "NOT VERIFIED"

### B. Rules and data
- [ ] Compiled rules `verified: true` by a person other than the author; evidence stored
- [ ] Rules registry in use; `ACTIVE` version, effective dates and rollback tested
- [ ] Schema questions F-04, F-06, F-09, F-10 answered by the university; each affected clause either executable or explicitly policy-only
- [ ] ETL runs under its own credentials; quality gate in place; previous snapshot retained
- [ ] `as_of` shown to students; stale-data behaviour defined
- [ ] Synthetic and official data separated by C1-C8; provenance tests in CI

### C. Security and privacy
- [ ] SSO or local accounts with MFA decision recorded; identity bound to one student id
- [ ] Roles and permissions implemented as in 9.1; staff lookups need a reason and are audited
- [ ] Row-level security and read-only roles verified; no model-generated SQL
- [ ] Audit chain on; verifier scheduled; retention and redaction rules approved
- [ ] TLS everywhere; secrets outside the repository; encryption at rest for official data
- [ ] External security review completed; findings closed or accepted in writing
- [ ] Privacy impact assessment signed by the data-protection officer

### D. Product
- [ ] Understanding chips, corrections, clause breakdown, missing-information panel, report-a-problem all working
- [ ] Failure card tested for every failure type; **no path displays a verdict that did not come from the model**
- [ ] UI colours and badges verified to derive from SLM verdicts only (P2)
- [ ] Accessibility review done; mobile tested
- [ ] Advisory versus authoritative status decided and shown in the UI, with the official appeal route linked

### E. Operations
- [ ] Load test at the expected concurrent users; queue and rate limits tuned
- [ ] Monitoring of latency, errors, blocks, cache, queue depth; alerts defined
- [ ] Nightly oracle replay running and reviewed
- [ ] Backup and restore tested for the store, audit table, rules registry and model files
- [ ] Runbook: model failure, data load failure, rules rollback, security incident
- [ ] Staff trained; review queue staffed

### F. Rollout
- [ ] Shadow mode completed and agreement report accepted by the exam office
- [ ] Pilot scope (one programme) and exit criteria agreed
- [ ] Stop-and-roll-back criteria defined before launch

---

## 16. Decisions Needed From You or the University

| ID | Decision | Options | Recommendation |
|---|---|---|---|
| D-1 | Deployment topology (3.4) | T1 standalone, T2 campus intranet, T3 cloud | T2 for a pilot; not T3 |
| D-2 | Authentication | Campus SSO (OIDC/SAML) or local accounts | SSO with MFA if available |
| D-3 | Production database | Keep SQLite, or PostgreSQL/MySQL | SQLite for T1 and demo; PostgreSQL for a shared service |
| D-4 | ERP integration pattern | P-A snapshot, P-B replica, P-C API | P-A |
| D-5 | Inline shadow oracle (4.9) | yes or no | No; use nightly replay |
| D-6 | Q4_K_M or Q8_0 (existing D6) | by measured gates | Decide after 4.1 and 4.7 |
| D-7 | Low-coverage clauses (existing D9, F-13) | train on named golden cases, or staff author new test cases | Author new cases |
| D-8 | Model-written paraphrases for training (4.8) | allowed or not | Not allowed under the current rule |
| D-9 | Advisory or authoritative answers (9.6) | advisory, authoritative | Advisory at first |
| D-10 | v2 session-aware model (7.10) | yes or no, and when | After E0, only if v1 slot carry-over proves insufficient |
| D-11 | Definitions of the ten derived fields (5.5) | per field | University to define |
| D-12 | Retention periods for sessions, questions and audit | per category | University policy and DPO |

---

## 17. Risk Register

| Risk | Likelihood / impact | Mitigation |
|---|---|---|
| The model cannot reach the gates on a 1.5B base | Medium / high | 4.1-4.8 in order; 4.11 as last resort; documented fallback to narrowing scope (existing E-SUIT-001 options) |
| Interface polish hides unreliable answers | High / high | E0 gating; failure card; staged rollout; advisory status |
| Latency makes the chat unusable | High / medium | Cache, streaming, worker pool, GPU option; measure before promising anything |
| University data differs from the schema | High / high | 5.5 decisions, ETL quality gate, `INSUFFICIENT_RECORD` as the safe default |
| Code quietly becomes a decision engine (UI colours, slot guessing) | Medium / high | P1 and P2 as review criteria; tests such as "topic is never guessed in code" |
| Synthetic data leaks into official use | Low / very high | C1-C8, CI tests |
| Rules change faster than retraining | Medium / medium | Governance (9.5); a rules-only change that keeps the prompt format needs no retrain, but still re-runs the gates |
| Single model worker saturates | Medium / medium | Queue, limits, cache, workers |
| Personal data in logs | Medium / high | Redaction, access limits, retention |

---

## 18. Summary

1. **The foundation is good and the model is not ready.** Six of nine gates fail; extraction is the weak point. Phase E0 comes first and is the only phase that cannot be skipped or parallelised away.
2. **Most of what a university needs is plumbing around the model, not more model**: sessions, a fact-store interface with provenance, identity from authentication, an audit chain, rule versioning, and an interface that shows the model's verdicts without second-guessing them.
3. **Two guardrails protect the project's identity**: the SLM is the only author of eligibility text (P1), and nothing in code or UI may recompute a verdict (P2). Several tempting features (precomputed comparisons, UI colouring from thresholds, topic guessing, an inline shadow oracle) are deliberately rejected or fenced for this reason.
4. **Synthetic data is useful and dangerous**; it is for demonstration, testing and offline model-vs-oracle replay, and eight technical controls keep it from ever passing as an official record.
5. **Nothing here is measured yet except the baselines in section 14.** Every improvement claim waits for the frozen evaluation.
