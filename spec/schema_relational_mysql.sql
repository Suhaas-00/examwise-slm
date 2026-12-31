-- E1.2: MySQL 8.0+ relational schema for university eligibility store (DECISION D-3: MySQL)

CREATE TABLE IF NOT EXISTS data_source (
  source_id      VARCHAR(128) PRIMARY KEY,
  kind           VARCHAR(32) NOT NULL CHECK (kind IN ('OFFICIAL','SYNTHETIC_DEMO')),
  description    TEXT NOT NULL,
  loader         VARCHAR(255) NOT NULL,
  loaded_at      VARCHAR(64) NOT NULL,
  content_sha256 CHAR(64)
);

CREATE TABLE IF NOT EXISTS student (
  student_id              VARCHAR(64) PRIMARY KEY,
  record_kind             VARCHAR(32) NOT NULL CHECK (record_kind IN ('OFFICIAL','SYNTHETIC_DEMO')),
  source_id               VARCHAR(128) NOT NULL REFERENCES data_source(source_id),
  programme_level         VARCHAR(8) CHECK (programme_level IN ('UG','PG') OR programme_level IS NULL),
  programme_name          VARCHAR(128),
  batch_year              INT CHECK (batch_year BETWEEN 1990 AND 2100 OR batch_year IS NULL),
  years_since_enrollment  DOUBLE CHECK (years_since_enrollment >= 0 OR years_since_enrollment IS NULL),
  is_final_year           TINYINT(1) CHECK (is_final_year IN (0, 1) OR is_final_year IS NULL),
  current_year_of_study   INT CHECK (current_year_of_study >= 1 OR current_year_of_study IS NULL),
  as_of                   VARCHAR(64) NOT NULL,
  CHECK ((record_kind = 'SYNTHETIC_DEMO') = (student_id LIKE 'SYN-%' OR student_id REGEXP '^S9[0-9]{3}$'))
);

CREATE TABLE IF NOT EXISTS course (
  course_id   VARCHAR(64) PRIMARY KEY,
  name        VARCHAR(255) NOT NULL,
  course_type VARCHAR(32) CHECK (course_type IN ('theory','practical','theory_and_practical') OR course_type IS NULL)
);

CREATE TABLE IF NOT EXISTS semester_record (
  student_id VARCHAR(64) NOT NULL REFERENCES student(student_id),
  semester   VARCHAR(32) NOT NULL,
  overall_attendance_pct DOUBLE CHECK (overall_attendance_pct BETWEEN 0 AND 100 OR overall_attendance_pct IS NULL),
  attendance_fine_paid_before_last_working_day TINYINT(1),
  dues_fees TINYINT(1), dues_library TINYINT(1), dues_hostel TINYINT(1), dues_fines TINYINT(1),
  dues_exam_fees TINYINT(1), dues_transport TINYINT(1), dues_lab TINYINT(1),
  dress_code_compliance TINYINT(1),
  ese_hall_ticket_cleared_by_exam_office TINYINT(1),
  semester_aggregate_pct DOUBLE CHECK (semester_aggregate_pct BETWEEN 0 AND 100 OR semester_aggregate_pct IS NULL),
  year1_backlog_count INT CHECK (year1_backlog_count >= 0 OR year1_backlog_count IS NULL),
  year1_and_year2_backlog_count INT CHECK (year1_and_year2_backlog_count >= 0 OR year1_and_year2_backlog_count IS NULL),
  as_of VARCHAR(64) NOT NULL,
  PRIMARY KEY (student_id, semester)
);

CREATE TABLE IF NOT EXISTS course_record (
  student_id VARCHAR(64) NOT NULL,
  semester VARCHAR(32) NOT NULL,
  course_id VARCHAR(64) NOT NULL REFERENCES course(course_id),
  course_attendance_pct DOUBLE CHECK (course_attendance_pct BETWEEN 0 AND 100 OR course_attendance_pct IS NULL),
  mse_hall_ticket_held TINYINT(1),
  repeat_mse_attempts_used INT CHECK (repeat_mse_attempts_used >= 0 OR repeat_mse_attempts_used IS NULL),
  repeat_mse_fee_paid TINYINT(1),
  deputation_with_prior_information TINYINT(1),
  cia_pct DOUBLE CHECK (cia_pct BETWEEN 0 AND 100 OR cia_pct IS NULL),
  practical_component_pct DOUBLE CHECK (practical_component_pct BETWEEN 0 AND 100 OR practical_component_pct IS NULL),
  practical_ese_pct DOUBLE CHECK (practical_ese_pct BETWEEN 0 AND 100 OR practical_ese_pct IS NULL),
  ese_pct DOUBLE CHECK (ese_pct BETWEEN 0 AND 100 OR ese_pct IS NULL),
  course_aggregate_pct DOUBLE CHECK (course_aggregate_pct BETWEEN 0 AND 100 OR course_aggregate_pct IS NULL),
  attempts_used_including_first INT CHECK (attempts_used_including_first >= 0 OR attempts_used_including_first IS NULL),
  medical_claimed TINYINT(1),
  medical_certificate_from_hospital TINYINT(1),
  medical_days_after_return INT CHECK (medical_days_after_return >= 0 OR medical_days_after_return IS NULL),
  as_of VARCHAR(64) NOT NULL,
  FOREIGN KEY (student_id, semester) REFERENCES semester_record(student_id, semester),
  PRIMARY KEY (student_id, semester, course_id)
);

CREATE TABLE IF NOT EXISTS cia_component (
  student_id VARCHAR(64) NOT NULL,
  semester VARCHAR(32) NOT NULL,
  course_id VARCHAR(64) NOT NULL,
  component_no INT NOT NULL,
  pct DOUBLE CHECK (pct BETWEEN 0 AND 100 OR pct IS NULL),
  FOREIGN KEY (student_id, semester, course_id) REFERENCES course_record(student_id, semester, course_id),
  PRIMARY KEY (student_id, semester, course_id, component_no)
);

CREATE TABLE IF NOT EXISTS rule_field_value (
  student_id VARCHAR(64) NOT NULL REFERENCES student(student_id),
  semester   VARCHAR(32) NOT NULL,
  path       VARCHAR(255) NOT NULL,
  value      TEXT NOT NULL,
  as_of      VARCHAR(64) NOT NULL,
  PRIMARY KEY (student_id, semester, path)
);
