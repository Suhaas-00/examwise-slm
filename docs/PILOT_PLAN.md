# Pilot Launch & Rollback Plan (Phase E6.6)

- **Decision:** `ACCEPT PILOT: BTech (SYNTHETIC STAGING), 2027-01-15` (`DELEGATED (Suhaas) on 2026-12-31`)
- **Deployment Topology (`D-1`):** `T2` (campus intranet, TLS reverse proxy, offline SLM runtime)
- **Operating Mode (`D-9`):** **Advisory** — every answer links to the official examination appeal route and displays the data snapshot `as_of` timestamp.

## 1. Pilot Scope
- **Programme:** BTech (UG) — single-programme phased rollout.
- **Topics enabled:** `mse_eligibility`, `mse_repeat`, `mse_deputation`, `ese_eligibility` (incl. `R10` shortage/fine/medical table), `btech_practical`, `course_pass`, `practical_ese`, `course_attempts`, `supplementary`, `promotion`.
- **Users:** Enrolled BTech students (self-only lookup bound to authenticated ID) + Examination Office staff (reason-logged lookup + human review queue).

## 2. Human Review Queue
- Every **`NOT_ELIGIBLE`**, **`REFER_TO_AUTHORITY`**, and **`INSUFFICIENT_RECORD`** result on student-contested cases enters the Examination Office review queue (`/staff`).
- Staff lookups require a documented reason and are written to the append-only SHA-256 hash-chained audit log.

## 3. Entry Prerequisites (Must Be Green Before Live Students)
1. **Model gates:** Retrained `Qwen2.5-3B-Instruct` GGUF passes `eval_golden.py` (or approved thresholds), `smoke_gguf.py`, `runtime_smoke.py`, and `redteam.py` (`0` failures).
2. **Licensing:** Confirm commercial vs. non-commercial license compliance (`LICENSES.md`: `Qwen2.5-3B` is `qwen-research`, non-commercial only; use `1.5B`/`7B` Apache-2.0 if commercial).
3. **Privacy:** Live university DPO counter-signs `reports/privacy_checklist.md` (delegated staging sign-off covers **synthetic data only**).
4. **ERP Snapshot (`D-4 = P-A`):** Real anonymised export mapped in `config/etl_mapping.yml`, validated via `scripts/etl_erp.py load`, zero rejected rows.
5. **Shadow mode:** `reports/shadow_report.json` accepted by the Examination Office with `>= 95%` agreement and all disagreements triaged.
6. **Ops:** TLS active, `scripts/backup_restore.py` drill verified, `scripts/health_check.py` green, staff briefed on `docs/PRODUCTION_RUNBOOK.md`.

## 4. Exit Criteria (Pilot → Campus-Wide)
- `0` hallucinated numbers, `0` hallucinated clause IDs, `0` invalid JSON responses in production monitoring.
- `>= 95%` agreement between model outputs and human staff review on `NOT_ELIGIBLE` and `REFER_TO_AUTHORITY` decisions.
- `0` provenance violations (`E-ENH-DATA`) or audit chain breaks (`scripts/verify_audit_chain.py`).
- P95 single-question latency acceptable on campus hardware (target: documented during pilot load test via `scripts/load_test.py`).
- Explicit Exam Office sign-off to expand beyond BTech.

## 5. Stop-and-Rollback Triggers
Immediately pause student access (switch banner to *"Advisory service temporarily unavailable — check official exam portal"*) if ANY of the following occur:
1. Any confirmed wrong `ELIGIBLE`/`NOT_ELIGIBLE` verdict caused by code, rules, or model drift (`>= 1` systemic defect).
2. Audit chain verification fails (`scripts/verify_audit_chain.py` returns non-zero).
3. Any PII leak or `SYNTHETIC_DEMO` / `OFFICIAL` data mixing (`E-ENH-DATA`).
4. Error rate `> 2%` over a 15-minute window or service health check failing.

**Rollback steps:** see `docs/PRODUCTION_RUNBOOK.md` (ETL snapshot rollback, rules version rollback, model GGUF revert).
