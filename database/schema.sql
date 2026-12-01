-- =====================================================================
-- PaperZero :: schema.sql
-- Normalized relational schema (3NF/BCNF, see docs/normalization.md).
-- Run as superuser; every object is created as paperzero_owner.
-- =====================================================================
SET ROLE paperzero_owner;
SET search_path = public;

-- ---------------------------------------------------------------------
-- Clock helper: in production always clock_timestamp(). A trusted seeding session
-- (session_user = paperzero_owner) may set paperzero.seed_clock to back-date synthetic data.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION pz_now() RETURNS timestamptz LANGUAGE plpgsql VOLATILE AS $$
DECLARE v text;
BEGIN
  v := current_setting('paperzero.seed_clock', true);
  IF v IS NOT NULL AND v <> '' AND session_user = 'paperzero_owner' THEN
    RETURN v::timestamptz;
  END IF;
  RETURN clock_timestamp();
END $$;

CREATE OR REPLACE FUNCTION current_app_user() RETURNS bigint LANGUAGE sql STABLE AS $$
  SELECT nullif(current_setting('paperzero.user_id', true), '')::bigint $$;

-- =====================================================================
-- A. IDENTITY AND ACCESS MANAGEMENT
-- =====================================================================
CREATE TABLE institutions (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code        text NOT NULL UNIQUE,
  name        text NOT NULL UNIQUE,
  city        text NOT NULL
);

CREATE TABLE roles (
  id          smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code        text NOT NULL UNIQUE
              CHECK (code IN ('ADMIN','EXAM_AUTHORITY','SETTER','REVIEWER','AUDITOR','RELEASE_AUTHORITY')),
  description text NOT NULL
);

CREATE TABLE users (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  username        text NOT NULL CHECK (username = lower(username) AND length(username) BETWEEN 3 AND 40),
  email           text NOT NULL CHECK (email LIKE '%_@_%'),
  full_name       text NOT NULL,
  password_hash   text NOT NULL,                       -- Argon2id; never plaintext
  institution_id  bigint NOT NULL REFERENCES institutions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  status          text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','LOCKED','DISABLED')),
  failed_attempts integer NOT NULL DEFAULT 0 CHECK (failed_attempts >= 0),
  last_login_at   timestamptz,
  created_at      timestamptz NOT NULL DEFAULT pz_now(),
  updated_at      timestamptz NOT NULL DEFAULT pz_now(),
  row_version     integer NOT NULL DEFAULT 1,           -- optimistic concurrency
  CONSTRAINT users_username_uk UNIQUE (username),
  CONSTRAINT users_email_uk UNIQUE (email)
);

CREATE TABLE user_roles (            -- M:N users <-> roles
  user_id    bigint   NOT NULL REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  role_id    smallint NOT NULL REFERENCES roles(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  granted_at timestamptz NOT NULL DEFAULT pz_now(),
  PRIMARY KEY (user_id, role_id)
);

CREATE TABLE authentication_sessions (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id            bigint NOT NULL REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  jti                text NOT NULL UNIQUE,
  ip_address         text,
  device_fingerprint text,
  location           text,
  created_at         timestamptz NOT NULL DEFAULT pz_now(),
  expires_at         timestamptz NOT NULL,
  revoked_at         timestamptz,
  CHECK (expires_at > created_at)
);

CREATE TABLE security_credentials (   -- PUBLIC key material only; private keys never stored here
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id         bigint NOT NULL REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  credential_type text NOT NULL CHECK (credential_type IN ('ED25519_SIGNING','HARDWARE_KEY','PALM_VEIN_SIM')),
  public_key      text NOT NULL,
  fingerprint     text NOT NULL UNIQUE,
  created_at      timestamptz NOT NULL DEFAULT pz_now(),
  revoked_at      timestamptz
);

CREATE TABLE system_settings (
  key         text PRIMARY KEY,
  value       jsonb NOT NULL,
  description text,
  updated_at  timestamptz NOT NULL DEFAULT pz_now()
);

-- =====================================================================
-- B. QUESTION MANAGEMENT
-- =====================================================================
CREATE TABLE subjects (
  id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code text NOT NULL UNIQUE,
  name text NOT NULL UNIQUE
);

CREATE TABLE topics (
  id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  subject_id bigint NOT NULL REFERENCES subjects(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  name       text NOT NULL,
  UNIQUE (subject_id, name),
  UNIQUE (id, subject_id)            -- target of composite FK: topic must belong to the subject
);

CREATE TABLE question_state_transitions (   -- the lifecycle state machine as data
  from_state text NOT NULL,
  to_state   text NOT NULL,
  PRIMARY KEY (from_state, to_state)
);

CREATE TABLE questions (
  id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  public_id           uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE,   -- cryptographic-style unique identity
  subject_id          bigint NOT NULL,
  topic_id            bigint NOT NULL,
  creator_id          bigint NOT NULL REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  status              text NOT NULL DEFAULT 'DRAFT' CHECK (status IN
                        ('DRAFT','SUBMITTED','IDENTITY_VERIFIED','TECHNICAL_REVIEW','SUBJECT_REVIEW',
                         'DIFFICULTY_REVIEW','APPROVED','AVAILABLE_FOR_EXAMINATION',
                         'REJECTED','REVISION_REQUIRED','QUARANTINED','ARCHIVED')),
  current_version_no  integer NOT NULL DEFAULT 1 CHECK (current_version_no >= 1),
  exposure_score      numeric(5,2) NOT NULL DEFAULT 0 CHECK (exposure_score BETWEEN 0 AND 100),
  exposure_level      text NOT NULL DEFAULT 'LOW' CHECK (exposure_level IN ('LOW','MEDIUM','HIGH','CRITICAL')),
  quality_score       numeric(5,2) CHECK (quality_score BETWEEN 0 AND 100),
  is_canary           boolean NOT NULL DEFAULT false,   -- honeypot decoy (see canary_tokens)
  created_at          timestamptz NOT NULL DEFAULT pz_now(),
  updated_at          timestamptz NOT NULL DEFAULT pz_now(),
  row_version         integer NOT NULL DEFAULT 1,
  FOREIGN KEY (topic_id, subject_id) REFERENCES topics(id, subject_id) ON UPDATE CASCADE ON DELETE RESTRICT,
  FOREIGN KEY (subject_id) REFERENCES subjects(id) ON UPDATE CASCADE ON DELETE RESTRICT
);

CREATE TABLE question_versions (        -- immutable history; one row per version
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  question_id    bigint NOT NULL REFERENCES questions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  version_no     integer NOT NULL CHECK (version_no >= 1),
  question_text  text NOT NULL CHECK (length(btrim(question_text)) >= 10),
  question_type  text NOT NULL DEFAULT 'MCQ_SINGLE' CHECK (question_type IN ('MCQ_SINGLE','TRUE_FALSE')),
  difficulty     text NOT NULL CHECK (difficulty IN ('EASY','MEDIUM','HARD')),
  marks          numeric(5,2) NOT NULL CHECK (marks > 0),
  negative_marks numeric(5,2) NOT NULL DEFAULT 0 CHECK (negative_marks >= 0),
  language       text NOT NULL DEFAULT 'en' CHECK (language ~ '^[a-z]{2,3}(-[A-Z]{2})?$'),
  content_hash   char(64) NOT NULL,       -- SHA-256 over canonical content + answer-key commitment
  signature      text,                    -- Ed25519 signature (by creator) over content_hash
  change_note    text,
  created_by     bigint NOT NULL REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  created_at     timestamptz NOT NULL DEFAULT pz_now(),
  UNIQUE (question_id, version_no),
  CHECK (negative_marks <= marks)
);

CREATE TABLE question_options (          -- options live in their own relation (no fixed arity)
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  version_id  bigint NOT NULL REFERENCES question_versions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  label       text NOT NULL CHECK (label ~ '^[A-Z]$'),
  option_text text NOT NULL CHECK (length(btrim(option_text)) >= 1),
  position    smallint NOT NULL CHECK (position >= 1),
  UNIQUE (version_id, label),
  UNIQUE (version_id, position)
);

CREATE TABLE question_answer_keys (      -- PROTECTED: ciphertext only; no role except the system service reads it
  version_id  bigint PRIMARY KEY REFERENCES question_versions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  ciphertext  text NOT NULL,             -- Fernet token (AES-128-CBC + HMAC); key held by application tier
  created_at  timestamptz NOT NULL DEFAULT pz_now()
);

CREATE TABLE question_tags (
  question_id bigint NOT NULL REFERENCES questions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  tag         text NOT NULL CHECK (tag = lower(tag) AND length(tag) BETWEEN 2 AND 40),
  PRIMARY KEY (question_id, tag)
);

CREATE TABLE question_approvals (        -- one row per cleared review stage of a version
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  question_id  bigint NOT NULL REFERENCES questions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  version_id   bigint NOT NULL REFERENCES question_versions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  stage        text NOT NULL CHECK (stage IN ('TECHNICAL_REVIEW','SUBJECT_REVIEW','DIFFICULTY_REVIEW')),
  approved_by  bigint NOT NULL REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  signature    text,
  created_at   timestamptz NOT NULL DEFAULT pz_now(),
  UNIQUE (version_id, stage)             -- no double approval of the same stage
);

CREATE TABLE question_ai_findings (      -- advisory output of AI services (never authoritative)
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  version_id  bigint NOT NULL REFERENCES question_versions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  service     text NOT NULL CHECK (service IN ('SOLVER','AMBIGUITY','SIMILARITY','QUALITY','EXPOSURE_ASSISTANT')),
  verdict     text NOT NULL CHECK (verdict IN ('OK','FLAG','ABSTAIN')),
  detail      jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at  timestamptz NOT NULL DEFAULT pz_now()
);

-- =====================================================================
-- C. REVIEW MANAGEMENT
-- =====================================================================
CREATE TABLE randomization_records (
  id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  purpose            text NOT NULL CHECK (purpose IN ('REVIEWER_ASSIGNMENT','FINAL_PAPER_SELECTION','TEST')),
  entity_type        text NOT NULL,
  entity_id          bigint,
  method             text NOT NULL,
  commitments        jsonb NOT NULL,          -- {party: sha256(secret)}
  combined_seed_hash char(64) NOT NULL,       -- sha256(seed)
  sealed_seed        text NOT NULL,           -- Fernet-encrypted seed: never returned by ordinary APIs
  candidates         jsonb NOT NULL,          -- ordered input list that was sampled from
  result             jsonb NOT NULL,
  proof              jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_by         bigint REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  created_at         timestamptz NOT NULL DEFAULT pz_now()
);

CREATE TABLE review_cycles (
  id                          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  question_id                 bigint NOT NULL REFERENCES questions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  version_id                  bigint NOT NULL UNIQUE REFERENCES question_versions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  status                      text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','COMPLETED','CANCELLED','REJECTED')),
  required_approvals_per_stage integer NOT NULL DEFAULT 1 CHECK (required_approvals_per_stage BETWEEN 1 AND 5),
  opened_by                   bigint REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  opened_at                   timestamptz NOT NULL DEFAULT pz_now(),
  closed_at                   timestamptz
);

CREATE TABLE review_assignments (
  id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  cycle_id            bigint NOT NULL REFERENCES review_cycles(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  stage               text NOT NULL CHECK (stage IN ('TECHNICAL_REVIEW','SUBJECT_REVIEW','DIFFICULTY_REVIEW')),
  reviewer_id         bigint NOT NULL REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  status              text NOT NULL DEFAULT 'ASSIGNED' CHECK (status IN ('ASSIGNED','COMPLETED','REASSIGNED','CANCELLED')),
  assigned_by         bigint REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  assigned_at         timestamptz NOT NULL DEFAULT pz_now(),
  due_at              timestamptz,
  randomization_id    bigint REFERENCES randomization_records(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  reassignment_reason text,
  UNIQUE (cycle_id, reviewer_id)         -- a reviewer sees a given question version at most once => no duplicate assignments
);

CREATE TABLE review_records (
  id                     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  assignment_id          bigint NOT NULL UNIQUE REFERENCES review_assignments(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  decision               text NOT NULL CHECK (decision IN ('APPROVE','REJECT','REQUEST_CHANGES')),
  comments               text,            -- confidential: visible only to the author + auditors
  rejection_reason       text,
  technical_observations text,
  signature              text,
  submitted_at           timestamptz NOT NULL DEFAULT pz_now(),
  CHECK (decision <> 'REJECT' OR (rejection_reason IS NOT NULL AND length(btrim(rejection_reason)) > 0))
);

CREATE TABLE reviewer_relationships (
  id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_a            bigint NOT NULL REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  user_b            bigint NOT NULL REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  relationship_type text NOT NULL CHECK (relationship_type IN ('CO_AUTHOR','SAME_LAB','FAMILY','DECLARED_CONFLICT')),
  created_at        timestamptz NOT NULL DEFAULT pz_now(),
  CHECK (user_a < user_b),               -- canonical ordering => no mirrored duplicates
  UNIQUE (user_a, user_b, relationship_type)
);

CREATE TABLE workflow_events (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  entity_type text NOT NULL,
  entity_id   bigint NOT NULL,
  from_state  text,
  to_state    text NOT NULL,
  actor_id    bigint REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  note        text,
  created_at  timestamptz NOT NULL DEFAULT pz_now()
);

-- =====================================================================
-- D. SECURITY AND AUDIT
-- =====================================================================
CREATE SEQUENCE audit_logs_id_seq;
CREATE TABLE audit_logs (                -- append-only, hash-chained (see triggers.sql)
  id          bigint PRIMARY KEY,        -- assigned inside the BEFORE INSERT trigger under an advisory lock
  event_uuid  uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE,
  user_id     bigint REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  event_type  text NOT NULL,
  entity_type text,
  entity_id   text,
  severity    text NOT NULL DEFAULT 'INFO' CHECK (severity IN ('INFO','NOTICE','WARNING','ALERT','CRITICAL')),
  metadata    jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at  timestamptz NOT NULL DEFAULT pz_now(),
  prev_hash   char(64) NOT NULL,
  event_hash  char(64) NOT NULL UNIQUE
);

CREATE TABLE merkle_roots (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  first_audit_id bigint NOT NULL,
  last_audit_id  bigint NOT NULL,
  leaf_count     integer NOT NULL CHECK (leaf_count > 0),
  root_hash      char(64) NOT NULL,
  algorithm      text NOT NULL DEFAULT 'SHA256-binary-merkle-dup-last',
  created_at     timestamptz NOT NULL DEFAULT pz_now(),
  CHECK (last_audit_id >= first_audit_id),
  UNIQUE (first_audit_id, last_audit_id)
);

CREATE TABLE ledger_blocks (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  block_no        integer NOT NULL UNIQUE CHECK (block_no >= 1),
  merkle_root_id  bigint NOT NULL UNIQUE REFERENCES merkle_roots(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  prev_block_hash char(64) NOT NULL,
  block_hash      char(64) NOT NULL UNIQUE,
  created_at      timestamptz NOT NULL DEFAULT pz_now()
);

CREATE TABLE question_access_logs (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  question_id bigint NOT NULL REFERENCES questions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  version_id  bigint REFERENCES question_versions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  user_id     bigint NOT NULL REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  access_type text NOT NULL CHECK (access_type IN ('VIEW_CONTENT','VIEW_METADATA','VIEW_ANSWER','EXPORT_ATTEMPT')),
  in_scope    boolean NOT NULL DEFAULT true,   -- decided by BEFORE INSERT trigger, not by the caller
  session_id  uuid REFERENCES authentication_sessions(id) ON UPDATE CASCADE ON DELETE SET NULL,
  ip_address  text,
  duration_ms integer CHECK (duration_ms >= 0),
  accessed_at timestamptz NOT NULL DEFAULT pz_now()
);

CREATE TABLE security_alerts (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  alert_type  text NOT NULL,
  severity    text NOT NULL CHECK (severity IN ('LOW','MEDIUM','HIGH','CRITICAL')),
  user_id     bigint REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  question_id bigint REFERENCES questions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  risk_score  numeric(5,2) CHECK (risk_score BETWEEN 0 AND 100),
  description text NOT NULL,
  evidence    jsonb NOT NULL DEFAULT '{}'::jsonb,
  status      text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','ACKNOWLEDGED','RESOLVED','FALSE_POSITIVE')),
  created_at  timestamptz NOT NULL DEFAULT pz_now(),
  resolved_by bigint REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  resolved_at timestamptz
);

CREATE TABLE canary_tokens (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  token         text NOT NULL UNIQUE,
  token_type    text NOT NULL CHECK (token_type IN ('WATERMARK','HONEYPOT')),
  version_id    bigint REFERENCES question_versions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  question_id   bigint REFERENCES questions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  issued_to     bigint REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  issued_at     timestamptz NOT NULL DEFAULT pz_now(),
  triggered_at  timestamptz,
  trigger_context jsonb
);

CREATE TABLE exposure_history (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  question_id bigint NOT NULL REFERENCES questions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  score       numeric(5,2) NOT NULL CHECK (score BETWEEN 0 AND 100),
  level       text NOT NULL CHECK (level IN ('LOW','MEDIUM','HIGH','CRITICAL')),
  components  jsonb NOT NULL,
  computed_at timestamptz NOT NULL DEFAULT pz_now()
);

CREATE TABLE insider_risk_scores (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id     bigint NOT NULL REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  score       numeric(5,2) NOT NULL CHECK (score BETWEEN 0 AND 100),
  level       text NOT NULL CHECK (level IN ('LOW','MEDIUM','HIGH','CRITICAL')),
  factors     jsonb NOT NULL,
  computed_at timestamptz NOT NULL DEFAULT pz_now()
);

CREATE TABLE matview_refresh_log (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  view_name   text NOT NULL,
  refreshed_at timestamptz NOT NULL DEFAULT pz_now(),
  duration_ms numeric(10,2)
);

-- =====================================================================
-- E. EXAMINATION MANAGEMENT
-- =====================================================================
CREATE TABLE exam_centres (
  id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code     text NOT NULL UNIQUE,
  name     text NOT NULL,
  city     text NOT NULL,
  capacity integer NOT NULL CHECK (capacity > 0)
);

CREATE TABLE examinations (
  id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name               text NOT NULL UNIQUE,
  exam_date          timestamptz NOT NULL,
  duration_minutes   integer NOT NULL CHECK (duration_minutes BETWEEN 10 AND 600),
  total_marks        numeric(7,2) NOT NULL CHECK (total_marks > 0),
  num_questions      integer NOT NULL CHECK (num_questions BETWEEN 1 AND 300),
  negative_marking   boolean NOT NULL DEFAULT true,
  max_exposure_score numeric(5,2) NOT NULL DEFAULT 60 CHECK (max_exposure_score BETWEEN 0 AND 100),
  candidate_target   integer NOT NULL DEFAULT 8 CHECK (candidate_target BETWEEN 2 AND 20),
  auth_threshold     integer NOT NULL DEFAULT 3 CHECK (auth_threshold >= 1),
  auth_pool_size     integer NOT NULL DEFAULT 4 CHECK (auth_pool_size >= auth_threshold),
  release_not_before timestamptz,
  status             text NOT NULL DEFAULT 'DRAFT' CHECK (status IN
                       ('DRAFT','BLUEPRINT_READY','CANDIDATES_GENERATED','FINAL_SELECTED','AUTHORIZED','RELEASED','CANCELLED')),
  selected_paper_id  bigint,             -- FK added below (circular reference)
  created_by         bigint NOT NULL REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  created_at         timestamptz NOT NULL DEFAULT pz_now(),
  released_at        timestamptz,
  row_version        integer NOT NULL DEFAULT 1
);

CREATE TABLE exam_blueprints (            -- one row per rule; dimension chosen by rule_type
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  examination_id bigint NOT NULL REFERENCES examinations(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  rule_type      text NOT NULL CHECK (rule_type IN ('SUBJECT','TOPIC','DIFFICULTY')),
  subject_id     bigint REFERENCES subjects(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  topic_id       bigint REFERENCES topics(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  difficulty     text CHECK (difficulty IN ('EASY','MEDIUM','HARD')),
  required_count integer NOT NULL CHECK (required_count >= 1),   -- exact for SUBJECT/DIFFICULTY, minimum for TOPIC
  CHECK ((rule_type='SUBJECT'    AND subject_id IS NOT NULL AND topic_id IS NULL AND difficulty IS NULL) OR
         (rule_type='TOPIC'      AND topic_id   IS NOT NULL AND subject_id IS NULL AND difficulty IS NULL) OR
         (rule_type='DIFFICULTY' AND difficulty IS NOT NULL AND subject_id IS NULL AND topic_id IS NULL))
);
CREATE UNIQUE INDEX exam_blueprints_rule_uk ON exam_blueprints
  (examination_id, rule_type, coalesce(subject_id,0), coalesce(topic_id,0), coalesce(difficulty,''));

CREATE TABLE candidate_papers (
  id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  examination_id     bigint NOT NULL REFERENCES examinations(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  candidate_no       integer NOT NULL CHECK (candidate_no >= 1),
  algorithm_version  text NOT NULL,
  validation_status  text NOT NULL DEFAULT 'PENDING' CHECK (validation_status IN ('PENDING','VALID','INVALID','FLAGGED')),
  integrity_hash     char(64) NOT NULL,
  is_final           boolean NOT NULL DEFAULT false,
  created_by         bigint REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  created_at         timestamptz NOT NULL DEFAULT pz_now(),
  UNIQUE (examination_id, candidate_no),
  UNIQUE (id, examination_id)
);
CREATE UNIQUE INDEX candidate_papers_one_final ON candidate_papers (examination_id) WHERE is_final;

ALTER TABLE examinations ADD CONSTRAINT examinations_selected_paper_fk
  FOREIGN KEY (selected_paper_id, id) REFERENCES candidate_papers(id, examination_id)
  ON UPDATE CASCADE ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;

CREATE TABLE paper_questions (
  id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  paper_id            bigint NOT NULL REFERENCES candidate_papers(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  question_version_id bigint NOT NULL REFERENCES question_versions(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  position            integer NOT NULL CHECK (position >= 1),
  UNIQUE (paper_id, question_version_id),
  UNIQUE (paper_id, position)
);

CREATE TABLE paper_validations (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  paper_id    bigint NOT NULL REFERENCES candidate_papers(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  validator   text NOT NULL CHECK (validator IN
                ('COMPOSITION','ANSWER_INTEGRITY','EXPOSURE','DUPLICATES','SIMILARITY','SOLVER','AMBIGUITY')),
  passed      boolean NOT NULL,
  details     jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at  timestamptz NOT NULL DEFAULT pz_now()
);

CREATE TABLE release_authorizations (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  examination_id  bigint NOT NULL REFERENCES examinations(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  authority_id    bigint NOT NULL REFERENCES users(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  decision        text NOT NULL CHECK (decision IN ('APPROVE','DENY')),
  signature       text NOT NULL,
  message_hash    char(64) NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT pz_now(),
  CONSTRAINT release_auth_once_per_authority UNIQUE (examination_id, authority_id)
);

CREATE TABLE release_packages (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  examination_id  bigint NOT NULL REFERENCES examinations(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  paper_id        bigint NOT NULL REFERENCES candidate_papers(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  centre_id       bigint NOT NULL REFERENCES exam_centres(id) ON UPDATE CASCADE ON DELETE RESTRICT,
  ciphertext      bytea NOT NULL,          -- AES-256-GCM; key exists only as Shamir shares in simulated custody
  nonce           bytea NOT NULL,
  package_hash    char(64) NOT NULL,       -- sha256(ciphertext)
  key_commitments jsonb NOT NULL,          -- [{authority_id, share_sha256}] -- commitments, not shares
  threshold       integer NOT NULL CHECK (threshold >= 1),
  status          text NOT NULL DEFAULT 'SEALED' CHECK (status IN ('SEALED','RELEASED')),
  created_at      timestamptz NOT NULL DEFAULT pz_now(),
  released_at     timestamptz,
  UNIQUE (examination_id, centre_id)       -- duplicate release packages impossible
);

-- Reference-style deferred index/FK helpers live in indexes.sql
