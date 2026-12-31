# D-11: Canonical Definitions of Derived `rule_fields`

> **Status:** `DEFINED_DELEGATED` (`DELEGATED (Suhaas) on 2026-12-31`).
> Added to `spec/record_schema.json` and `config/etl_mapping.yml` to resolve `FLAGS.md F-04`.
> Confirm SQL derivations against the university's live ERP tables before live student ingestion.

| Field Path | Type | Clauses | Canonical Definition / Derivation | Source Owner |
|---|---|---|---|---|
| `rule_fields.application_submitted_before_deadline` | `boolean` | `R39` | `true` iff the student's supplementary exam registration timestamp `submitted_at <= published_supp_deadline` for the target semester; `NULL` if no registration window is published. | Examination Office |
| `rule_fields.courses_in_cia_repeat` | `integer` | `R45` | Count of distinct courses in the current semester where the student holds an active `CIA_REPEAT` registration status. | Examination Office |
| `rule_fields.failed_ese_courses_count` | `integer` | `R36`, `R37` | Count of distinct courses where the most recent ESE attempt is recorded as `FAIL` (below the programme's ESE passing minimum) and not yet cleared. | Examination Office |
| `rule_fields.failed_final_semester_courses` | `boolean` | `R42` | `true` iff `student.is_final_year = true` AND the student is in their final semester AND has `>= 1` uncleared failed course registered in that final semester. | Examination Office |
| `rule_fields.failed_trimester_number` | `integer` | `R43` | For MBA students (trimester calendar), the 1-indexed trimester number (`1..6`) in which the target failed course occurred. | Examination Office (MBA) |
| `rule_fields.final_year_odd_semester_backlog` | `boolean` | `R41` | `true` iff `student.is_final_year = true` AND the student has `>= 1` uncleared backlog originating from a final-year odd semester (e.g., Sem 7 in a 4-year UG or Sem 3 in a 2-year PG). | Examination Office |
| `rule_fields.in_final_semester_with_penultimate_backlog` | `boolean` | `R40` | `true` iff the student is currently enrolled in the programme's final semester AND has `>= 1` uncleared backlog from the immediately preceding (penultimate) semester. | Examination Office |
| `rule_fields.previous_major_studio_passed` | `boolean` | `R29` | For Architecture students, `true` iff the sequential prerequisite Major Studio course (`n - 1`) has final status `PASS`. | Architecture Department |
| `rule_fields.programme_aggregate_percentage` | `number (0-100)` | `R31` | Credit-weighted cumulative percentage across all completed courses in the PG programme up to the current snapshot: `SUM(course_aggregate_pct * credits) / SUM(credits)`. | Examination Office |
| `rule_fields.semester_9_internship_passed` | `boolean` | `R30` | For Architecture students, `true` iff the mandatory Semester 9 Internship course carries final status `PASS`. | Architecture Department |

## NULL Semantics (`F-09`)
If any upstream ERP value required to compute a field is missing or unapproved, emit **`NULL`** (never default to `0` or `false`). Downstream, the oracle returns `INSUFFICIENT_RECORD` so no student is wrongly marked ineligible from absent data.
