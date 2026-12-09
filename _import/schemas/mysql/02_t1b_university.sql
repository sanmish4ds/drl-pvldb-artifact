-- =====================================================================
-- T1-B : UNIVERSITY  (Tier 1 - 10 tables)  [mysql]
-- Loaded into the university database.
-- Academic records: departments/programs -> courses -> sections -> enrollments.
-- =====================================================================

CREATE TABLE departments (
    department_id   BIGINT        NOT NULL AUTO_INCREMENT,
    dept_code       VARCHAR(10)   NOT NULL,
    dept_name       VARCHAR(100)  NOT NULL,
    building        VARCHAR(60),
    CONSTRAINT pk_departments PRIMARY KEY (department_id),
    CONSTRAINT uq_departments_code UNIQUE (dept_code)
) ENGINE=InnoDB;

CREATE TABLE programs (
    program_id      BIGINT        NOT NULL AUTO_INCREMENT,
    program_name    VARCHAR(120)  NOT NULL,
    department_id   BIGINT        NOT NULL,
    degree_level    VARCHAR(20)   NOT NULL,
    CONSTRAINT pk_programs PRIMARY KEY (program_id),
    CONSTRAINT fk_programs_dept FOREIGN KEY (department_id)
        REFERENCES departments (department_id),
    CONSTRAINT ck_programs_level CHECK (degree_level IN ('CERT','BACHELOR','MASTER','PHD'))
) ENGINE=InnoDB;

CREATE TABLE instructors (
    instructor_id   BIGINT        NOT NULL AUTO_INCREMENT,
    first_name      VARCHAR(60)   NOT NULL,
    last_name       VARCHAR(60)   NOT NULL,
    email           VARCHAR(150),
    department_id   BIGINT        NOT NULL,
    title           VARCHAR(40),
    hire_date       DATE,
    CONSTRAINT pk_instructors PRIMARY KEY (instructor_id),
    CONSTRAINT uq_instructors_email UNIQUE (email),
    CONSTRAINT fk_instructors_dept FOREIGN KEY (department_id)
        REFERENCES departments (department_id)
) ENGINE=InnoDB;

CREATE TABLE students (
    student_id      BIGINT        NOT NULL AUTO_INCREMENT,
    student_number  VARCHAR(20)   NOT NULL,
    first_name      VARCHAR(60)   NOT NULL,
    last_name       VARCHAR(60)   NOT NULL,
    email           VARCHAR(150),
    program_id      BIGINT,
    gpa             DECIMAL(3,2),
    enrollment_date DATE          DEFAULT (CURDATE()) NOT NULL,
    status          VARCHAR(20)   DEFAULT 'ACTIVE' NOT NULL,
    CONSTRAINT pk_students PRIMARY KEY (student_id),
    CONSTRAINT uq_students_number UNIQUE (student_number),
    CONSTRAINT fk_students_program FOREIGN KEY (program_id)
        REFERENCES programs (program_id),
    CONSTRAINT ck_students_status CHECK (status IN ('ACTIVE','GRADUATED','WITHDRAWN','LEAVE'))
) ENGINE=InnoDB;

CREATE TABLE terms (
    term_id         BIGINT        NOT NULL AUTO_INCREMENT,
    term_name       VARCHAR(40)   NOT NULL,
    start_date      DATE          NOT NULL,
    end_date        DATE          NOT NULL,
    CONSTRAINT pk_terms PRIMARY KEY (term_id),
    CONSTRAINT uq_terms_name UNIQUE (term_name),
    CONSTRAINT ck_terms_dates CHECK (end_date > start_date)
) ENGINE=InnoDB;

CREATE TABLE classrooms (
    classroom_id    BIGINT        NOT NULL AUTO_INCREMENT,
    building        VARCHAR(60)   NOT NULL,
    room_number     VARCHAR(20)   NOT NULL,
    capacity        INT           DEFAULT 0 NOT NULL,
    CONSTRAINT pk_classrooms PRIMARY KEY (classroom_id),
    CONSTRAINT uq_classrooms UNIQUE (building, room_number)
) ENGINE=InnoDB;

CREATE TABLE courses (
    course_id       BIGINT        NOT NULL AUTO_INCREMENT,
    course_code     VARCHAR(15)   NOT NULL,
    title           VARCHAR(150)  NOT NULL,
    department_id   BIGINT        NOT NULL,
    credits         DECIMAL(3,1)  DEFAULT 3 NOT NULL,
    CONSTRAINT pk_courses PRIMARY KEY (course_id),
    CONSTRAINT uq_courses_code UNIQUE (course_code),
    CONSTRAINT fk_courses_dept FOREIGN KEY (department_id)
        REFERENCES departments (department_id),
    CONSTRAINT ck_courses_credits CHECK (credits > 0)
) ENGINE=InnoDB;

CREATE TABLE course_prerequisites (
    course_id        BIGINT       NOT NULL,
    prereq_course_id BIGINT       NOT NULL,
    CONSTRAINT pk_course_prereq PRIMARY KEY (course_id, prereq_course_id),
    CONSTRAINT fk_prereq_course FOREIGN KEY (course_id)
        REFERENCES courses (course_id),
    CONSTRAINT fk_prereq_req FOREIGN KEY (prereq_course_id)
        REFERENCES courses (course_id),
    CONSTRAINT ck_prereq_self CHECK (course_id <> prereq_course_id)
) ENGINE=InnoDB;

CREATE TABLE sections (
    section_id      BIGINT        NOT NULL AUTO_INCREMENT,
    course_id       BIGINT        NOT NULL,
    term_id         BIGINT        NOT NULL,
    instructor_id   BIGINT,
    classroom_id    BIGINT,
    section_no      VARCHAR(10)   NOT NULL,
    capacity        INT           DEFAULT 30 NOT NULL,
    CONSTRAINT pk_sections PRIMARY KEY (section_id),
    CONSTRAINT uq_sections UNIQUE (course_id, term_id, section_no),
    CONSTRAINT fk_sections_course FOREIGN KEY (course_id)
        REFERENCES courses (course_id),
    CONSTRAINT fk_sections_term FOREIGN KEY (term_id)
        REFERENCES terms (term_id),
    CONSTRAINT fk_sections_instructor FOREIGN KEY (instructor_id)
        REFERENCES instructors (instructor_id),
    CONSTRAINT fk_sections_room FOREIGN KEY (classroom_id)
        REFERENCES classrooms (classroom_id)
) ENGINE=InnoDB;

CREATE TABLE enrollments (
    enrollment_id   BIGINT        NOT NULL AUTO_INCREMENT,
    section_id      BIGINT        NOT NULL,
    student_id      BIGINT        NOT NULL,
    enrolled_on     DATE          DEFAULT (CURDATE()) NOT NULL,
    grade           VARCHAR(3),
    status          VARCHAR(20)   DEFAULT 'ENROLLED' NOT NULL,
    CONSTRAINT pk_enrollments PRIMARY KEY (enrollment_id),
    CONSTRAINT uq_enrollments UNIQUE (section_id, student_id),
    CONSTRAINT fk_enroll_section FOREIGN KEY (section_id)
        REFERENCES sections (section_id),
    CONSTRAINT fk_enroll_student FOREIGN KEY (student_id)
        REFERENCES students (student_id),
    CONSTRAINT ck_enroll_status CHECK (status IN ('ENROLLED','DROPPED','COMPLETED'))
) ENGINE=InnoDB;

CREATE INDEX ix_sections_course ON sections (course_id);
CREATE INDEX ix_enroll_student ON enrollments (student_id);
CREATE INDEX ix_courses_dept ON courses (department_id);
