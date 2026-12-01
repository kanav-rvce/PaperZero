-- =====================================================================
-- PaperZero :: views.sql  -- views (security_invoker => RLS of the CALLER applies) + materialized views
-- =====================================================================
SET ROLE paperzero_owner;
SET search_path = public;

CREATE VIEW v_question_current WITH (security_invoker = true) AS
SELECT q.id, 'Q-' || lpad(q.id::text, 5, '0') AS question_code, q.public_id, q.status,
       q.subject_id, s.code AS subject_code, s.name AS subject_name, q.topic_id, t.name AS topic_name,
       q.creator_id, q.current_version_no, v.id AS version_id, v.question_type, v.difficulty, v.marks,
       v.negative_marks, v.language, v.content_hash, q.exposure_score, q.exposure_level, q.quality_score,
       q.is_canary, q.created_at, q.updated_at, q.row_version
FROM questions q
JOIN subjects s ON s.id = q.subject_id
JOIN topics   t ON t.id = q.topic_id
JOIN question_versions v ON v.question_id = q.id AND v.version_no = q.current_version_no;

-- 1. Approved question vault (metadata only - never text or keys)
CREATE VIEW v_approved_question_vault WITH (security_invoker = true) AS
SELECT question_code, id AS question_id, version_id, subject_code, subject_name, topic_name, difficulty, marks,
       negative_marks, exposure_score, exposure_level, quality_score, content_hash
FROM v_question_current
WHERE status = 'AVAILABLE_FOR_EXAMINATION' AND NOT is_canary;

-- 2. Reviewer workload
CREATE VIEW v_reviewer_workload WITH (security_invoker = true) AS
SELECT u.id AS reviewer_id, u.full_name, i.name AS institution,
       count(a.id) FILTER (WHERE a.status = 'ASSIGNED')  AS open_assignments,
       count(a.id) FILTER (WHERE a.status = 'COMPLETED') AS completed_reviews,
       count(a.id) FILTER (WHERE a.status = 'ASSIGNED' AND a.due_at < pz_now()) AS overdue,
       count(a.id) AS total_assignments
FROM users u
JOIN user_roles ur ON ur.user_id = u.id JOIN roles r ON r.id = ur.role_id AND r.code = 'REVIEWER'
JOIN institutions i ON i.id = u.institution_id
LEFT JOIN review_assignments a ON a.reviewer_id = u.id
GROUP BY u.id, u.full_name, i.name;

-- 3. Examination overview
CREATE VIEW v_examination_overview WITH (security_invoker = true) AS
SELECT e.id AS examination_id, e.name, e.exam_date, e.status, e.num_questions, e.total_marks, e.auth_threshold,
       (SELECT count(*) FROM candidate_papers c WHERE c.examination_id = e.id) AS candidates,
       (SELECT count(*) FROM candidate_papers c WHERE c.examination_id = e.id AND c.validation_status = 'VALID') AS valid_candidates,
       (SELECT count(*) FROM release_authorizations a WHERE a.examination_id = e.id AND a.decision = 'APPROVE') AS approvals,
       e.selected_paper_id, e.released_at
FROM examinations e;

-- 4. Question exposure
CREATE VIEW v_question_exposure WITH (security_invoker = true) AS
SELECT qc.question_code, qc.id AS question_id, qc.status, qc.subject_code, qc.topic_name, qc.exposure_score,
       qc.exposure_level,
       (SELECT count(DISTINCT l.user_id) FROM question_access_logs l WHERE l.question_id = qc.id AND l.in_scope) AS authorized_viewers,
       (SELECT count(*) FROM question_access_logs l WHERE l.question_id = qc.id AND NOT l.in_scope) AS out_of_scope_accesses,
       (SELECT count(*) FROM security_alerts a WHERE a.question_id = qc.id) AS alerts,
       (SELECT max(h.computed_at) FROM exposure_history h WHERE h.question_id = qc.id) AS last_scored
FROM v_question_current qc;

-- 5. Pending approvals
CREATE VIEW v_pending_approvals WITH (security_invoker = true) AS
SELECT qc.question_code, qc.id AS question_id, qc.status AS current_stage, qc.subject_code, qc.topic_name,
       (SELECT count(*) FROM review_assignments a JOIN review_cycles c ON c.id = a.cycle_id
         WHERE c.question_id = qc.id AND a.status = 'ASSIGNED' AND a.stage = qc.status) AS reviewers_pending,
       (SELECT min(a.due_at) FROM review_assignments a JOIN review_cycles c ON c.id = a.cycle_id
         WHERE c.question_id = qc.id AND a.status = 'ASSIGNED' AND a.stage = qc.status) AS next_due,
       round(extract(epoch FROM (pz_now() - qc.updated_at)) / 86400.0, 1) AS days_in_stage
FROM v_question_current qc
WHERE qc.status IN ('SUBMITTED','IDENTITY_VERIFIED','TECHNICAL_REVIEW','SUBJECT_REVIEW','DIFFICULTY_REVIEW');

-- 6. Security alert summary
CREATE VIEW v_security_alert_summary WITH (security_invoker = true) AS
SELECT alert_type, severity, status, count(*) AS alerts, max(created_at) AS latest, round(avg(risk_score), 1) AS avg_risk
FROM security_alerts GROUP BY alert_type, severity, status;

-- 7. Audit activity (hourly)
CREATE VIEW v_audit_activity WITH (security_invoker = true) AS
SELECT date_trunc('day', a.created_at) AS day, a.event_type, a.severity, count(*) AS events,
       count(DISTINCT a.user_id) AS distinct_users
FROM audit_logs a GROUP BY 1, 2, 3;

-- 8. Candidate paper summary
CREATE VIEW v_candidate_paper_summary WITH (security_invoker = true) AS
SELECT c.id AS paper_id, c.examination_id, e.name AS examination, c.candidate_no, c.algorithm_version, c.validation_status,
       c.is_final, c.integrity_hash, c.created_at,
       (SELECT count(*) FROM paper_questions pq WHERE pq.paper_id = c.id) AS questions,
       (SELECT coalesce(sum(v.marks),0) FROM paper_questions pq JOIN question_versions v ON v.id = pq.question_version_id WHERE pq.paper_id = c.id) AS total_marks,
       (SELECT count(*) FROM paper_validations pv WHERE pv.paper_id = c.id AND pv.passed) AS checks_passed,
       (SELECT count(*) FROM paper_validations pv WHERE pv.paper_id = c.id AND NOT pv.passed) AS checks_failed
FROM candidate_papers c JOIN examinations e ON e.id = c.examination_id;

-- ------------------------------------------------------------------ materialized views
CREATE MATERIALIZED VIEW mv_exam_statistics AS
SELECT e.id AS examination_id, e.name, e.status, e.num_questions,
       count(DISTINCT c.id) AS candidates,
       count(DISTINCT c.id) FILTER (WHERE c.validation_status = 'VALID')   AS valid_candidates,
       count(DISTINCT c.id) FILTER (WHERE c.validation_status = 'FLAGGED') AS flagged_candidates,
       count(DISTINCT c.id) FILTER (WHERE c.validation_status = 'INVALID') AS invalid_candidates,
       count(DISTINCT ra.id) FILTER (WHERE ra.decision = 'APPROVE') AS approvals
FROM examinations e
LEFT JOIN candidate_papers c ON c.examination_id = e.id
LEFT JOIN release_authorizations ra ON ra.examination_id = e.id
GROUP BY e.id, e.name, e.status, e.num_questions;
CREATE UNIQUE INDEX mv_exam_statistics_pk ON mv_exam_statistics (examination_id);

CREATE MATERIALIZED VIEW mv_reviewer_performance AS
SELECT u.id AS reviewer_id, u.full_name,
       count(rr.id) AS reviews_done,
       count(rr.id) FILTER (WHERE rr.decision = 'APPROVE') AS approvals,
       count(rr.id) FILTER (WHERE rr.decision = 'REJECT')  AS rejections,
       count(rr.id) FILTER (WHERE rr.decision = 'REQUEST_CHANGES') AS change_requests,
       round(avg(extract(epoch FROM (rr.submitted_at - a.assigned_at)) / 3600.0)::numeric, 2) AS avg_turnaround_hours
FROM users u
JOIN user_roles ur ON ur.user_id = u.id JOIN roles r ON r.id = ur.role_id AND r.code = 'REVIEWER'
LEFT JOIN review_assignments a ON a.reviewer_id = u.id
LEFT JOIN review_records rr ON rr.assignment_id = a.id
GROUP BY u.id, u.full_name;
CREATE UNIQUE INDEX mv_reviewer_performance_pk ON mv_reviewer_performance (reviewer_id);

CREATE MATERIALIZED VIEW mv_subject_question_distribution AS
SELECT s.code AS subject_code, s.name AS subject_name, q.status, v.difficulty, count(*) AS questions
FROM questions q
JOIN subjects s ON s.id = q.subject_id
JOIN question_versions v ON v.question_id = q.id AND v.version_no = q.current_version_no
WHERE NOT q.is_canary
GROUP BY s.code, s.name, q.status, v.difficulty;

CREATE MATERIALIZED VIEW mv_monthly_security_events AS
SELECT date_trunc('month', created_at)::date AS month, alert_type, severity, count(*) AS alerts
FROM security_alerts GROUP BY 1, 2, 3;

CREATE MATERIALIZED VIEW mv_question_exposure_analytics AS
SELECT s.code AS subject_code, q.exposure_level, count(*) AS questions,
       round(avg(q.exposure_score), 2) AS avg_score, max(q.exposure_score) AS max_score
FROM questions q JOIN subjects s ON s.id = q.subject_id WHERE NOT q.is_canary
GROUP BY s.code, q.exposure_level;
