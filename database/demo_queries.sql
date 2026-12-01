-- =====================================================================
-- PaperZero :: demo_queries.sql  -- ready-to-run SQL demonstrations, organised by DBMS concept
--
--   psql -d paperzero -U paperzero_owner -f database/demo_queries.sql        (read-only blocks run; scripts at the end are commented)
--
-- Blocks between  "-- @demo id=... title=... concept=..."  and  "-- @end"  are SELECT/EXPLAIN only. The web app's
-- "Database Intelligence & Analytics" page lists exactly these blocks and runs them as role paperzero_readonly inside a
-- READ ONLY transaction (5 s timeout). Everything after the line "-- ======= SCRIPTS" is a transactional / DDL script meant for psql.
-- =====================================================================

-- ############################ 1. JOINS ################################

-- @demo id=join_inner title="INNER JOIN - questions with subject and topic" concept="Joins"
SELECT 'Q-' || lpad(q.id::text, 5, '0') AS question, s.name AS subject, t.name AS topic, q.status
FROM questions q
INNER JOIN subjects s ON s.id = q.subject_id
INNER JOIN topics   t ON t.id = q.topic_id
WHERE NOT q.is_canary
ORDER BY q.id
LIMIT 15
-- @end

-- @demo id=join_left_unreviewed title="LEFT JOIN - questions that have not received any review cycle" concept="Joins"
SELECT 'Q-' || lpad(q.id::text, 5, '0') AS question, q.status, q.created_at::date AS created
FROM questions q
LEFT JOIN review_cycles c ON c.question_id = q.id
WHERE c.id IS NULL AND NOT q.is_canary
ORDER BY q.id
-- @end

-- @demo id=join_right_reviewers title="RIGHT JOIN - every reviewer with their assignments (including reviewers with none)" concept="Joins"
SELECT u.full_name AS reviewer, count(a.id) AS assignments, count(a.id) FILTER (WHERE a.status = 'COMPLETED') AS completed
FROM review_assignments a
RIGHT JOIN (SELECT u.id, u.full_name FROM users u JOIN user_roles ur ON ur.user_id = u.id JOIN roles r ON r.id = ur.role_id AND r.code = 'REVIEWER') u
       ON u.id = a.reviewer_id
GROUP BY u.id, u.full_name
ORDER BY assignments DESC
-- @end

-- @demo id=join_full_topics title="FULL OUTER JOIN - topics vs topics that currently have vault questions" concept="Joins"
SELECT t.name AS topic, v.topic_id IS NOT NULL AS has_vault_questions, v.n AS vault_questions
FROM topics t
FULL OUTER JOIN (SELECT topic_id, count(*) AS n FROM questions WHERE status = 'AVAILABLE_FOR_EXAMINATION' GROUP BY topic_id) v
     ON v.topic_id = t.id
ORDER BY t.name
-- @end

-- @demo id=join_cross_coverage title="CROSS JOIN - subject x difficulty coverage matrix of the vault" concept="Joins"
SELECT s.code AS subject, d.difficulty, count(q.id) AS vault_questions
FROM subjects s
CROSS JOIN (VALUES ('EASY'), ('MEDIUM'), ('HARD')) AS d(difficulty)
LEFT JOIN v_question_current q ON q.subject_id = s.id AND q.difficulty = d.difficulty AND q.status = 'AVAILABLE_FOR_EXAMINATION'
GROUP BY s.code, d.difficulty
ORDER BY s.code, d.difficulty
-- @end

-- @demo id=join_self_same_institution title="SELF JOIN - pairs of reviewers from the same institution (potential conflicts)" concept="Joins"
SELECT a.full_name AS reviewer_a, b.full_name AS reviewer_b, i.name AS institution
FROM users a
JOIN users b ON b.institution_id = a.institution_id AND a.id < b.id
JOIN institutions i ON i.id = a.institution_id
WHERE EXISTS (SELECT 1 FROM user_roles ur JOIN roles r ON r.id = ur.role_id WHERE ur.user_id = a.id AND r.code = 'REVIEWER')
  AND EXISTS (SELECT 1 FROM user_roles ur JOIN roles r ON r.id = ur.role_id WHERE ur.user_id = b.id AND r.code = 'REVIEWER')
-- @end

-- @demo id=join_incomplete_workflow title="LEFT JOIN + GROUP BY - questions with an incomplete approval workflow" concept="Joins"
SELECT 'Q-' || lpad(q.id::text, 5, '0') AS question, q.status, count(qa.id) AS stages_approved, 3 - count(qa.id) AS stages_missing
FROM questions q
LEFT JOIN question_versions v ON v.question_id = q.id AND v.version_no = q.current_version_no
LEFT JOIN question_approvals qa ON qa.version_id = v.id
WHERE q.status IN ('SUBMITTED','IDENTITY_VERIFIED','TECHNICAL_REVIEW','SUBJECT_REVIEW','DIFFICULTY_REVIEW')
GROUP BY q.id, q.status
ORDER BY stages_missing, q.id
-- @end

-- @demo id=join_exam_candidates title="LEFT JOIN - examinations and their candidate papers" concept="Joins"
SELECT e.name AS examination, e.status, c.candidate_no, c.validation_status, c.is_final
FROM examinations e LEFT JOIN candidate_papers c ON c.examination_id = e.id
ORDER BY e.id, c.candidate_no
-- @end

-- ############################ 2. NESTED QUERIES ################################

-- @demo id=nested_not_exists_all_stages title="NOT EXISTS (double negation) - questions approved at ALL three review stages" concept="Nested queries"
SELECT 'Q-' || lpad(q.id::text, 5, '0') AS question, q.status
FROM questions q
WHERE q.status IN ('APPROVED','AVAILABLE_FOR_EXAMINATION')
  AND NOT EXISTS (
        SELECT 1 FROM unnest(ARRAY['TECHNICAL_REVIEW','SUBJECT_REVIEW','DIFFICULTY_REVIEW']) AS st(stage)
        WHERE NOT EXISTS (SELECT 1 FROM question_approvals qa
                          JOIN question_versions v ON v.id = qa.version_id AND v.version_no = q.current_version_no
                          WHERE qa.question_id = q.id AND qa.stage = st.stage))
ORDER BY q.id LIMIT 20
-- @end

-- @demo id=nested_above_average_reviewers title="Scalar subquery in HAVING - reviewers who completed more than the average" concept="Nested queries"
SELECT u.full_name, count(*) AS completed_reviews
FROM review_assignments a JOIN users u ON u.id = a.reviewer_id
WHERE a.status = 'COMPLETED'
GROUP BY u.id, u.full_name
HAVING count(*) > (SELECT avg(c) FROM (SELECT count(*) AS c FROM review_assignments WHERE status = 'COMPLETED' GROUP BY reviewer_id) x)
ORDER BY completed_reviews DESC
-- @end

-- @demo id=nested_never_unauthorized title="NOT EXISTS - questions never accessed out of scope" concept="Nested queries"
SELECT count(*) AS clean_questions,
       (SELECT count(*) FROM questions WHERE NOT is_canary) AS all_questions
FROM questions q
WHERE NOT q.is_canary
  AND NOT EXISTS (SELECT 1 FROM question_access_logs l WHERE l.question_id = q.id AND NOT l.in_scope)
-- @end

-- @demo id=nested_exam_no_valid title="NOT EXISTS - examinations with no VALID candidate paper" concept="Nested queries"
SELECT e.name, e.status FROM examinations e
WHERE NOT EXISTS (SELECT 1 FROM candidate_papers c WHERE c.examination_id = e.id AND c.validation_status = 'VALID')
-- @end

-- @demo id=nested_in_exposure title="IN (subquery) - questions whose subject has any HIGH/CRITICAL-exposure question" concept="Nested queries"
SELECT s.code AS subject, count(*) AS questions
FROM questions q JOIN subjects s ON s.id = q.subject_id
WHERE q.subject_id IN (SELECT subject_id FROM questions WHERE exposure_level IN ('HIGH','CRITICAL'))
GROUP BY s.code
-- @end

-- @demo id=nested_any_all title="ANY / ALL - exposure above every subject average vs. above at least one" concept="Nested queries"
SELECT 'Q-' || lpad(q.id::text, 5, '0') AS question, q.exposure_score,
       q.exposure_score > ALL (SELECT avg(exposure_score) FROM questions WHERE NOT is_canary GROUP BY subject_id) AS above_all_subject_avgs,
       q.exposure_score > ANY (SELECT avg(exposure_score) FROM questions WHERE NOT is_canary GROUP BY subject_id) AS above_any_subject_avg
FROM questions q WHERE NOT q.is_canary
ORDER BY q.exposure_score DESC LIMIT 10
-- @end

-- @demo id=nested_correlated title="Correlated subquery - questions more exposed than the average of their own subject" concept="Nested queries"
SELECT 'Q-' || lpad(q.id::text, 5, '0') AS question, q.subject_id, q.exposure_score,
       (SELECT round(avg(x.exposure_score), 2) FROM questions x WHERE x.subject_id = q.subject_id AND NOT x.is_canary) AS subject_avg
FROM questions q
WHERE NOT q.is_canary
  AND q.exposure_score > (SELECT avg(x.exposure_score) FROM questions x WHERE x.subject_id = q.subject_id AND NOT x.is_canary)
ORDER BY q.exposure_score DESC LIMIT 10
-- @end

-- ############################ 3. VIEWS & MATERIALIZED VIEWS ################################

-- @demo id=view_vault title="VIEW v_approved_question_vault (metadata only, never text/keys)" concept="Views"
SELECT * FROM v_approved_question_vault ORDER BY question_id LIMIT 10
-- @end
-- @demo id=view_workload title="VIEW v_reviewer_workload" concept="Views"
SELECT * FROM v_reviewer_workload ORDER BY reviewer_id
-- @end
-- @demo id=view_exam_overview title="VIEW v_examination_overview" concept="Views"
SELECT * FROM v_examination_overview ORDER BY examination_id
-- @end
-- @demo id=view_exposure title="VIEW v_question_exposure (top 10)" concept="Views"
SELECT * FROM v_question_exposure ORDER BY exposure_score DESC LIMIT 10
-- @end
-- @demo id=view_pending title="VIEW v_pending_approvals" concept="Views"
SELECT * FROM v_pending_approvals ORDER BY days_in_stage DESC
-- @end
-- @demo id=view_alert_summary title="VIEW v_security_alert_summary" concept="Views"
SELECT * FROM v_security_alert_summary ORDER BY severity, alert_type
-- @end
-- @demo id=view_audit_activity title="VIEW v_audit_activity (events per day and type)" concept="Views"
SELECT * FROM v_audit_activity ORDER BY day DESC, events DESC LIMIT 20
-- @end
-- @demo id=view_candidates title="VIEW v_candidate_paper_summary" concept="Views"
SELECT * FROM v_candidate_paper_summary ORDER BY examination_id, candidate_no
-- @end
-- @demo id=mv_exam_stats title="MATERIALIZED VIEW mv_exam_statistics" concept="Materialized views"
SELECT * FROM mv_exam_statistics ORDER BY examination_id
-- @end
-- @demo id=mv_reviewer_perf title="MATERIALIZED VIEW mv_reviewer_performance" concept="Materialized views"
SELECT * FROM mv_reviewer_performance ORDER BY reviews_done DESC
-- @end
-- @demo id=mv_subject_dist title="MATERIALIZED VIEW mv_subject_question_distribution" concept="Materialized views"
SELECT * FROM mv_subject_question_distribution ORDER BY subject_code, status, difficulty
-- @end
-- @demo id=mv_security_monthly title="MATERIALIZED VIEW mv_monthly_security_events" concept="Materialized views"
SELECT * FROM mv_monthly_security_events ORDER BY month, severity
-- @end
-- @demo id=mv_exposure_analytics title="MATERIALIZED VIEW mv_question_exposure_analytics" concept="Materialized views"
SELECT * FROM mv_question_exposure_analytics ORDER BY subject_code, exposure_level
-- @end

-- ############################ 4. INDEXES / EXPLAIN ################################

-- @demo id=explain_audit_range title="EXPLAIN ANALYZE - audit_logs by created_at range (uses idx_audit_created_at)" concept="Indexing & optimization"
EXPLAIN (ANALYZE, BUFFERS) SELECT event_type, count(*) FROM audit_logs WHERE created_at >= now() - interval '3 days' GROUP BY event_type
-- @end
-- @demo id=explain_access_user title="EXPLAIN ANALYZE - access logs of one user in a time window (composite idx_qal_user_time)" concept="Indexing & optimization"
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*) FROM question_access_logs WHERE user_id = 14 AND accessed_at >= now() - interval '10 days'
-- @end
-- @demo id=explain_pool title="EXPLAIN ANALYZE - assembly pool query (idx_questions_status_subject)" concept="Indexing & optimization"
EXPLAIN (ANALYZE) SELECT id FROM questions WHERE status = 'AVAILABLE_FOR_EXAMINATION' AND subject_id = 2
-- @end

-- ############################ 5. FUNCTIONS ################################

-- @demo id=fn_verify_chain title="verify_audit_chain() - recompute the entire hash chain" concept="Stored functions"
SELECT * FROM verify_audit_chain()
-- @end
-- @demo id=fn_verify_ledger title="verify_ledger() - recompute every Merkle root and block hash" concept="Stored functions"
SELECT * FROM verify_ledger()
-- @end
-- @demo id=fn_exposure_levels title="exposure_level_for() - classification thresholds from system_settings" concept="Stored functions"
SELECT s AS score, exposure_level_for(s) AS level FROM unnest(ARRAY[0, 30, 31, 60, 61, 80, 81, 100]::numeric[]) s
-- @end
-- @demo id=fn_exam_stats title="generate_exam_statistics() - JSON statistics for an examination" concept="Stored functions"
SELECT e.name, generate_exam_statistics(e.id) AS stats FROM examinations e ORDER BY e.id LIMIT 3
-- @end
-- @demo id=fn_hash_recompute title="compute_content_hash() recomputation matches stored hash for every vault version" concept="Stored functions"
SELECT count(*) AS vault_versions, count(*) FILTER (WHERE recompute_version_hash(v.id) = v.content_hash) AS hashes_match
FROM question_versions v JOIN questions q ON q.id = v.question_id WHERE q.status = 'AVAILABLE_FOR_EXAMINATION'
-- @end

-- ############################ 6. NORMALIZATION / CONSTRAINTS ################################
-- @demo id=catalog_constraints title="Constraint catalogue - PK / FK / UNIQUE / CHECK counts per table" concept="Keys & constraints"
SELECT conrelid::regclass::text AS table_name,
       count(*) FILTER (WHERE contype = 'p') AS primary_keys, count(*) FILTER (WHERE contype = 'f') AS foreign_keys,
       count(*) FILTER (WHERE contype = 'u') AS uniques, count(*) FILTER (WHERE contype = 'c') AS checks
FROM pg_constraint WHERE connamespace = 'public'::regnamespace GROUP BY conrelid ORDER BY foreign_keys DESC, table_name
-- @end
-- @demo id=catalog_triggers title="Trigger catalogue" concept="Triggers"
SELECT event_object_table AS table_name, trigger_name, event_manipulation AS event, action_timing AS timing
FROM information_schema.triggers WHERE trigger_schema = 'public' ORDER BY event_object_table, trigger_name
-- @end
-- @demo id=catalog_rls title="Row-Level Security policies" concept="Database security"
SELECT tablename, policyname, roles, cmd FROM pg_policies WHERE schemaname = 'public' ORDER BY tablename, policyname
-- @end

-- ======= SCRIPTS (run in psql; not executed by the web panel) =========================================================
/*
-- ---------------------------------------------------------------------------------- ACID: ATOMICITY (Scenario 1/3)
-- A question whose 3rd option is blank fails inside create_question() -> NOTHING is stored (no question, no version, no options).
BEGIN;
SET LOCAL paperzero.user_id = '7';                                  -- setter4
SELECT create_question(4, 10, 7, 'What is the output of 2+2 in SQL?', 'MCQ_SINGLE', 'EASY', 1, 0.25, 'en',
   '[{"label":"A","text":"4"},{"label":"B","text":"5"},{"label":"C","text":""}]', 'x'||repeat('y',40), NULL, NULL, '{}');
ROLLBACK;
SELECT count(*) FROM questions WHERE id > (SELECT max(id) - 1 FROM questions);   -- unchanged

-- ---------------------------------------------------------------------------------- ACID: CONSISTENCY / FOREIGN KEY (Scenario 6)
INSERT INTO review_records (assignment_id, decision) VALUES (99999999, 'APPROVE');   -- ERROR: violates foreign key constraint

-- ---------------------------------------------------------------------------------- AUDIT TAMPERING (Scenario 5)
UPDATE audit_logs SET event_type = 'NOTHING_HAPPENED' WHERE id = 5;                  -- ERROR: audit_logs is append-only
DELETE FROM audit_logs WHERE id = 5;                                                 -- ERROR
-- A privileged insider who disables the trigger is still DETECTED by the hash chain:
BEGIN;
ALTER TABLE audit_logs DISABLE TRIGGER trg_audit_logs_append_only;
UPDATE audit_logs SET metadata = '{"forged":true}' WHERE id = 10;
SELECT * FROM verify_audit_chain();                                                  -- ok=false, first_bad_id = 10
SELECT * FROM verify_ledger() WHERE NOT ok;                                          -- Merkle root of the block containing 10 no longer matches
ROLLBACK;                                                                            -- tamper undone (DDL is transactional)

-- ---------------------------------------------------------------------------------- INVALID STATE TRANSITION (trigger)
UPDATE questions SET status = 'APPROVED' WHERE status = 'DRAFT';                     -- ERROR: illegal question transition DRAFT -> APPROVED

-- ---------------------------------------------------------------------------------- IMMUTABLE VERSIONS (trigger)
UPDATE question_versions SET question_text = 'edited' WHERE id = 1;                  -- ERROR: question version 1 is immutable

-- ---------------------------------------------------------------------------------- ROLE-BASED ACCESS / RLS (Scenario 7)
BEGIN;
SET LOCAL ROLE paperzero_reviewer;
SET LOCAL paperzero.user_id = '9';                                                   -- reviewer1
SELECT count(*) FROM questions;                                                      -- only questions assigned to this reviewer
SELECT count(*) FROM question_answer_keys;                                           -- ERROR: permission denied (no grant)
ROLLBACK;

-- ---------------------------------------------------------------------------------- ISOLATION: concurrent authorisations
-- Session A:  BEGIN; SELECT authorize_release(<exam>, <authority1>, 'APPROVE', 's', 'h');   (holds exam row lock)
-- Session B:  BEGIN; SELECT authorize_release(<exam>, <authority2>, 'APPROVE', 's', 'h');   (blocks on FOR UPDATE until A commits)
-- Automated version: backend/app/tests/test_concurrency.py

-- ---------------------------------------------------------------------------------- INDEX BEFORE / AFTER (DDL is transactional)
BEGIN;
DROP INDEX idx_qal_user_time;
EXPLAIN ANALYZE SELECT count(*) FROM question_access_logs WHERE user_id = 14 AND accessed_at >= now() - interval '10 days';   -- Seq Scan
ROLLBACK;
EXPLAIN ANALYZE SELECT count(*) FROM question_access_logs WHERE user_id = 14 AND accessed_at >= now() - interval '10 days';   -- Index/Bitmap Scan

-- ---------------------------------------------------------------------------------- MATERIALIZED VIEW REFRESH
SELECT refresh_materialized_views();
SELECT * FROM matview_refresh_log ORDER BY id DESC LIMIT 5;
*/
