# Production Readiness Checklist Status (Roadmap Section 15)

Updated: **2026-12-31** (`feat/complete-e6-e7-r10-prod`)

## A. Model and Evaluation
- [ ] All documented gates pass on the **shipped** GGUF file and are `CONFIRMED` by the accountable owner — *requires running `colab/train_colab.ipynb` (Qwen2.5-3B-Instruct) on a T4 GPU; current 1.5B Q8_0 failed 5/9 gates (`E-SUIT-001` overridden on 2026-12-15).*
- [x] Parity gap diagnosed (`reports/parity_diagnosis.json`); `Q8_0` selected (`D-6`).
- [x] Runtime smoke offline (`reports/runtime_smoke.json`: `all_ok: true`) and red team (`reports/redteam.json`: `0` failures) — *re-run after 3B retraining.*
- [x] Real-phrasing test set frozen (`spec/golden/real_phrasing.jsonl`, 66 entries).
- [x] Model SHA-256 recorded (`reports/final_release.json`, `spec/rules_versions.yml`).
- [x] `requirements.lock` present; upstream licenses verified (`LICENSES.md`, flagging `Qwen2.5-3B` `qwen-research` non-commercial restriction).

## B. Rules and Data
- [x] Compiled rules `verified: true` (`spec/rules.compiled.yml`) with evidence in `spec/decisions.yml`.
- [x] Rules registry active (`spec/rules_versions.yml`: `v2026.1.1`, superseding `v2026.1`), tested by `tests/test_rules_registry.py`.
- [x] Schema/rule gaps resolved: `F-04` (`rule_fields` added to `spec/record_schema.json` + `docs/D11_DERIVED_FIELDS.md`), `F-06` (`config/programmes_70_30.yml`), `F-09` (`course_type` + `NULL=INSUFFICIENT_RECORD`), `F-10` (`R10` executable `decision_table` + `tests/test_r10_decision_table.py`).
- [x] ETL allow-list, quality gates, atomic swap, and rollback verified (`scripts/etl_erp.py`, `tests/test_etl.py`, `data/sample_erp_export.csv`).
- [x] `as_of` shown in UI/API; provenance separation enforced (`tests/test_provenance.py`).

## C. Security and Privacy
- [x] Auth mode decided (`D-2: local accounts`); RBAC & security matrix tested (`tests/test_security.py`, `tests/test_rbac_matrix.py`).
- [x] Audit chain verifier ready (`scripts/verify_audit_chain.py`); 7-day retention configured (`D-12`).
- [x] TLS reverse proxy template (`deploy/nginx.conf.template`), `.env.example` (no committed secrets), non-root `Dockerfile`.
- [x] Delegated staging privacy sign-off recorded (`reports/privacy_checklist.md`).
- [ ] **External/Live Only:** Campus CA TLS certificates, encryption-at-rest volume setup, external security review, and **live university DPO counter-signature** before real student PII.

## D. Product
- [x] Web UI templates, clarification chips, clause breakdown, missing-info panel, failure states (`tests/test_ui_states.py`).
- [x] Advisory mode decided (`D-9`) with official appeal URL config (`ELIG_APPEAL_URL`).
- [ ] **External/Live Only:** Browser accessibility & mobile device sign-off on campus deployment.

## E. Operations
- [x] Concurrent load test script & baseline (`scripts/load_test.py`, `reports/load_test.json`).
- [x] Health check script (`scripts/health_check.py`).
- [x] Nightly oracle replay (`scripts/oracle_replay.py`, `reports/oracle_replay.json`).
- [x] Backup/restore utility with SHA-256 verification (`scripts/backup_restore.py`).
- [x] Production runbook (`docs/PRODUCTION_RUNBOOK.md`).
- [ ] **External/Live Only:** Staff training session and live alerting hook-up (Prometheus/cron).

## F. Rollout
- [x] Shadow mode comparison executed on synthetic cohort (`reports/shadow_report.json`, 11/12 agree, 1 seeded triage item).
- [x] Pilot plan, exit criteria, and stop/rollback triggers documented (`docs/PILOT_PLAN.md`).
- [ ] **External/Live Only:** Repeat shadow comparison on real Exam Office decisions before live BTech pilot.
