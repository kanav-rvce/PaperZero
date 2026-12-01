-- =====================================================================
-- PaperZero :: indexes.sql -- every index has a stated access path (see docs/database_design.md).
-- PK / UNIQUE constraints already create their own indexes and are not repeated here.
-- =====================================================================
SET ROLE paperzero_owner;
SET search_path = public;

-- FK-side indexes (PostgreSQL does not create these automatically; joins/RESTRICT checks scan them)
CREATE INDEX idx_questions_subject_id      ON questions (subject_id);
CREATE INDEX idx_questions_topic_id        ON questions (topic_id);
CREATE INDEX idx_questions_creator_id      ON questions (creator_id);
-- Paper-assembly pool query: WHERE status = 'AVAILABLE_FOR_EXAMINATION' AND subject_id = ?
CREATE INDEX idx_questions_status_subject  ON questions (status, subject_id);
-- Partial index: the vault is small relative to the table and is hit by every generation run.
CREATE INDEX idx_questions_vault_exposure  ON questions (exposure_score) WHERE status = 'AVAILABLE_FOR_EXAMINATION';
CREATE INDEX idx_qversions_difficulty      ON question_versions (difficulty, question_id);
CREATE INDEX idx_qversions_created_by      ON question_versions (created_by);
CREATE INDEX idx_qversions_content_hash    ON question_versions (content_hash);

CREATE INDEX idx_qal_question_id           ON question_access_logs (question_id);
-- sliding-window burst detection: WHERE user_id = ? AND accessed_at BETWEEN ? AND ?
CREATE INDEX idx_qal_user_time             ON question_access_logs (user_id, accessed_at);
CREATE INDEX idx_qal_out_of_scope          ON question_access_logs (user_id, question_id) WHERE NOT in_scope;

CREATE INDEX idx_audit_created_at          ON audit_logs (created_at);
CREATE INDEX idx_audit_user_time           ON audit_logs (user_id, created_at);
CREATE INDEX idx_audit_entity              ON audit_logs (entity_type, entity_id);
CREATE INDEX idx_audit_event_type          ON audit_logs (event_type, created_at);
CREATE INDEX idx_audit_metadata_gin        ON audit_logs USING gin (metadata jsonb_path_ops);

CREATE INDEX idx_assign_reviewer_status    ON review_assignments (reviewer_id, status);
CREATE INDEX idx_assign_cycle              ON review_assignments (cycle_id, stage);
CREATE INDEX idx_cycles_question           ON review_cycles (question_id);
CREATE INDEX idx_records_submitted         ON review_records (submitted_at);

CREATE INDEX idx_papers_exam_status        ON candidate_papers (examination_id, validation_status);
CREATE INDEX idx_pq_version                ON paper_questions (question_version_id);
CREATE INDEX idx_pv_paper                  ON paper_validations (paper_id, validator, id DESC);
CREATE INDEX idx_blueprints_exam           ON exam_blueprints (examination_id);

CREATE INDEX idx_alerts_status_sev         ON security_alerts (status, severity);
CREATE INDEX idx_alerts_user               ON security_alerts (user_id);
CREATE INDEX idx_alerts_question           ON security_alerts (question_id);
CREATE INDEX idx_alerts_created            ON security_alerts (created_at);
CREATE INDEX idx_exposure_hist_q           ON exposure_history (question_id, computed_at DESC);
CREATE INDEX idx_workflow_entity           ON workflow_events (entity_type, entity_id, created_at);
CREATE INDEX idx_user_roles_role           ON user_roles (role_id);
CREATE INDEX idx_sessions_user             ON authentication_sessions (user_id, created_at);
CREATE INDEX idx_sessions_active           ON authentication_sessions (expires_at) WHERE revoked_at IS NULL;
CREATE INDEX idx_ai_findings_version       ON question_ai_findings (version_id, service);
CREATE INDEX idx_canary_question           ON canary_tokens (question_id);
CREATE INDEX idx_insider_user_time         ON insider_risk_scores (user_id, computed_at DESC);
ANALYZE;
