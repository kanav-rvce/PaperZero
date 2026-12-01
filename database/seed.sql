-- =====================================================================
-- PaperZero :: seed.sql -- REFERENCE data (static, fully synthetic / fictional).
-- Bulk demo data (users, 120+ questions, reviews, logs, exams) is produced by
-- backend/app/seed.py so that hashes, signatures and the audit chain are real.
-- =====================================================================
SET ROLE paperzero_owner;
SET search_path = public;

INSERT INTO institutions (code, name, city) VALUES
 ('NIT','Northbridge Institute of Technology','Northbridge'),
 ('RUS','Riverton University of Sciences','Riverton'),
 ('EPC','Eastwood Polytechnic College','Eastwood'),
 ('LAE','Lakeshore Academy of Engineering','Lakeshore'),
 ('HIA','Hillcrest Institute of Applied Sciences','Hillcrest'),
 ('MSU','Meridian State University','Meridian');

INSERT INTO roles (code, description) VALUES
 ('ADMIN','System administrator: manages users, examinations, vault; sees metadata only'),
 ('EXAM_AUTHORITY','Examination authority: creates examinations and blueprints'),
 ('SETTER','Question setter: authors questions'),
 ('REVIEWER','Reviewer: reviews randomly assigned questions only'),
 ('AUDITOR','Auditor: read-only access to audit and security evidence'),
 ('RELEASE_AUTHORITY','Independent official: one vote in the t-of-n release authorization');

INSERT INTO subjects (code, name) VALUES
 ('MATH','Mathematics'),('PHY','Physics'),('CHEM','Chemistry'),('CS','Computer Science');

INSERT INTO topics (subject_id, name)
SELECT s.id, t.name FROM subjects s JOIN (VALUES
 ('MATH','Algebra'),('MATH','Calculus'),('MATH','Probability'),
 ('PHY','Kinematics'),('PHY','Electricity'),('PHY','Optics'),
 ('CHEM','Stoichiometry'),('CHEM','Acids and Bases'),('CHEM','Periodic Table'),
 ('CS','Data Structures'),('CS','Algorithms'),('CS','Databases')) AS t(code, name) ON t.code = s.code;

INSERT INTO exam_centres (code, name, city, capacity) VALUES
 ('C-NB01','Northbridge Central Hall','Northbridge',600),
 ('C-RV01','Riverton Science Block','Riverton',450),
 ('C-EW01','Eastwood Main Campus','Eastwood',300),
 ('C-LS01','Lakeshore Exam Complex','Lakeshore',500);

INSERT INTO system_settings (key, value, description) VALUES
 ('exposure.weights',    '{"viewers":0.25,"frequency":0.20,"unusual":0.30,"alerts":0.25}', 'Exposure score component weights (sum = 1)'),
 ('exposure.caps',       '{"viewers":6,"accesses":25,"unusual":4}', 'Raw values that map to a component score of 100'),
 ('exposure.thresholds', '{"medium":31,"high":61,"critical":81}', 'Prototype classification thresholds (not scientifically validated)'),
 ('monitoring.burst_threshold', '50', 'Distinct questions within the window that raise ACCESS_BURST'),
 ('monitoring.burst_window_minutes', '10', 'Burst window'),
 ('review.max_open_assignments', '30', 'Hard cap of open assignments per reviewer (enforced by trigger)');

INSERT INTO question_state_transitions (from_state, to_state) VALUES
 ('DRAFT','SUBMITTED'),
 ('SUBMITTED','IDENTITY_VERIFIED'),('SUBMITTED','QUARANTINED'),
 ('IDENTITY_VERIFIED','TECHNICAL_REVIEW'),('IDENTITY_VERIFIED','QUARANTINED'),
 ('TECHNICAL_REVIEW','SUBJECT_REVIEW'),('TECHNICAL_REVIEW','REJECTED'),('TECHNICAL_REVIEW','REVISION_REQUIRED'),('TECHNICAL_REVIEW','QUARANTINED'),
 ('SUBJECT_REVIEW','DIFFICULTY_REVIEW'),('SUBJECT_REVIEW','REJECTED'),('SUBJECT_REVIEW','REVISION_REQUIRED'),('SUBJECT_REVIEW','QUARANTINED'),
 ('DIFFICULTY_REVIEW','APPROVED'),('DIFFICULTY_REVIEW','REJECTED'),('DIFFICULTY_REVIEW','REVISION_REQUIRED'),('DIFFICULTY_REVIEW','QUARANTINED'),
 ('APPROVED','AVAILABLE_FOR_EXAMINATION'),('APPROVED','QUARANTINED'),('APPROVED','ARCHIVED'),
 ('AVAILABLE_FOR_EXAMINATION','QUARANTINED'),('AVAILABLE_FOR_EXAMINATION','ARCHIVED'),
 ('QUARANTINED','AVAILABLE_FOR_EXAMINATION'),('QUARANTINED','ARCHIVED'),
 ('REVISION_REQUIRED','DRAFT'),('REVISION_REQUIRED','ARCHIVED'),
 ('REJECTED','ARCHIVED'),('DRAFT','ARCHIVED');
