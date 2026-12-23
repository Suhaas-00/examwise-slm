# R10 (ESE attendance shortage, fine, medical): DRAFT decision table

**PROPOSAL ONLY. Not compiled, not trained, not verified.** Derived by the assistant from the `rules.yml` text of R10 (human-annotated). It replaces the earlier flag "R10 is ambiguous": the text is mostly determinate and every field it needs already exists in `record_schema.json`. What is missing is the rule language: an OR trigger and a multi-branch outcome (FLAGS.md F-10). Extending it touches the oracle, prompts, validator, sampler, tests and dataset, so it needs your approval first.

## Inputs (all already in `record_schema.json`)
`O` = `semester_record.overall_attendance_percentage_last_working_day`; `C` = `course_record.course_attendance_percentage_last_working_day`; `F` = `semester_record.attendance_fine_paid_before_last_working_day`; medical: `course_record.medical_case.{claimed, certificate_from_hospital, days_after_return_to_college}`.

## Decision table (first matching row wins)
| # | Condition | Verdict | Source sentence in R10 |
|---|---|---|---|
| 1 | any input needed by the rows below is NULL | `INSUFFICIENT_RECORD` | kit rule |
| 2 | `O >= 85` and `C >= 75` (no shortage) | `NOT_APPLICABLE` | "An ESE attendance shortage (overall below 85%, or any course below 75%)" |
| 3 | medical `claimed` and `certificate_from_hospital` and `days_after_return_to_college <= 10` | `NOT_ELIGIBLE` (valid medical: treated as failed, takes the ESE as a supplementary, counts as a chance; also when `O < 75`) | "A validly submitted medical case is treated as failed ... This also holds when overall attendance is below 75%." |
| 4 | `O < 75` (non-medical, or medical with a late or non-hospital certificate) | `NOT_ELIGIBLE` (recorded as a backlog, counts as a chance) | "Non-medical overall attendance below 75%: ... not eligible ... recorded as a backlog"; "Late certificate ... backlog that counts as a chance" |
| 5 | `O >= 75` and shortage exists and `F` is true | `ELIGIBLE` (cleared by the fine of 10000; if the exam is written after a late certificate it also counts as a chance) | "can be cleared by one total fine of 10000 ... provided overall attendance is at least 75%" |
| 6 | `O >= 75` and shortage exists and `F` is false | `NOT_ELIGIBLE` (pay the fine before the last academic working day, non-refundable) | "The fine must be paid before the last academic working day." |

Row 4 does not apply to a per-course-only shortage: with `O >= 75` the fine route (rows 5-6) applies ("this does not apply to the per-course case").

## Worked examples (hand-derived)
| O | C | medical | F | expected |
|---|---|---|---|---|
| 90 | 80 | no | any | `NOT_APPLICABLE` (row 2) |
| 80 | 80 | no | true | `ELIGIBLE` (row 5, overall shortage cleared by fine) |
| 80 | 80 | no | false | `NOT_ELIGIBLE` (row 6) |
| 90 | 70 | no | true | `ELIGIBLE` (row 5, per-course shortage, fine paid) |
| 74 | 80 | no | true | `NOT_ELIGIBLE` (row 4, fine cannot help below 75) |
| 80 | 70 | valid (hospital, 5 days) | true | `NOT_ELIGIBLE` (row 3, medical is treated as failed even with the fine) |
| 80 | 70 | certificate after 12 days | true | `ELIGIBLE` (row 5, late certificate is not medical; fine allowed) |
| 80 | 70 | claimed, certificate not from hospital | false | `NOT_ELIGIBLE` (row 6) |

## Questions only you can answer
1. **Row 3 vs row 5:** with a valid medical certificate and `O >= 75`, may the student choose to pay the fine instead of taking the supplementary? The text says the case "is treated as failed", so the draft says no.
2. **Which fine flag:** the schema has both `attendance_fine_paid` and `attendance_fine_paid_before_last_working_day`. The draft uses the second.
3. **Per-course shortage and the course asked about:** the draft evaluates `C` for the course in the question only.
4. **Chances (R35):** rows 3-5 say "counts as a chance" but nothing here updates `attempts_used_including_first_per_course`. The draft only reports the verdict.
5. **R08/R09 vs R10:** today R08/R09 fail with `NOT_ELIGIBLE` and point to R10. After R10 is compiled the ESE topic should treat a shortage cleared by R10 as eligible. That changes the topic combination: confirm.
