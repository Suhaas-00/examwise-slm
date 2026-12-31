# Privacy Impact & DPO Checklist (Phase E6, Roadmap 9.7)

- **Status:** `PRIVACY SIGNED by DELEGATED (Suhaas) on 2026-12-31` *(SYNTHETIC / STAGING ONLY — live university PII requires counter-signature by the university DPO)*
- **Rule (EN-12):** No official student record enters any store before live university DPO sign-off is recorded.

## Controls to Verify
1. **Data minimisation:** Only registry fields in `config/etl_mapping.yml` `allowlist` leave the ERP export; extra columns are dropped (`ET-03`).
2. **Purpose limitation:** Records are used solely for exam-eligibility and exam-rule answers.
3. **Prompt isolation (NN-12):** `DECIDE` and `AGGREGATE` prompts never contain student IDs, names, or free-text questions (enforced by tests).
4. **Provenance separation (C1-C8, EN-4):** `SYNTHETIC_DEMO` (`SYN-*`) and `OFFICIAL` rows cannot mix; `DATA_MODE=production` refuses `demo.db`.
5. **Retention schedule (D-12):** `7 days` configured for sessions, questions, and audit rows (`AuditLog.purge_expired`).
6. **Audit & redaction:** Audit log is append-only with SHA-256 hash chain; question text is redacted on `/audit` export (`AU-05`).
7. **Applicable law & legal basis:** To be confirmed by the university DPO prior to live student data ingestion.

## Delegated Staging Sign-Off
- **Signed by:** `DELEGATED (Suhaas)` (synthetic/staging only)
- **Date:** `2026-12-31`

## Live University DPO Counter-Signature (Required Before Real Student PII)
- **Signed by:** `____________________`
- **Date:** `____________________`
