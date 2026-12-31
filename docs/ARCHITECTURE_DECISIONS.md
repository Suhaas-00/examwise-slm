# Architecture & Governance Decisions Log

All delegated decisions recorded on **2026-12-31** under `DELEGATED (Suhaas) on 2026-12-31` (see `spec/decisions.yml`).

## Roadmap Decisions (`D-1` to `D-12`)
| ID | Decision | Rationale |
|---|---|---|
| `D-1` | `T2` — Campus intranet | Keeps student records inside the university network behind TLS (`deploy/nginx.conf.template`), no public cloud PII exposure. |
| `D-2` | Local accounts | Already implemented in `src/elig/auth.py` with role-based access (`src/elig/rbac.py`). Upgradeable to campus SSO later. |
| `D-3` | MySQL 8.0+ for prod, SQLite for demo/staging | Dual store supported (`spec/schema_relational.sql`, `spec/schema_relational_mysql.sql`). |
| `D-4` | `P-A` — Snapshot ETL | Air-gapped snapshot CSV ingestion (`scripts/etl_erp.py`) with allow-list, quality gates, atomic swap, and rollback. |
| `D-5` | `no` — Nightly oracle replay | Preserves strict runtime separation (`oracle.py` never imported at runtime); uses `scripts/oracle_replay.py` offline. |
| `D-6` | `Q8_0` | Measured better accuracy than `Q4_K_M` (`reports/parity_diagnosis.json`: `91.7%` vs `78.3%` exact match). |
| `D-7` | Author new cases | 8 low-coverage cases verified in `spec/golden/low_coverage_draft.json`. |
| `D-8` | No LLM paraphrases for training | Deterministic augmentation only in `scripts/build_dataset.py`. |
| `D-9` | Advisory mode | Every student answer shows `as_of` and links to the official exam appeal route. |
| `D-10` | `yes` — Phase E7 v2 prep/code | Isolated `src/elig/prompts_v2.py`, `scripts/gen_multiturn.py`, `scripts/check_nonregression.py` built without disrupting v1. |
| `D-11` | All 10 derived `rule_fields` defined | Documented in `docs/D11_DERIVED_FIELDS.md` and added to `spec/record_schema.json`. |
| `D-12` | 7-day retention | Sessions, questions, and audit rows retained 7 days (`AuditLog.purge_expired`). |

## Resolved Open Flags (`spec/FLAGS.md`)
| Flag | Resolution |
|---|---|
| `F-01` | Case 9 accepted disagreement (confirmed by Suhaas on 2026-12-13). |
| `F-02` | `attempts <= 3` stays `ELIGIBLE` (consistent with golden set). |
| `F-03` | Delegated `spec/questions.json` accepted (extend with real anonymised phrasings before live launch). |
| `F-04` | All 10 `rule_fields` added to `spec/record_schema.json` and marked `source: schema`; `validate_spec.py` no longer emits `F-04`. |
| `F-06` | Configurable `config/programmes_70_30.yml` created (`DELEGATED_PLACEHOLDER`). |
| `F-08` | Skipped clause IDs (`R03`, `R13–R16`, `R18`, `R47–R49`) confirmed intentional. |
| `F-09` | `course_record.course_type` added to schema; `NULL` means not recorded (`INSUFFICIENT_RECORD`). |
| `F-10` | `R10-ESE-ATT-SHORTAGE-FINE` compiled as executable `decision_table`; valid medical must take supplementary; fine uses `attendance_fine_paid_before_last_working_day`; `R10` `ELIGIBLE` clears `R08`/`R09` shortage in `ese_eligibility`. |

## Model Licensing Trade-off
- `Qwen/Qwen2.5-1.5B-Instruct` is **Apache-2.0** (commercial-ready) but failed 5/9 golden gates on Q8_0.
- `Qwen/Qwen2.5-3B-Instruct` (configured in `colab/train_colab.ipynb`) is **Qwen Research License (`qwen-research`, non-commercial research/evaluation only)**. For commercial campus deployment, either license it from Alibaba Cloud or evaluate Apache-2.0 `Qwen2.5-7B-Instruct`.
