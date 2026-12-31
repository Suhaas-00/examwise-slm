-- E1.2: Relational schema for university eligibility store (SQLite variant of roadmap 5.4)
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS data_source (
  source_id      TEXT PRIMARY KEY,
  kind           TEXT NOT NULL CHECK (kind IN ('OFFICIAL','SYNTHETIC_DEMO')),
  description    TEXT NOT NULL,
  loader         TEXT NOT NULL,
  loaded_at      TEXT NOT NULL,
  content_sha256 TEXT
);

CREATE TABLE IF NOT EXISTS student (
  student_id              TEXT PRIMARY KEY,
  record_kind             TEXT NOT NULL CHECK (record_kind IN ('OFFICIAL','SYNTHETIC_DEMO')),
  source_id               TEXT NOT NULL REFERENCES data_source(source_id),
  programme_level         TEXT CHECK (programme_level IN ('UG','PG') OR programme_level IS NULL),
  programme_name          TEXT,
  batch_year              INTEGER CHECK (batch_year BETWEEN 1990 AND 2100 OR batch_year IS NULL),
  years_since_enrollment  REAL CHECK (years_since_enrollment >= 0 OR years_since_enrollment IS NULL),
  is_final_year           INTEGER CHECK (is_final_year IN (0, 1) OR is_final_year IS NULL),
  current_year_of_study   INTEGER CHECK (current_year_of_study >= 1 OR current_year_of_study IS NULL),
  as_of                   TEXT NOT NULL,
  -- Control C1: synthetic namespace guard (SYN-* and legacy test_extra fixtures S9xxx)
  CHECK ((record_kind = 'SYNTHETIC_DEMO') = (student_id LIKE 'SYN-%' OR student_id GLOB 'S9[0-9][0-9][0-9]'))
);

CREATE TABLE IF NOT EXISTS course (
  course_id   TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  course_type TEXT CHECK (course_type IN ('theory','practical','theory_and_practical') OR course_type IS NULL)
);

CREATE TABLE IF NOT EXISTS semester_record (
  student_id TEXT NOT NULL REFERENCES student(student_id),
  semester   TEXT NOT NULL,
  overall_attendance_pct NUMERIC CHECK (overall_attendance_pct BETWEEN 0 AND 100 OR overall_attendance_pct IS NULL),
  attendance_fine_paid_before_last_working_day INTEGER CHECK (attendance_fine_paid_before_last_working_day IN (0, 1) OR attendance_fine_paid_before_last_working_day IS NULL),
  dues_fees INTEGER CHECK (dues_fees IN (0, 1) OR dues_fees IS NULL),
  dues_library INTEGER CHECK (dues_library IN (0, 1) OR dues_library IS NULL),
  dues_hostel INTEGER CHECK (dues_hostel IN (0, 1) OR dues_hostel IS NULL),
  dues_fines INTEGER CHECK (dues_fines IN (0, 1) OR dues_fines IS NULL),
  dues_exam_fees INTEGER CHECK (dues_exam_fees IN (0, 1) OR dues_exam_fees IS NULL),
  dues_transport INTEGER CHECK (dues_transport IN (0, 1) OR dues_transport IS NULL),
  dues_lab INTEGER CHECK (dues_lab IN (0, 1) OR dues_lab IS NULL),
  dress_code_compliance INTEGER CHECK (dress_code_compliance IN (0, 1) OR dress_code_compliance IS NULL),
  ese_hall_ticket_cleared_by_exam_office INTEGER CHECK (ese_hall_ticket_cleared_by_exam_office IN (0, 1) OR ese_hall_ticket_cleared_by_exam_office IS NULL),
  semester_aggregate_pct NUMERIC CHECK (semester_aggregate_pct BETWEEN 0 AND 100 OR semester_aggregate_pct IS NULL),
  year1_backlog_count INTEGER CHECK (year1_backlog_count >= 0 OR year1_backlog_count IS NULL),
  year1_and_year2_backlog_count INTEGER CHECK (year1_and_year2_backlog_count >= 0 OR year1_and_year2_backlog_count IS NULL),
  as_of TEXT NOT NULL,
  PRIMARY KEY (student_id, semester)
);

CREATE TABLE IF NOT EXISTS course_record (
  student_id TEXT NOT NULL,
  semester TEXT NOT NULL,
  course_id TEXT NOT NULL REFERENCES course(course_id),
  course_attendance_pct NUMERIC CHECK (course_attendance_pct BETWEEN 0 AND 100 OR course_attendance_pct IS NULL),
  mse_hall_ticket_held INTEGER CHECK (mse_hall_ticket_held IN (0, 1) OR mse_hall_ticket_held IS NULL),
  repeat_mse_attempts_used INTEGER CHECK (repeat_mse_attempts_used >= 0 OR repeat_mse_attempts_used IS NULL),
  repeat_mse_fee_paid INTEGER CHECK (repeat_mse_fee_paid IN (0, 1) OR repeat_mse_fee_paid IS NULL),
  deputation_with_prior_information INTEGER CHECK (deputation_with_prior_information IN (0, 1) OR deputation_with_prior_information IS NULL),
  cia_pct NUMERIC CHECK (cia_pct BETWEEN 0 AND 100 OR cia_pct IS NULL),
  practical_component_pct NUMERIC CHECK (practical_component_pct BETWEEN 0 AND 100 OR practical_component_pct IS NULL),
  practical_ese_pct NUMERIC CHECK (practical_ese_pct BETWEEN 0 AND 100 OR practical_ese_pct IS NULL),
  ese_pct NUMERIC CHECK (ese_pct BETWEEN 0 AND 100 OR ese_pct IS NULL),
  course_aggregate_pct NUMERIC CHECK (course_aggregate_pct BETWEEN 0 AND 100 OR course_aggregate_pct IS NULL),
  attempts_used_including_first INTEGER CHECK (attempts_used_including_first >= 0 OR attempts_used_including_first IS NULL),
  medical_claimed INTEGER CHECK (medical_claimed IN (0, 1) OR medical_claimed IS NULL),
  medical_certificate_from_hospital INTEGER CHECK (medical_certificate_from_hospital IN (0, 1) OR medical_certificate_from_hospital IS NULL),
  medical_days_after_return INTEGER CHECK (medical_days_after_return >= 0 OR medical_days_after_return IS NULL),
  as_of TEXT NOT NULL,
  FOREIGN KEY (student_id, semester) REFERENCES semester_record(student_id, semester),
  PRIMARY KEY (student_id, semester, course_id)
);

CREATE TABLE IF NOT EXISTS cia_component (
  student_id TEXT NOT NULL,
  semester TEXT NOT NULL,
  course_id TEXT NOT NULL,
  component_no INTEGER NOT NULL,
  pct NUMERIC CHECK (pct BETWEEN 0 AND 100 OR pct IS NULL),
  FOREIGN KEY (student_id, semester, course_id) REFERENCES course_record(student_id, semester, course_id),
  PRIMARY KEY (student_id, semester, course_id, component_no)
);

CREATE TABLE IF NOT EXISTS rule_field_value (
  student_id TEXT NOT NULL REFERENCES student(student_id),
  semester   TEXT NOT NULL,
  path       TEXT NOT NULL,
  value      TEXT NOT NULL,
  as_of      TEXT NOT NULL,
  PRIMARY KEY (student_id, semester, path)
);
