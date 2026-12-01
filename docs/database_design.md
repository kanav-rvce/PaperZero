# Database design

## Entities, keys, relationships
See [er_diagram.md](er_diagram.md). All primary keys are surrogate `bigint GENERATED ALWAYS AS IDENTITY` (plus `questions.public_id uuid`, `audit_logs.event_uuid`). 59 foreign keys; `ON UPDATE CASCADE ON DELETE RESTRICT` everywhere: **no cascade ever reaches audit/security history**; the only `ON DELETE SET NULL` is `question_access_logs.session_id`.

## Constraint inventory (examples that are exercised by tests)
| Rule | Mechanism |
|---|---|
| Question must reference an existing subject; topic must belong to that subject | composite FK `(topic_id, subject_id) → topics(id, subject_id)` |
| Review cannot reference a missing assignment | FK + `UNIQUE(assignment_id)`; Scenario 6 test |
| Reviewer ≠ creator; same institution; declared relationship; workload cap; role | `review_assignments` BEFORE INSERT trigger |
| Candidate paper may include only approved, current, non-decoy versions | `paper_questions` BEFORE INSERT trigger |
| No DRAFT→APPROVED jump; rejected never reaches the vault | `question_state_transitions` + `questions_before_update` |
| APPROVED/AVAILABLE need all 3 stage approvals of the *current* version | same trigger + `question_approvals` integrity trigger |
| Versions/options/keys/audit/approvals/releases are immutable | generic `append_only_guard` (UPDATE/DELETE/TRUNCATE) |
| One vote per authority; only RELEASE_AUTHORITY; creator cannot vote; none after release | UNIQUE + `release_auth_before_insert`; `examinations_before_update` |
| Exam cannot be RELEASED before threshold / without sealed packages / twice | `examinations_before_update`, `execute_release` (`FOR UPDATE`) |
| Negative marks ≤ marks, marks > 0, language pattern, option labels `[A-Z]`, labels/positions unique | CHECK / UNIQUE |
| Blueprint rule has exactly one dimension | CHECK with exclusive column groups |

## Stored functions (all `SECURITY DEFINER`, `search_path` pinned)
`create_question`, `create_question_version` (optimistic lock on `row_version`), `submit_question` (+identity verification), `verify_question_identity`, `assign_reviewers`, `reassign_reviewer`, `submit_review` / `approve_question` / `reject_question`, `release_to_vault`, `update_question_exposure`, `refresh_all_exposure`, `create_examination`, `set_blueprint`, `validate_blueprint`, `create_candidate_paper`, `run_paper_constraint_validation`, `finalize_paper_status`, `select_final_paper`, `register_release_package`, `authorize_release`, `execute_release`, `generate_exam_statistics`, `compute_audit_hash`, `log_audit_event`, `verify_audit_chain`, `generate_merkle_root`, `seal_ledger_block`, `verify_ledger`, `refresh_materialized_views`, plus RLS scope helpers and small system helpers.

## Triggers (54; none recursive)
Audit chain (`BEFORE INSERT audit_logs`), immutability guards (14 tables), question state machine, approval integrity, review workflow (BEFORE: stage/assignment checks; AFTER: advance state, close cycle, cancel siblings), assignment conflict checks, access monitoring (BEFORE: scope; AFTER: audit, out-of-scope/burst/canary alerts), alert audit, candidate/exam/authorization guards and audit. Triggers only INSERT into audit/workflow tables, never UPDATE the table that fired them, so no recursion and exactly one audit event per change.

## Views and materialized views
Views use `security_invoker = true`, so **the caller's RLS applies**. `v_approved_question_vault`, `v_reviewer_workload`, `v_examination_overview`, `v_question_exposure`, `v_pending_approvals`, `v_security_alert_summary`, `v_audit_activity`, `v_candidate_paper_summary` (+ `v_question_current`). Materialized: `mv_exam_statistics`, `mv_reviewer_performance`, `mv_subject_question_distribution`, `mv_monthly_security_events`, `mv_question_exposure_analytics`; refreshed by `refresh_materialized_views()` which logs timings to `matview_refresh_log`.

## Indexing strategy (why each exists)
| Index | Access path |
|---|---|
| `idx_questions_subject_id`, `_topic_id`, `_creator_id` | FK-side indexes: joins, RESTRICT checks |
| `idx_questions_status_subject (status, subject_id)` | assembly pool `WHERE status='AVAILABLE…' AND subject_id=?` |
| `idx_questions_vault_exposure` (partial) | exposure-capped vault scans only index vault rows |
| `idx_qversions_difficulty`, `_content_hash` | difficulty filters; hash lookups |
| `idx_qal_question_id`, `idx_qal_user_time (user_id, accessed_at)` | exposure per question; sliding-window burst detection |
| `idx_qal_out_of_scope` (partial) | insider-risk scans touch only suspicious rows |
| `idx_audit_created_at`, `_user_time`, `_entity`, `_event_type`, `_metadata_gin` | audit explorer filters and jsonb search |
| `idx_assign_reviewer_status`, `_cycle` | reviewer dashboards, workload cap |
| `idx_papers_exam_status`, `idx_pq_version`, `idx_pv_paper` | candidate listing, reverse lookup, latest validator result |
| `idx_alerts_*`, `idx_exposure_hist_q`, `idx_workflow_entity`, session/canary/AI-finding indexes | dashboards and history |

PK/UNIQUE constraints supply the rest (e.g. `candidate_papers(examination_id, candidate_no)` already covers `examination_id` lookups, so no duplicate index). Measured effect (`database/perf_demo.sql`, 500 000 synthetic rows, `EXPLAIN ANALYZE`):

| Query | Without index | With index |
|---|---|---|
| user + 10-minute window | Seq Scan **36.6 ms** | Index Only Scan **0.042 ms** (~870×) |
| out-of-scope rows (2 % of table) | Seq Scan **33.9 ms** | Bitmap Index Scan on partial index **9.1 ms** |

On the seeded database (≈1 000 access rows) the planner rightly keeps sequential scans for tiny tables; the benchmark therefore uses a scratch table.

## Backup & recovery strategy
* **Logical:** nightly `pg_dump -Fc paperzero` (roles via `pg_dumpall --roles-only`); restore with `pg_restore` then `SELECT * FROM verify_audit_chain(); SELECT * FROM verify_ledger();` — a restored database is only accepted if both verify.
* **Physical/PITR:** `wal_level=replica`, continuous WAL archiving + weekly base backups for point-in-time recovery to just before an incident.
* **Evidence:** ledger block hashes (`ledger_blocks`) should additionally be exported to an external write-once store (they are 64 hex chars per block) so even a full-database rewrite is detectable.
* **Keys:** the keystore (private keys, key shares, master key) is *not* in the database and must be backed up separately under dual control.
* Release packages are encrypted, so database backups never contain a readable unreleased paper.
