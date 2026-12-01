# PaperZero — Complete Project Reference

**Zero-Trust Examination Paper Generation and Secure Controlled Release**
A database-centric prototype built as a DBMS Experiential Learning project (evolved from SIH26207). All data is synthetic.

> **Core principle:** no single individual should have enough access to reconstruct the final examination paper before its authorised release.

---

## 0. How to use this document

This file is a self-contained description of the project, intended as source material for the evaluation report.

If you give it to an AI assistant, include these instructions:

1. Treat this file as the source of truth. Do not invent features, numbers, results or team details.
2. Describe simulated parts as **simulated** (see [Section 17](#17-simulations-and-limitations)).
3. The "AI" modules are deterministic local algorithms and classical ML. **No large language model is used.**
4. This is a prototype, not a production or certified examination system.
5. Team names, USNs, college, department, guide name and dates are not in this file. Ask for them.

---

## 1. Abstract

PaperZero shows how a relational database can enforce the integrity of an examination pipeline from question authoring to paper release. Questions are versioned, hashed and signed. Reviews follow a strict state machine enforced by triggers. Reviewers are assigned at random and see only what they are assigned. Every significant action is written to a hash-chained audit log sealed with Merkle roots. Candidate papers are assembled under blueprint constraints and validated by database rules and independent checks. A final paper is chosen by verifiable randomness, encrypted, and released only after a threshold of officials (for example 3 of 4) approve it. PostgreSQL is both the source of truth and the enforcement point; the web application sits around it.

## 2. Problem statement

A manual or conventional digital paper-setting process (create → review → assemble → store → distribute) is exposed to insider threats:

| Threat | Example |
|---|---|
| Over-privileged staff | An administrator can read every question and answer |
| Collusion | The same people repeatedly review each other's work |
| Silent modification | A question or key is edited after approval |
| Predictable allocation | Someone can choose or guess the reviewer or final paper |
| No traceability | Nobody can prove who saw or changed what |
| Leakage during distribution | One person holds the readable paper early |

Typical systems rely on application-level checks and fully trust whoever can access the database.

## 3. Objectives

1. Enforce business rules **inside the database**, so an application bug cannot bypass them.
2. Give each role the least privilege required, down to individual rows and columns.
3. Make history immutable and tampering detectable.
4. Make random decisions fair and verifiable afterwards.
5. Require several people to cooperate before a paper can be released.
6. Detect suspicious access behaviour and explain why it was flagged.

## 4. Technology stack

| Layer | Technology | Responsibility |
|---|---|---|
| Database | **PostgreSQL 16** (PL/pgSQL, `pgcrypto`) | Schema, constraints, triggers, stored functions, row-level security, views, audit chain, locking |
| Backend | Python, **FastAPI**, SQLAlchemy 2 (SQL-first), psycopg 3, Alembic, Pydantic | Authentication, role checks, validation, orchestration, cryptography, analysis services |
| Security libraries | Argon2id, PyJWT, `cryptography` | Password hashing, session tokens, Ed25519 signatures, Fernet, AES-256-GCM; Shamir secret sharing implemented in the project |
| Analysis | scikit-learn, NumPy, rule-based code | Paper assembly, solver, ambiguity, similarity, exposure explanation, outlier detection |
| Frontend | **React 18**, TypeScript, Vite, Tailwind CSS, TanStack Query, React Hook Form + Zod, Recharts, Framer Motion | Role-specific screens, charts, live refresh |
| Testing | pytest, Vitest, Playwright | Database, API, concurrency, end-to-end, UI |

## 5. System architecture

```mermaid
flowchart LR
  B[Browser: React] -->|HTTPS/JSON + JWT| A[FastAPI]
  A -->|one transaction per request<br/>SET LOCAL ROLE + user id| D[(PostgreSQL 16)]
  A --> S[Analysis and crypto services]
  S --> D
  A --> K[Key store files<br/>simulated hardware custody]
```

### Per-request security model (the central design idea)

1. The API logs in to PostgreSQL only as `paperzero_app`, which is `NOINHERIT` (it has no table rights by default).
2. For each request the API verifies the token and server-side session, then opens **one transaction**.
3. It executes:
   ```sql
   SET LOCAL ROLE paperzero_reviewer;                        -- role matching the user's acting capacity
   SELECT set_config('paperzero.user_id', '9', true);        -- who is acting
   ```
4. PostgreSQL grants, column privileges and row-level security now apply to **that user**.
5. Application roles have **no direct INSERT, UPDATE or DELETE on any table**. All writes go through `SECURITY DEFINER` functions that check the rules.
6. Trusted internal services (login, paper assembly, validators) run as the owner role, only after the API's role check.

### Database roles (8)

| Role | Login | Purpose |
|---|---|---|
| `paperzero_owner` | yes | Owns objects; migrations and trusted functions |
| `paperzero_app` | yes | The API's connection; switches into the roles below |
| `paperzero_admin` | no | Administrator and examination authority |
| `paperzero_setter` | no | Question setter |
| `paperzero_reviewer` | no | Reviewer |
| `paperzero_auditor` | no | Auditor (read-only oversight) |
| `paperzero_release_authority` | no | Release approval |
| `paperzero_readonly` | no | SQL demonstration panel |

## 6. User roles

| Role | Can do | Cannot do |
|---|---|---|
| **Admin** | Manage users, assign reviewers, release questions to the vault, plan exams, view security and analytics | Read question text, options or answer keys |
| **Examination authority** | Create exams and blueprints, generate candidates, trigger final selection, assign reviewers | Read question text or keys |
| **Setter** | Create, revise and submit own questions; read anonymous feedback | See other setters' questions |
| **Reviewer** | Review assigned questions during the active stage; reveal the key in technical and subject stages (audited) | See the author's identity or unassigned questions |
| **Auditor** | Inspect audit trail, alerts, access logs; verify hashes and random draws | Read question text or change workflow data |
| **Release authority** | Approve release; view the paper **after** release | See it before release; vote twice |

A user may hold two roles (`setter4`, `setter5` are Setter and Reviewer) and switches between them in the interface.

## 7. Workflow

### 7.1 Question lifecycle

```mermaid
stateDiagram-v2
  [*] --> DRAFT: setter saves
  DRAFT --> SUBMITTED: submit
  SUBMITTED --> IDENTITY_VERIFIED: hash and signature check
  IDENTITY_VERIFIED --> TECHNICAL_REVIEW: reviewers assigned
  TECHNICAL_REVIEW --> SUBJECT_REVIEW: approve
  SUBJECT_REVIEW --> DIFFICULTY_REVIEW: approve
  DIFFICULTY_REVIEW --> APPROVED: approve
  APPROVED --> AVAILABLE_FOR_EXAMINATION: exposure gate passed
  TECHNICAL_REVIEW --> REVISION_REQUIRED: request changes
  SUBJECT_REVIEW --> REVISION_REQUIRED: request changes
  DIFFICULTY_REVIEW --> REVISION_REQUIRED: request changes
  REVISION_REQUIRED --> DRAFT: new version
  TECHNICAL_REVIEW --> REJECTED: reject
  SUBJECT_REVIEW --> REJECTED: reject
  DIFFICULTY_REVIEW --> REJECTED: reject
  AVAILABLE_FOR_EXAMINATION --> QUARANTINED: critical exposure
```

(`QUARANTINED` and `ARCHIVED` are also reachable from some other states. Allowed transitions are stored as rows in `question_state_transitions` and checked by a trigger.)

| Step | Actor | What happens in the system |
|---|---|---|
| 1. Create | Setter | `create_question()` atomically stores question, version, options and encrypted answer key; computes SHA-256 content hash; stores Ed25519 signature |
| 2. Submit | Setter | `submit_question()` recomputes the hash and checks the signature exists and the creator is active, in the same transaction; a mismatch quarantines the question and raises a critical alert |
| 3. Assign | Admin / Authority | Three distinct eligible reviewers are drawn at random, one per stage; the draw is recorded with proof |
| 4. Review | Reviewers | Technical → Subject → Difficulty, strictly in order; a trigger advances the status |
| 5. Vault | Admin / Authority | `release_to_vault()` recomputes exposure: critical → quarantined, high → held, otherwise available |

**Reviewer eligibility:** has the reviewer role, active account, not the creator, different institution, no declared relationship with the creator, below the open-assignment limit (30), not already assigned to that question.

**Revision:** a version is never edited. Each change creates version *n+1*. A `row_version` column provides optimistic locking against overwriting someone else's change.

### 7.2 Examination lifecycle

`DRAFT → BLUEPRINT_READY → CANDIDATES_GENERATED → FINAL_SELECTED → AUTHORIZED → RELEASED` (or `CANCELLED`)

1. **Create exam:** question count, total marks, duration, exposure limit, threshold *t* and authority pool *n*.
2. **Blueprint:** exact counts per subject and per difficulty, minimums per topic. The database rejects inconsistent blueprints.
3. **Generate candidates:** several different papers are built from vault questions, mapped and validated in **one transaction** (all or nothing).
4. **Validate:** seven validators per paper.
5. **Select final:** one `VALID` paper is chosen by verifiable randomness.
6. **Seal:** the paper is encrypted separately for each exam centre; the key is split into shares.
7. **Authorise:** release authorities approve with a second factor (simulated) and a digital signature.
8. **Release:** after *t* approvals, the key is reconstructed, packages are decrypted and verified, and the paper becomes readable to release authorities. Every view is audited.

| Validator | Run by | Checks | Failure result |
|---|---|---|---|
| COMPOSITION | Database | Count, marks, blueprint rules | `INVALID` |
| ANSWER_INTEGRITY | Database | Stored hashes still match content and key | `INVALID` |
| EXPOSURE | Database | Within exposure limit, nothing critical | `INVALID` |
| DUPLICATES | Database | No question appears twice | `INVALID` |
| SIMILARITY | Service | No near-identical pair (TF-IDF cosine ≥ 0.92) | `FLAGGED` |
| SOLVER | Service | Independently solved answer agrees with key | `FLAGGED` |
| AMBIGUITY | Service | No unclear wording or equivalent options | `FLAGGED` |

A paper is `VALID` only when all seven have run and passed.

## 8. Database design

### 8.1 Scale (measured on the project database)

| Object | Count | Object | Count |
|---|---|---|---|
| Tables | 40 | Triggers | 54 |
| Primary keys | 40 | Functions (including trigger functions) | 86 |
| Foreign keys | 59 | `SECURITY DEFINER` functions | 72 |
| Check constraints | 70 | Row-level security policies | 22 |
| Unique constraints | 35 | Views | 9 |
| Indexes (all) | 115 | Materialized views | 5 |
| Explicitly designed indexes | 36 (3 partial) | Database roles | 8 |

### 8.2 Tables by area

| Area | Tables |
|---|---|
| Identity and access | `institutions`, `roles`, `users`, `user_roles`, `authentication_sessions`, `security_credentials` |
| Question bank | `subjects`, `topics`, `questions`, `question_versions`, `question_options`, `question_answer_keys`, `question_tags`, `question_state_transitions`, `question_ai_findings` |
| Review | `review_cycles`, `review_assignments`, `review_records`, `question_approvals`, `reviewer_relationships`, `randomization_records`, `workflow_events` |
| Examination and release | `examinations`, `exam_blueprints`, `candidate_papers`, `paper_questions`, `paper_validations`, `exam_centres`, `release_authorizations`, `release_packages` |
| Audit and ledger | `audit_logs`, `merkle_roots`, `ledger_blocks` |
| Security monitoring | `question_access_logs`, `security_alerts`, `canary_tokens`, `exposure_history`, `insider_risk_scores` |
| System | `system_settings`, `matview_refresh_log` |

### 8.3 Core ER diagram

```mermaid
erDiagram
  institutions ||--o{ users : employs
  users ||--o{ user_roles : has
  roles ||--o{ user_roles : grants
  subjects ||--o{ topics : contains
  topics ||--o{ questions : classifies
  users ||--o{ questions : creates
  questions ||--|{ question_versions : history
  question_versions ||--|{ question_options : has
  question_versions ||--|| question_answer_keys : "sealed key"
  question_versions ||--o| review_cycles : reviewed_in
  review_cycles ||--|{ review_assignments : assigns
  users ||--o{ review_assignments : reviews
  review_assignments ||--o| review_records : decision
  examinations ||--o{ exam_blueprints : rules
  examinations ||--o{ candidate_papers : generates
  candidate_papers ||--|{ paper_questions : contains
  question_versions ||--o{ paper_questions : used_in
  candidate_papers ||--o{ paper_validations : checked_by
  examinations ||--o{ release_authorizations : votes
  examinations ||--o{ release_packages : sealed_as
  exam_centres ||--o{ release_packages : receives
  users ||--o{ question_access_logs : views
  questions ||--o{ question_access_logs : viewed
```

The full 40-table diagram is in `docs/er_diagram.md`.

Key relationships: users–roles is many-to-many; question–versions is one-to-many; version–answer key is one-to-one; assignment–review is one-to-zero-or-one; each authority casts at most one vote per exam. The selected paper uses a composite deferrable foreign key `(selected_paper_id, id) → candidate_papers(id, examination_id)`, so a paper from another exam cannot be selected.

### 8.4 Normalization (to BCNF)

Starting from one deliberately bad table:

```
EXAM_PAPER_FLAT(exam_id, exam_name, exam_date, q_no, question_id, question_text, subject_code, subject_name,
  topic_name, difficulty, marks, option_a..d, correct_option, setter_id, setter_name, setter_institution,
  reviewer1_id, reviewer1_name, reviewer2_id, reviewer2_name, reviewer3_id, reviewer3_name, approval_status)
Candidate key: (exam_id, q_no)
```

| Functional dependency | |
|---|---|
| FD1 | `exam_id → exam_name, exam_date` |
| FD2 | `question_id → question_text, subject_code, topic_name, difficulty, marks, options, correct_option, setter_id, approval_status` |
| FD3 | `subject_code → subject_name` |
| FD4 | `setter_id → setter_name, setter_institution` |
| FD5 | `reviewer_id → reviewer_name` |
| FD6 | `(exam_id, q_no) → question_id` |

| Form | Violation | Fix |
|---|---|---|
| 1NF | Repeating groups (options, reviewers) | Separate rows: `question_options`, `review_assignments` |
| 2NF | Partial dependencies on part of the composite key | `examinations`, `questions` / `question_versions`, `paper_questions` |
| 3NF | Transitive dependencies (FD3, FD4, FD5) | `subjects`, `topics`, `users`, `institutions` |
| BCNF | `topic_id → subject_id` inside `questions` | `topics UNIQUE(id, subject_id)` and composite FK `questions(topic_id, subject_id)` |

Anomalies removed: renaming a subject changes one row (update); a new subject can exist before any paper uses it (insertion); deleting a paper does not erase questions or history (deletion).

Documented intentional redundancy: cached `exposure_score`, `quality_score`, `status`, `current_version_no`, `subject_id` beside `topic_id`, and materialized views. Each is maintained by functions, triggers or constraints.

### 8.5 Integrity constraints (examples)

| Rule | Mechanism |
|---|---|
| Topic must belong to the chosen subject | Composite foreign key |
| One review per assignment | `UNIQUE(assignment_id)` |
| One vote per authority per exam | `UNIQUE(examination_id, authority_id)` plus trigger |
| Negative marks cannot exceed marks | `CHECK` |
| Only current, approved, non-decoy versions enter a paper | Trigger on `paper_questions` |
| Cannot jump from draft to approved | State-transition table plus trigger |
| History is never cascaded away | `ON DELETE RESTRICT` on foreign keys |

## 9. Triggers

| Group | Behaviour |
|---|---|
| T1 Question audit | Every question creation, version and status change writes audit and workflow events |
| T2 Immutability | Versions, options, keys, reviews, approvals, paper contents, votes, randomisation and audit tables refuse `UPDATE`, `DELETE`, `TRUNCATE` |
| T3 Review workflow | Before insert: correct stage and reviewer, with row locks. After insert: advance, reject or request revision; close the cycle |
| T4 Access monitoring | Marks each view in or out of scope; raises out-of-scope, honeypot and bulk-access alerts |
| T5 Approval integrity | Stages in order, current version only, creator cannot approve; legal state changes only |
| T6 Audit protection | Computes the hash chain on insert; blocks modification |
| Assignment guard | Enforces conflict-of-interest and workload rules |
| Exam and release guards | Blueprint freeze, legal exam transitions, authority eligibility, automatic move to `AUTHORIZED` at threshold, released exams immutable |

Example (shortened) — database-enforced stage order:

```sql
SELECT * INTO a FROM review_assignments WHERE id = NEW.assignment_id FOR UPDATE;
...
IF q.status <> a.stage THEN
  RAISE EXCEPTION 'PZ: question is in % but this assignment is for stage % (stages are strictly sequential)',
        q.status, a.stage;
END IF;
```

## 10. Stored functions, views and indexes

### Main stored functions

| Area | Functions |
|---|---|
| Questions | `create_question`, `create_question_version`, `submit_question`, `verify_question_identity` |
| Review | `assign_reviewers`, `reassign_reviewer`, `submit_review`, `approve_question`, `reject_question` |
| Exposure | `compute_exposure_components`, `update_question_exposure`, `release_to_vault` |
| Examination | `create_examination`, `set_blueprint`, `validate_blueprint`, `create_candidate_paper`, `run_paper_constraint_validation`, `finalize_paper_status`, `select_final_paper` |
| Release | `register_release_package`, `authorize_release`, `execute_release` |
| Audit | `log_audit_event`, `compute_audit_hash`, `verify_audit_chain`, `generate_merkle_root`, `seal_ledger_block`, `verify_ledger` |
| Maintenance | `refresh_materialized_views`, `generate_exam_statistics` |

### Views (`security_invoker`, so the caller's row-level security applies)
`v_question_current`, `v_approved_question_vault`, `v_reviewer_workload`, `v_examination_overview`, `v_question_exposure`, `v_pending_approvals`, `v_security_alert_summary`, `v_audit_activity`, `v_candidate_paper_summary`

### Materialized views
`mv_exam_statistics`, `mv_reviewer_performance`, `mv_subject_question_distribution`, `mv_monthly_security_events`, `mv_question_exposure_analytics`

### Indexing
- Foreign-key indexes for joins and referential checks.
- Composite `(status, subject_id)` for the paper-assembly pool.
- Composite `(user_id, accessed_at)` for sliding-window burst detection.
- Partial indexes (vault questions, out-of-scope accesses, active sessions).
- GIN index on audit `metadata` (JSONB).

Recorded benchmark (`database/perf_demo.sql`, 500,000 synthetic rows, `EXPLAIN ANALYZE`; timings depend on the machine):

| Query | Without index | With index |
|---|---|---|
| One user's accesses in a time window | Sequential scan, 36.6 ms | Index-only scan, 0.042 ms |
| Out-of-scope rows (about 2%) | Sequential scan, 33.9 ms | Partial index, 9.1 ms |

On the small seeded tables the planner correctly prefers sequential scans.

## 11. Transactions and concurrency (ACID)

| Property | Demonstrated by |
|---|---|
| **Atomicity** | An invalid option leaves no question, version or option rows; candidate generation is all-or-nothing |
| **Consistency** | Constraints and triggers reject illegal states, early release and bad blueprints |
| **Isolation** | `SELECT ... FOR UPDATE` serialises simultaneous authorisations and releases; exactly one of several parallel releases succeeds |
| **Durability** | Committed data survives a PostgreSQL restart (a manual demonstration) |

Techniques: row-level locks, a transaction-level advisory lock that serialises audit inserts (so ID order equals chain order), unique constraints as race guards, and optimistic locking with `row_version`.

## 12. Security

### 12.1 Layers

| Layer | Control |
|---|---|
| Authentication | Argon2id password hashes; JWT backed by a server-side session table (revocable, 120-minute lifetime); account locks after 5 failed attempts |
| API | Role checks on every route; denied attempts are audited |
| Database | Grants, column privileges, row-level security |
| Data | Answer keys stored only as encrypted ciphertext; no role has table access to them |
| Integrity | SHA-256 content hashes, Ed25519 signatures, immutable versions |
| Separation of duties | Setter, reviewers and release authorities are distinct; exam creator cannot authorise release |

Row-level security example:

```sql
CREATE POLICY rls_q_scope ON questions FOR SELECT
  TO paperzero_setter, paperzero_reviewer USING (can_view_question(id));
```

A reviewer sees a question only while their stage is active, or after they have completed their review. Out-of-scope requests return "not found" and are logged and alerted.

### 12.2 Tamper-evident audit ledger

```
event_hash = SHA256(prev_hash | id | user | event type | entity type | entity id | timestamp | metadata)
block      = Merkle root over a range of event hashes
block_hash = SHA256(block no | previous block hash | root | first id | last id | count)
```

| Attack | Defence |
|---|---|
| Edit or delete a row normally | Refused by trigger and privileges |
| Privileged insider disables the trigger and edits | `verify_audit_chain()` reports the first bad row |
| Attacker recomputes the whole chain | `verify_ledger()` finds Merkle root mismatch |
| Attacker rewrites chain **and** ledger | Not detectable without external anchoring (future work) |

The Audit Explorer can also produce a Merkle inclusion proof for one event.

### 12.3 Verifiable randomness

Used for reviewer assignment and final paper selection.

1. Three parties each create a secret and a SHA-256 commitment.
2. The seed is the hash of the revealed secrets; its hash is recorded and the seed is stored encrypted.
3. Selection uses an HMAC-SHA256 deterministic generator with rejection sampling (unbiased).
4. An auditor replays the draw and must get the same result.

The three parties run in one process in this prototype.

### 12.4 Release cryptography

- One 256-bit key per examination; the paper is encrypted with **AES-256-GCM** once per centre, bound to the exam and centre.
- The key is split with **Shamir secret sharing (t of n)** over GF(2^521 − 1).
- Each share and the plaintext have SHA-256 commitments, checked at release.
- Each approval carries an **Ed25519 signature** over exam, authority, paper hash and decision.

### 12.5 Exposure score (0–100)

`score = 0.25·viewers + 0.20·frequency + 0.30·unusual + 0.25·alerts`

Components are normalised to 0–100 (caps: 6 viewers, 25 accesses, 4 out-of-scope attempts). Levels: Low 0–30, Medium 31–60, High 61–80, Critical 81–100. Critical approved questions are quarantined automatically. Weights and thresholds are configurable prototype values in `system_settings`.

### 12.6 Insider-risk monitoring

| Factor | Weight |
|---|---|
| Burst of accesses in 10 minutes | 0.25 |
| Out-of-scope accesses | 0.25 |
| Unusual collaboration | 0.20 |
| Failed logins | 0.10 |
| Multiple devices | 0.10 |
| Repeated access to one item | 0.10 |

Also: reviewer relationship graph (co-review z-score of 2 or more, reciprocal reviewing), a honeypot question, per-view watermark tokens, and an alert when 50 distinct questions are accessed within 10 minutes. An Isolation Forest outlier score is shown separately as advisory. **None of these proves wrongdoing.**

## 13. Analysis ("AI") services

All are deterministic or classical and run locally. They advise or validate; they cannot change answer keys, approvals or releases. An interface exists for plugging in an external language model later, but none is used.

| Service | Technique |
|---|---|
| Paper assembler | Constraint satisfaction by randomised local search minimising a penalty (up to 6,000 iterations) |
| Independent solver | Pattern-based symbolic rules plus a small knowledge base; compares with the key; abstains when unsure |
| Ambiguity detector | Explainable rules (duplicate or equivalent options, hedging words, unclear question, missing assumption) |
| Similarity detector | TF-IDF (word 1–2 grams) with cosine similarity |
| Quality and difficulty estimate | Heuristic scoring |
| Exposure assistant | Plain-language explanation; Isolation Forest for outlier users |

## 14. Application features

| Screen | Roles | Shows |
|---|---|---|
| Sign in | All | Demo-account drop-down with an explanation for each account |
| Operations dashboard | Admin, Authority, Auditor | KPIs, status by subject, approval trend, workload, exposure, alerts, reviewer activity, recent audit events |
| Questions | Admin, Authority, Auditor, Setter | Registry with filters; authoring form, JSON metadata upload, versions, workflow |
| My Reviews | Reviewer | Assigned reviews, review form, audited key reveal |
| Examinations / Release Console | Admin, Authority, Auditor, Release authority | Blueprint, candidates, comparison, selection, authorisation, release |
| Security Operations | Admin, Auditor | Alerts, insider risk, relationship graph, access logs, integrity checks |
| Audit Explorer | Admin, Auditor | Filterable events, timeline, hash verification, Merkle proofs |
| Database Intelligence | Admin, Auditor | Object counts, health, table and index statistics, materialized-view benchmark, 39 curated read-only SQL demonstrations |
| Users | Admin | Create, enable and disable users |

**Usability:** info icons across the screens explain pages, cards, charts, columns and fields in plain language.

**Live updates:** lists, dashboards and statuses refresh automatically by polling (about every 3 seconds; 15 seconds for heavy analytics). Question content is not re-read on a timer, because every read is logged and raises exposure; a content-free status endpoint detects changes. Cached data is cleared on sign-in and sign-out.

## 15. API summary

REST API with about 60 endpoints; interactive documentation at `/docs`.

| Group | Base path | Examples |
|---|---|---|
| Authentication | `/api/auth` | login, logout, current user |
| Users | `/api/users` | list, create, update |
| Questions | `/api/questions` | list, create, new version, submit, status, history, exposure |
| Reviews | `/api/reviews` | assigned, assign, submit, reveal answer, vault |
| Examinations | `/api/examinations` | create, blueprint, generate candidates, select final |
| Releases | `/api/releases` | authorise, status, execute, paper |
| Security | `/api/security` | alerts, access logs, insider risk, verify ledger, randomisation |
| Audit | `/api/audit` | events, verify, Merkle roots, proof, seal |
| Analytics | `/api/analytics` | dashboard, database, SQL demos, materialized views |

Database rule violations are returned as clear HTTP errors (409 conflict, 403 forbidden, 422 invalid).

## 16. Testing

| Suite | Tests | Proves |
|---|---|---|
| Database | 74 | Constraints, triggers, functions, views, ledger tamper detection, row-level security |
| API | 35 | Authentication, role matrix, validation, lifecycle, release, audit |
| Concurrency | 6 | Simultaneous authorisation, release and review; audit chain under parallel writes |
| End-to-end | 1 | Full lifecycle starting from an empty database |
| **Backend total** | **116** | |
| Frontend (Vitest) | 10 | Login, route protection, forms, error states |
| Browser (Playwright) | 4 | Real-browser flows |

All of these passed on the latest run. A separate temporary browser check also confirmed that a new question appears on other users' screens without reloading, through assignment, all three reviews and vault release.

Not covered: Docker deployment, large-scale load testing, multi-node PostgreSQL.

## 17. Simulations and limitations

State these honestly in the report.

- **Key custody is simulated.** Private keys and key shares are files on the server, not hardware security modules or separate custodians. The threshold *approval* is database-enforced; key reconstruction is not truly distributed.
- **Palm-vein verification is simulated** (a development adapter). No biometric data is collected. The hardware-key adapter is an unimplemented interface.
- **Random-draw parties** run inside one process.
- The database user identity is a session setting set by the trusted API; someone with raw database credentials could set it.
- The solver handles only the synthetic question families and a small knowledge base.
- Exposure and risk thresholds are prototype values, not validated examination standards.
- A browser cannot prevent photography or memorisation; watermarks only help trace leaks.
- Single-node PostgreSQL; no email or notification service.
- Docker Compose configuration is provided but has not been tested.

## 18. Future work

Hardware security modules and FIDO2 keys; per-user database identities or signed request context; external anchoring of ledger blocks; independent randomness sources; embedding-based similarity; optional language-model assistance for ambiguity review; partitioned audit logs; replication; time-locked release.

**Backup strategy (proposed, documented):** `pg_dump` or continuous WAL archiving; accept a restore only if both audit verifications pass; back up the key store separately under dual control.

## 19. Sample data

Created by the seed script: 22 users, 6 institutions, 4 subjects (Mathematics, Physics, Chemistry, Computer Science), 12 topics, 132 questions plus 1 honeypot, hundreds of reviews, about 1,000 access logs, 5 examinations in different stages, over 3,000 audit events and several alert scenarios. One question has a deliberately wrong key to show the solver flagging it. Counts grow as the application is used.

## 20. Running the project

Requirements: PostgreSQL 16, Python 3.11+, Node.js 20+.

```bash
cd paperzero/backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/db_setup.py --reset     # WARNING: deletes and rebuilds the database
python -m app.seed
uvicorn app.main:app --port 8000

# second terminal
cd paperzero/frontend
npm install && npm run dev             # http://localhost:5173
```

Demo accounts and passwords are listed in `README.md` and selectable on the sign-in page.

```bash
cd backend && pytest                   # backend tests (use separate test databases)
cd frontend && npm test                # frontend tests
```

## 21. Repository structure

```
paperzero/
├── database/     roles, schema, functions, triggers, views, indexes, seed, security,
│                 demo_queries, perf_demo (.sql)
├── backend/
│   ├── app/      api/ core/ services/ ai/ db/ schemas/ seed_data/ tests/
│   ├── alembic/  migrations (baseline applies the SQL files)
│   └── scripts/  database setup, demo passwords
├── frontend/     src/ (pages, components, content, charts, contexts, hooks) and e2e/
└── docs/         architecture, ER diagram, database design, normalization, security,
                  API, testing, user manual, evaluation guide, screenshots
```

## 22. DBMS concepts demonstrated

| Concept | Where |
|---|---|
| ER modelling | Section 8.3, `docs/er_diagram.md` |
| Normalization to BCNF | Section 8.4 |
| Keys and constraints | `schema.sql` |
| Joins and nested queries | `demo_queries.sql` (inner, left, right, full, cross, self; EXISTS, ANY/ALL, correlated) |
| Views and materialized views | `views.sql` |
| Stored functions and triggers | `functions.sql`, `triggers.sql` |
| Transactions and concurrency | Section 11, concurrency tests |
| Indexing and query optimisation | `indexes.sql`, `perf_demo.sql` |
| Database security | `roles.sql`, `security.sql` |
| Auditing | Section 12.2 |

## 23. Suggested report structure

1. Title page, certificate, acknowledgement *(team details needed)*
2. Abstract (§1)
3. Introduction and problem statement (§2)
4. Objectives and scope (§3, §17)
5. Requirements and technology stack (§4, §6)
6. System architecture (§5)
7. Database design: ER diagram, schema, normalization, constraints (§8)
8. Implementation: workflow, triggers, functions, views, indexes (§7, §9, §10)
9. Transactions and concurrency (§11)
10. Security design (§12, §13)
11. User interface and screenshots (§14)
12. Testing and results (§10 benchmark, §16)
13. Limitations and future work (§17, §18)
14. Conclusion and references

**Screenshots:** capture fresh ones from the running application. Images in `docs/screenshots/` predate the latest interface changes.

## 24. Conclusion

PaperZero shows that the strongest guarantees in an examination pipeline come from database design: rules that application code cannot bypass, privileges that keep even administrators away from content, an audit trail that exposes tampering (within the stated limits), and transactions that make release decisions atomic and free of race conditions.
