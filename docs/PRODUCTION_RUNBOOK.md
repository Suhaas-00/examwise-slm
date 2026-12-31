# Production Operations Runbook (`D-1=T2` Campus Intranet)

## 1. Deployment Architecture
- **App container:** Non-root FastAPI/Uvicorn (`Dockerfile`), port `8000` bound to localhost inside the Docker network.
- **TLS Proxy:** `nginx:1.27-alpine` (`deploy/nginx.conf.template`), TLS 1.2/1.3, HSTS, `X-Frame-Options: DENY`, `nosniff`.
- **Storage:** Read-only bind mounts for `data/`, `models/gguf/`, `spec/`, and `config/`; writable mount only for `reports/` (audit log).
- **Offline guarantee:** Runtime never imports `oracle.py` and makes zero outbound network calls (`runtime_smoke.json`).

## 2. Monitoring & Alert Thresholds
Run `python3 scripts/health_check.py` every 5 minutes via cron/systemd timer and verify:
- **DB integrity:** `PRAGMA integrity_check == ok`
- **Spec validity:** `0` errors
- **Rules registry:** exactly `1` `ACTIVE` version
- **Audit chain:** `python3 scripts/verify_audit_chain.py` nightly (`0` breaks)
- **Nightly oracle replay (`D-5=no`):** `python3 scripts/oracle_replay.py --db <live.db> --out reports/oracle_replay.json`

Alert on: health check non-zero, error rate `> 2%` (15m window), guard-block spike `> 5%`, or P95 latency exceeding pilot baseline by `> 2×`.

## 3. Incident Playbooks

### A. Model Failure / Bad Verdict / Drift
1. Switch advisory UI banner to degraded/unavailable notice.
2. Verify SHA-256 of the mounted GGUF matches `reports/final_release.json` / `spec/rules_versions.yml`.
3. Revert to previous verified GGUF file in `models/gguf/` and restart container (`docker compose restart examwise`).
4. Re-run `scripts/runtime_smoke.py` and `scripts/redteam.py` before reopening student traffic.

### B. ERP Data Load Failure (`D-4=P-A`)
1. `scripts/etl_erp.py load` validates schema, ranges, and duplicates before touching the live DB; a rejected load leaves the previous snapshot live.
2. If a bad snapshot was swapped in, roll back immediately:
   ```bash
   python3 scripts/etl_erp.py rollback --db data/official.db
   ```
3. Inspect the rejected rows/flags in the JSON output and notify the ERP owner.

### C. Rules Version Rollback (`E5`)
1. Use `scripts/rules_release.py` to roll back `spec/rules_versions.yml` to the prior verified version.
2. Restore matching `spec/rules.yml` and `spec/rules.compiled.yml` from backup (`scripts/backup_restore.py restore`).
3. Verify `python3 scripts/validate_spec.py --require-verified` passes and restart service.

### D. Security or Privacy Incident (`E-ENH-DATA`)
1. Immediately stop container (`docker compose stop examwise`).
2. Preserve `reports/audit.jsonl` (do NOT edit or truncate) and run `python3 scripts/verify_audit_chain.py`.
3. If `SYNTHETIC_DEMO` and `OFFICIAL` rows mixed or PII leaked, purge the affected DB copy, rotate `ELIG_SESSION_SECRET`, and notify the university DPO within 24 hours.

## 4. Backup & Restore Drill
```bash
# Backup
python3 scripts/backup_restore.py backup --out backups/$(date +%Y%m%d)
# Restore & SHA-256 verify
python3 scripts/backup_restore.py restore --src backups/YYYYMMDD
```
Test restore into a staging directory monthly.
