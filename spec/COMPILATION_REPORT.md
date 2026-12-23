# COMPILATION REPORT: how each clause of your rules.yml is executed

Generated from `rules.compiled.yml`. Abbreviations: `sr.` = semester_record, `cr.` = course_record, `st.` = student, `RF.` = rule_fields (NOT in record_schema.json).
Verdict meaning (from your test.json): ELIGIBLE = the clause is satisfied (eligible / passes / route available); NOT_ELIGIBLE = not satisfied or route not triggered; INSUFFICIENT_RECORD = a needed field is absent; REFER_TO_AUTHORITY = decided by an authority; NOT_APPLICABLE = added by this kit (decision D8).

| Clause | Topic(s) | Kind | Executable logic | Your cases | Extra cases | Issues |
|---|---|---|---|---|---|---|
| R01-MSE-ATT-75 | mse_eligibility | gate | check: cr.course_attendance_percentage_last_working_day >= 75 | 4 | 1 | - |
| R02-MSE-REPEAT-FEE | mse_repeat | route | trigger: cr.course_attendance_percentage_last_working_day < 75 AND check: cr.repeat_mse_fee_paid_per_course_per_attempt == true | 4 | 2 | see note |
| R04-MSE-REPEAT-LIMIT | mse_repeat | route | check: cr.repeat_mse_attempts_used <= by st.programme_level (UG: 3; PG: 1) | 2 | 4 | CONFLICTS with golden case 9 |
| R05-MSE-DEPUTATION | mse_deputation | route | check: cr.deputation_with_prior_information == true | 3 | 0 | - |
| R06-MSE-HALLTICKET | mse_eligibility | gate | check: cr.mse_hall_ticket_held == true | 3 | 0 | - |
| R07-EXAM-DRESS | mse_eligibility, ese_eligibility | gate | check: sr.dress_code_compliance == true | 3 | 0 | - |
| R08-ESE-ATT-OVERALL-85 | ese_eligibility | gate | check: sr.overall_attendance_percentage_last_working_day >= 85 | 4 | 0 | - |
| R09-ESE-ATT-PER-COURSE-75 | ese_eligibility | gate | check: cr.course_attendance_percentage_last_working_day >= 75 | 0 | 3 | no case in your test.json |
| R10-ESE-ATT-SHORTAGE-FINE | (policy answers only) | - | NOT COMPILED: multi-branch fine/medical decision table with no golden cases and ambiguous branches (FLAGS.md F-10); needs a human-written decision table | 0 | 0 | not executable |
| R11-ESE-NO-DUES | ese_eligibility | gate | check: sr.dues.fees == true AND check: sr.dues.library == true AND check: sr.dues.hostel == true AND check: sr.dues.fines == true AND check: sr.dues.exam_fees == true AND check: sr.dues.transport == true AND check: sr.dues.lab == true | 0 | 4 | no case in your test.json |
| R12-ESE-HALLTICKET | ese_eligibility | gate | check: sr.ese_hall_ticket_cleared_by_exam_office == true | 0 | 3 | no case in your test.json |
| R17-SUPP-ATT | (policy answers only) | - | NOT COMPILED: meta-rule that points at R08/R09/R10; field attendance_rules_met is derived and not in the schema | 0 | 0 | not executable |
| R19-70-30-CIA-40 | course_pass | pass | scope: st.programme_name not_in [MBA, MCA, MSc(CS), MSc(DS), MA Economics, MSc Sustainable Development, MSc Strategic Management, MSc Data Analytics, MSc Behavioural Science, Psychology, BTech, Architecture] AND check: cr.cia_percentage >= 40 | 1 | 2 | blocked: needs programme_list_70_30 |
| R20-PSY-CIA-50 | ese_eligibility | gate | scope: st.programme_level == PG AND scope: st.programme_name == Psychology AND check: every(cr.cia_percentage_each_component) >= 50 | 7 | 1 | - |
| R21-PSY-PASS-BATCH | course_pass | pass | scope: st.programme_level == PG AND scope: st.programme_name == Psychology AND check: cr.course_aggregate_percentage >= 40 if st.batch_year >= 2023 else 50 | 7 | 4 | see note |
| R22-MBA-PASS | course_pass | pass | scope: st.programme_level == PG AND scope: st.programme_name == MBA AND check: cr.cia_percentage >= 40 | 6 | 1 | - |
| R23-MCA-GROUP-PASS | course_pass | pass | scope: st.programme_level == PG AND scope: st.programme_name in [MCA, MSc(CS), MSc(DS)] AND check: cr.cia_percentage >= 40 | 18 | 1 | - |
| R24-INTERDISC-MASTERS | course_pass | pass | scope: st.programme_level == PG AND scope: st.programme_name in [MA Economics, MSc Sustainable Development, MSc Strategic Management, MSc Data Analytics, MSc Behavioural Science] AND check: cr.cia_percentage >= 40 AND check: cr.ese_percentage >= 40 | 10 | 1 | - |
| R25-BTECH-PRACTICAL-40 | btech_practical | gate | scope: st.programme_level == UG AND scope: st.programme_name == BTech AND check: cr.practical_component_percentage >= 40 | 6 | 0 | see note |
| R26-BTECH-PASS | course_pass | pass | scope: st.programme_level == UG AND scope: st.programme_name == BTech AND check: cr.course_aggregate_percentage >= 40 AND check: cr.ese_percentage >= 40 | 10 | 0 | see note |
| R27-ARCH-CIA-50 | ese_eligibility | gate | scope: st.programme_level == UG AND scope: st.programme_name == Architecture AND check: cr.cia_percentage >= 50 | 6 | 0 | - |
| R28-ARCH-PASS | course_pass | pass | scope: st.programme_level == UG AND scope: st.programme_name == Architecture AND check: cr.course_aggregate_percentage >= 45 AND check: cr.cia_percentage >= 50 AND check: cr.ese_percentage >= 40 | 14 | 1 | - |
| R29-ARCH-STUDIO-SEQ | architecture_progression | gate | scope: st.programme_name == Architecture AND check: RF.previous_major_studio_passed == true | 4 | 1 | uses rule_fields (not in schema) |
| R30-ARCH-INTERNSHIP | architecture_progression | gate | scope: st.programme_name == Architecture AND check: RF.semester_9_internship_passed == true | 4 | 0 | uses rule_fields (not in schema) |
| R31-PG-PROGRAMME-50 | programme_pass | pass | scope: st.programme_level == PG AND check: RF.programme_aggregate_percentage >= 50 | 5 | 0 | uses rule_fields (not in schema) |
| R32-PRACTICAL-ESE-MIN | practical_ese | pass | check: cr.practical_ese_percentage >= 40 | 0 | 3 | no case in your test.json |
| R33-IMPROVEMENT | improvement | route | scope: st.programme_level == PG AND scope: st.programme_name in [MBA, Psychology, MCA, MSc(CS), MSc(DS)] AND check: sr.semester_aggregate_percentage < 50 | 6 | 2 | see note |
| R34-ESE-FAIL-REPEAT-ESE-ONLY | ese_only_repeat | route | scope: st.programme_level == PG AND scope: st.programme_name in [Psychology, MA Economics, MSc Sustainable Development, MSc Strategic Management, MSc Data Analytics, MSc Behavioural Science] AND check: cr.ese_percentage < 40 | 6 | 0 | - |
| R35-SUPP-MAX-3 | course_attempts | gate | check: cr.attempts_used_including_first_per_course <= 3 | 4 | 0 | see note |
| R36-SUPP-2023-ELIG | supplementary | route | scope: st.batch_year <= 2023 AND check: RF.failed_ese_courses_count >= 1 | 5 | 1 | uses rule_fields (not in schema) |
| R37-SUPP-2024-ELIG | supplementary | route | scope: st.batch_year >= 2024 AND check: RF.failed_ese_courses_count >= 1 | 5 | 1 | uses rule_fields (not in schema) |
| R38-MAX-DURATION-7Y | supplementary | gate | check: st.years_since_enrollment <= 7 | 4 | 1 | see note |
| R39-SUPP-APPLICATION | supplementary | gate | check: RF.application_submitted_before_deadline == true | 3 | 0 | uses rule_fields (not in schema) |
| R40-SUPP-FINAL-PENULTIMATE | special_supplementary | route | check: RF.in_final_semester_with_penultimate_backlog == true | 3 | 0 | uses rule_fields (not in schema) |
| R41-SUPP-FINAL-ODD | special_supplementary | route | check: RF.final_year_odd_semester_backlog == true | 3 | 0 | uses rule_fields (not in schema) |
| R42-SUPP-FINAL-FAIL | special_supplementary | route | check: RF.failed_final_semester_courses == true | 3 | 0 | uses rule_fields (not in schema) |
| R43-MBA-SUPP | mba_supplementary | route | scope: st.programme_level == PG AND scope: st.programme_name == MBA AND check: RF.failed_trimester_number <= 4 | 6 | 0 | uses rule_fields (not in schema) |
| R44-CIA-REPEAT-PROCEDURE | (policy answers only) | - | NOT COMPILED: procedure, not a condition on the record | 0 | 0 | not executable |
| R45-CIA-REPEAT-LIMITS | cia_repeat | gate | check: RF.courses_in_cia_repeat <= 2 | 4 | 0 | uses rule_fields (not in schema) |
| R46-CIA-REPEAT-WINDOWS | (policy answers only) | - | NOT COMPILED: expected timeline only; no record field decides it | 0 | 0 | not executable |
| R50-YEAR1-TO-YEAR3 | promotion | gate | scope: st.programme_level == UG AND check: sr.year1_backlog_count == 0 | 5 | 1 | - |
| R51-YEAR2-TO-YEAR4 | promotion | gate | scope: st.programme_level == UG AND check: sr.year1_and_year2_backlog_count == 0 | 5 | 0 | - |

**38 of 42 clauses are executable; 4 are answered as policy text only.** Your test.json: 183 cases over 34 clauses. Please review this table row by row: it is what `VERIFIED by <name> on <date>` signs off.
