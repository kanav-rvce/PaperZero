# DBMS EL guide — How PaperZero Demonstrates Core DBMS Concepts

Setup: `python scripts/db_setup.py --reset && python -m app.seed`. SQL: `psql -d paperzero -U paperzero_owner`. Ready-to-run SQL is in `database/demo_queries.sql` (also in the web "SQL demonstration panel").

| # | Concept | Why needed | Where implemented | Demonstrate (evaluation) |
|---|---|---|---|---|
| 1 | **ER modelling & normalization** | avoid anomalies | [er_diagram.md](er_diagram.md), [normalization.md](normalization.md); 40 relations | show flat table → 1NF…BCNF; composite FK `(topic_id,subject_id)` |
| 2 | **Primary/foreign/unique/check/default/not null** | integrity | `schema.sql` (59 FKs) | `INSERT INTO review_records (assignment_id,decision) VALUES (99999999,'APPROVE');` → FK error. Panel → *Constraint catalogue* |
| 3 | **Joins** (inner/left/right/full/cross/self) | combine relations | `demo_queries.sql` §1 | panel → concept *Joins* (7 queries, e.g. reviewers incl. those with none = RIGHT JOIN) |
| 4 | **Nested queries** (IN/EXISTS/NOT EXISTS/ANY/ALL/correlated) | set logic | §2 | *questions approved at ALL three stages* (double NOT EXISTS), *above subject average* (correlated) |
| 5 | **Views** | abstraction + security | `views.sql`, `security_invoker` | `SELECT * FROM v_reviewer_workload;` then as reviewer role the same view is empty (RLS) |
| 6 | **Materialized views** | pre-computed analytics | `mv_*`; `refresh_materialized_views()` | DB-Intelligence → *Materialized views* → Benchmark; `SELECT * FROM matview_refresh_log` |
| 7 | **Triggers** (6 required + more) | rules inside DB | `triggers.sql` | see §Trigger demos below |
| 8 | **Stored functions/procedures** | atomic multi-step logic | `functions.sql` | `SELECT * FROM verify_audit_chain(); SELECT generate_merkle_root(1,10);` |
| 9 | **ACID** | reliability | functions + tests | §ACID demos |
| 10 | **Concurrency control** | simultaneous admins | `FOR UPDATE`, advisory lock, UNIQUE, `row_version` | `pytest app/tests/test_concurrency.py -v` |
| 11 | **Indexing & optimisation** | speed | `indexes.sql`, `perf_demo.sql` | `psql -f database/perf_demo.sql` → 36.6 ms → 0.04 ms |
| 12 | **Database security** | least privilege | `roles.sql`, `security.sql` (7 roles, 22 policies, column grants) | §Security demos |
| 13 | **Audit / tamper evidence** | accountability | `audit_logs`, hash chain, Merkle `ledger_blocks` | §Audit demos |
| 14 | **Backup & recovery** | availability | [database_design.md](database_design.md) | `pg_dump`, then verify chain on the restore |

## Trigger demos
| Trigger | Run | Expect |
|---|---|---|
| T1 question audit | `SELECT event_type, count(*) FROM audit_logs WHERE event_type LIKE 'QUESTION%' GROUP BY 1;` | one event per change, no duplicates |
| T2 version immutability | `UPDATE question_versions SET question_text='x' WHERE id=1;` | ERROR: version 1 is immutable |
| T3 review workflow | review as the technical reviewer (UI) → question moves to SUBJECT_REVIEW automatically | state set by trigger, not API |
| T4 access monitoring | open a question you aren't assigned (404) → *Security Ops → Access logs → Out-of-scope* | log + alert created by trigger |
| T5 approval integrity | `UPDATE questions SET status='APPROVED' WHERE status='DRAFT';` | ERROR: illegal transition / missing approvals |
| T6 audit protection | `UPDATE audit_logs SET event_type='X' WHERE id=1;` | ERROR: append-only |

## ACID demos (all scripted in `demo_queries.sql` scripts block and in tests)
* **Atomicity** — `create_question` with a blank/duplicate option → error → no question, version or option row remains (`test_create_question_rolls_back_on_invalid_option`); candidate paper containing an unapproved question → paper header rolled back too (`test_unapproved_question_cannot_enter_paper`); `generate-candidates` runs in one transaction.
* **Consistency** — illegal transitions, FK/CHECK/UNIQUE violations, blueprint sums, release before threshold all rejected; chain stays valid.
* **Isolation** — `authorize_release` takes `SELECT … FOR UPDATE` on the examination row; the BEFORE-INSERT trigger re-locks it. `test_two_officials_authorise_simultaneously`: threshold transition fires exactly once; `test_duplicate_release_is_impossible`: of three parallel releases exactly one succeeds.
* **Durability** — committed rows survive restart: `pg_ctl restart`, then `SELECT count(*) FROM audit_logs;` and `SELECT * FROM verify_audit_chain();`.

## Audit demos
```sql
BEGIN;
ALTER TABLE audit_logs DISABLE TRIGGER trg_audit_logs_append_only;     -- superuser insider
UPDATE audit_logs SET metadata='{"forged":true}' WHERE id=100;
SELECT * FROM verify_audit_chain();   -- ok=false, first_bad_id=100
ROLLBACK;
```
Advanced attacker who recomputes every later hash: chain passes, `SELECT * FROM verify_ledger() WHERE NOT ok;` flags the block (see `test_full_chain_rewrite_is_caught_by_merkle_ledger`).

## Security demos (Scenario 7)
```sql
BEGIN; SET LOCAL ROLE paperzero_reviewer; SET LOCAL paperzero.user_id='9';
SELECT count(*) FROM questions;              -- only this reviewer's assigned items
SELECT * FROM question_answer_keys;          -- ERROR: permission denied
ROLLBACK;
```
Also: admin role cannot `SELECT question_text` (no column privilege); API returns 404 and logs the attempt.

## Scenario checklist (spec §15)
1 question creation → `test_create_question_rolls_back_on_invalid_option` · 2 approval → `test_full_review_workflow_in_trigger` · 3 candidate generation rollback → `test_unapproved_question_cannot_enter_paper` · 4 concurrent authorisation → `test_concurrency.py` · 5 audit tampering → `test_audit_*`, `test_full_chain_rewrite…` · 6 referential integrity → `test_foreign_key_review_without_assignment` · 7 role-based access → `test_rls_*`, `test_out_of_scope_access_attempt_is_logged_and_alerted`.

## Seeded data (synthetic, fictional)
22 users (1 admin, 2 exam authorities, 5 setters, 10 reviewer-capable, 2 auditors, 4 release authorities), 6 institutions, 4 subjects, 12 topics, **132 questions + 1 honeypot** with multiple versions (7 revisions), ≈356 reviews, ≈1 000 access logs, 5 examinations (RELEASED / AUTHORIZED 3-of-4 / FINAL_SELECTED 1-of-2 (2-of-3 policy) / CANDIDATES with FLAGGED papers / BLUEPRINT_READY), ≈3 150 hash-chained audit events in 4 sealed blocks, alerts for burst harvesting, honeypot touch, watermark leak, out-of-scope probes, brute-force/lockout, high and critical (auto-quarantined) exposure. One question carries a deliberately wrong key to show the independent solver flagging a disagreement without changing the key.

## Acceptance checklist
Database (tables, relationships, constraints, triggers, functions, views, matviews, indexes, transactions, concurrency, audit verification) ✔ · Backend (APIs, auth, RBAC, lifecycle, exam generation, monitoring) ✔ · Frontend (all dashboards on real data) ✔ · Security (denials, version history, tamper detection, allocation records, exposure, threshold, traceability) ✔ · Documentation ✔. Docker Compose is provided but unverified.

## Limitations
Simulated key custody/biometrics/entropy parties (see security_model.md); heuristic solver covers the synthetic template families + a small knowledge base and *abstains* otherwise; ORM models not used (SQL-first); single-node PostgreSQL; no email/notification service; the UI does not paginate every sub-table.

## Future enhancements
HSM/Shamir-in-hardware and FIDO2 adapters; per-user DB roles/JWT-bound RLS context; external anchoring of ledger blocks (transparency log); embedding-based similarity; LLM-assisted ambiguity review behind the existing provider interface; logical replication for hot-standby audit; partitioning `audit_logs` by month; time-locked release.

## Conclusion
PaperZero shows that the strongest guarantees in an examination pipeline come from relational design: integrity rules that cannot be bypassed by an application bug, privileges that exclude even administrators from content, an audit trail whose tampering is mathematically detectable, and transactions that make release decisions atomic and race-free.
