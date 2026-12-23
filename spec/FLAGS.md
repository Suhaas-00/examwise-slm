# FLAGS: open issues found while adapting the kit to your files

Severity: **BLOCKS** = the agent stops until you answer. **LIMITS** = the system works but cannot do something. **INFO** = awareness.
Each flag lists what I saw, the evidence, and your options. Nothing here was decided silently.

## Blocks the pipeline

| ID | Issue | Evidence | Your options |
|---|---|---|---|
| F-01 | **R04 contradicts golden case 9.** `rules.yml` R04 carries a human override: limit UG 3, PG 1, decided by `programme_level`. Golden case 9 (UG, 1 attempt used) expects `INSUFFICIENT_RECORD` because "programme_duration is not in the record schema". | `python scripts/crosscheck_golden.py` prints it. 182 of 183 cases agree with the compiled rules; this is the only disagreement. | **(A)** case 9 is outdated: edit `test.json` case 9 to `ELIGIBLE` (you edit, the agent never does). **(B)** accept the disagreement: reply `ACCEPT GOLDEN DISAGREEMENT 9: <reason>`; case 9 is then excluded from the gate. **(C)** the rule is wrong: tell me the intended R04 logic. |
| F-03 | **Your `questions.json` is byte-identical to `test.json`.** It contains no student questions. | `cmp questions.json test.json` | Send the intended file. Until then `spec/questions.json` is an AI draft written for this kit (29 groups, 42 clause phrase sets). The validator refuses an identical file (E-DATA-DUP). |

## Limits what the system can answer

| ID | Issue | Evidence | Your options |
|---|---|---|---|
| F-04 | **10 fields your rules and golden cases use are not in `record_schema.json`** (they sit under `rule_fields` in test.json): `application_submitted_before_deadline`, `courses_in_cia_repeat`, `failed_ese_courses_count`, `failed_final_semester_courses`, `failed_trimester_number`, `final_year_odd_semester_backlog`, `in_final_semester_with_penultimate_backlog`, `previous_major_studio_passed`, `programme_aggregate_percentage`, `semester_9_internship_passed`. | 11 compiled clauses read them (R29, R30, R31, R36, R37, R39, R40, R41, R42, R43, R45). Against a record store that follows the schema they always return `INSUFFICIENT_RECORD`. | Extend `record_schema.json` with these fields (and tell me where they live), or accept that those topics cannot answer from real records. |
| F-06 | **R19 needs a list of "70/30 programmes" that is not in `rules.yml`** (R33 also mentions it). | `rules.yml` R19 `applies_to` refers to source pages 10-11. | Provide the list. Until then: programmes in a named group are `NOT_APPLICABLE`, any other programme is `INSUFFICIENT_RECORD` (needs `programme_list_70_30`). |
| F-10 | **R10 (attendance shortage fine, medical cases) is not executable.** It is a multi-branch table with no golden case. Open questions: does a valid medical case still allow paying the fine when overall attendance is 75% or more? what if the certificate is late but the fine is paid? how do per-course and overall shortages combine? | The clause text is about 1,400 characters of branches. | Write a decision table (rows: overall attendance band, medical status, fine paid, verdict) and I compile it. Until then R10 is answered as policy text, and the ESE topic's `NOT_ELIGIBLE` messages point at R10. R17, R44, R46 are also policy-only. |
| F-09 | **Course type (theory / practical / both) is not in the schema**, but R25, R26 and R32 depend on it. `practical_*` and `ese_percentage` are "number or null" in the schema, yet your golden treats an absent value as `INSUFFICIENT_RECORD`. R26's header field is the *semester* aggregate but golden tests *course* fields. | `record_schema.json`, golden cases 79-88, 95-108. | Add a `course_type` field, and say whether NULL means "no such component" or "not recorded". R25 and R32 each have their own topic so a NULL cannot poison other answers. |
| F-14 | **Formats unknown:** student id (golden uses `T0001`), course id, semester (golden `SEM-TEST`). No course catalogue, so a course given by name cannot be resolved. | `record_schema.json` says only `string`. | Give examples of real values and, if students use course names, a catalogue. The kit trains on `S` + 4 digits, `CS301`-style courses and `2025-ODD`-style semesters (placeholders). |

## Design decisions of this kit that need your sign-off

| ID | Decision | Why |
|---|---|---|
| F-12 / D3 | Combining clause results into one answer per **topic** (17 topics; most use "all clauses must hold", special supplementary uses "any route suffices"). **A definite failure beats missing data** (`failure_first`). | Your golden is per clause; a student asks per exam. The old kit's "missing data first" rule made less sense once clauses are independent. Switch in `rules.compiled.yml: meta.precedence_failure_vs_missing`. |
| D8 | A fifth verdict **`NOT_APPLICABLE`** (the clause does not apply to this programme/batch). | Without it, a clause for another programme would have to say `NOT_ELIGIBLE`, which is false. Your golden has no such case; 9 of my extra cases cover it. |
| F-13 / D9 | **Golden isolation leaves 8 clauses with almost no training rows** (R05, R06, R07, R12, R39, R40, R41, R42): every possible input of these one-field clauses is already a golden or fixture case, and golden prompts are never trained on. | Measured, not guessed: see `clauses_with_at_most_one_training_row` in the dataset manifest. They are therefore tested as *unseen clauses*. If that fails, you may move named golden cases into training (`golden_moved_to_training`), and those cases leave the gate. A prompt that an end-to-end case also produces stays excluded. |
| A-06/A-09 | Topic grouping, topic phrases, R05 as its own topic, R25/R32 as their own topics. | See `rules.compiled.yml`. |

## Verify and awareness

| ID | Item |
|---|---|
| F-02 | **"Within the limit" vs "chances remain".** R35 (and R04) use `attempts <= 3`. Golden marks `attempts = 3` as ELIGIBLE although all three chances are then used; the golden reason itself calls this ambiguous. Kept as golden has it. Confirm which question the clause answers. |
| F-05 | **Field names in `rules.yml` differ from the schema** (21 of its 37 distinct `field` names are not schema names): `course_attendance_percentage` -> `..._last_working_day`, `first_year_backlog_count` -> `year1_backlog_count`, `first_and_second_year_backlog_count` -> `year1_and_year2_backlog_count`, `ese_hall_ticket_cleared` -> `..._by_exam_office`, `cia_aggregate_percentage*` -> `cia_percentage`, `course_overall_percentage` -> `course_aggregate_percentage`; `outstanding_dues_cleared` = AND of the 7 `dues.*` booleans; `attendance_rules_met` is derived and not compiled. I applied the renames (assumption A-07). |
| F-07 | **Coverage of your golden set:** 183 cases over 34 clauses. No case for R09, R11, R12, R32 (executable) nor R10, R17, R44, R46 (not compiled). Never tested: scope mismatch, `R21` for batch 2023 and later, `R02` with attendance 75 or more, a failing check together with a missing field. This kit adds 38 extra decide cases for those (`test_extra.json`), hand-derived, unsigned. |
| F-08 | `rules.yml` has no clauses R03, R13-R16, R18, R47-R49. Intentional? |
| F-11 | R38's "NEP batch" and R01's "from AY 2023-24" are not modelled: no field says which batch is NEP, and no rule varies by semester or academic year (the old per-semester ruleset was removed). |
| F-15 | R05 (deputation exemption from the repeat limit in R04) is its own topic, so its interplay with R04 is not combined. |
| F-16 | R02 fee amounts (500 UG, 1000 PG) are not checked; only `repeat_mse_fee_paid_per_course_per_attempt` is. |
| F-17 | **Latency.** One ESE question costs 9 model calls (extract, 7 clause decisions, aggregate); the EXTRACT prompt alone is about 1,300 tokens. Measure on your CPU in Phase 06. |
| F-18 | No real student phrasing, mixed-language text or typos beyond a few samples. Extraction accuracy on real messages is unknown until you supply some (R7). |
