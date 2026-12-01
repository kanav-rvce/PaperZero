-- =====================================================================
-- PaperZero :: security.sql -- GRANTs, column privileges and Row-Level Security (run LAST)
-- Principle: no role has INSERT/UPDATE/DELETE on any table. All writes go through SECURITY DEFINER
-- functions that enforce business rules; reads are limited by GRANT (columns) + RLS (rows).
-- =====================================================================
SET ROLE paperzero_owner;
SET search_path = public;

-- ---------------------------------------------------------------- scope helpers used by RLS
CREATE OR REPLACE FUNCTION can_view_question(p_q bigint) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER AS $$
  SELECT EXISTS (SELECT 1 FROM questions q WHERE q.id = p_q AND (q.creator_id = current_app_user() OR EXISTS (
      SELECT 1 FROM review_cycles c JOIN review_assignments a ON a.cycle_id = c.id
       WHERE c.question_id = q.id AND a.reviewer_id = current_app_user()
         AND (a.status = 'COMPLETED' OR (a.status = 'ASSIGNED' AND a.stage = q.status))))) $$;

CREATE OR REPLACE FUNCTION can_view_version(p_v bigint) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER AS $$
  SELECT EXISTS (SELECT 1 FROM question_versions v JOIN questions q ON q.id = v.question_id
     WHERE v.id = p_v AND (q.creator_id = current_app_user() OR EXISTS (
       SELECT 1 FROM review_cycles c JOIN review_assignments a ON a.cycle_id = c.id
        WHERE c.version_id = v.id AND a.reviewer_id = current_app_user()
          AND (a.status = 'COMPLETED' OR (a.status = 'ASSIGNED' AND a.stage = q.status))))) $$;

-- Setter feedback: the creator may read reviewer decisions on their own questions, WITHOUT reviewer identity.
CREATE OR REPLACE FUNCTION setter_feedback(p_question bigint, p_user bigint)
RETURNS TABLE (stage text, decision text, comments text, rejection_reason text, technical_observations text, submitted_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER AS $$
  SELECT a.stage, rr.decision, rr.comments, rr.rejection_reason, rr.technical_observations, rr.submitted_at
  FROM review_records rr JOIN review_assignments a ON a.id = rr.assignment_id JOIN review_cycles c ON c.id = a.cycle_id
  JOIN questions q ON q.id = c.question_id
  WHERE q.id = p_question AND q.creator_id = p_user ORDER BY rr.submitted_at $$;

CREATE OR REPLACE FUNCTION update_alert_status(p_alert bigint, p_status text, p_actor bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  PERFORM set_actor(p_actor);
  UPDATE security_alerts SET status = p_status,
         resolved_by = CASE WHEN p_status IN ('RESOLVED','FALSE_POSITIVE') THEN p_actor END,
         resolved_at = CASE WHEN p_status IN ('RESOLVED','FALSE_POSITIVE') THEN pz_now() END
   WHERE id = p_alert;
  IF NOT FOUND THEN RAISE EXCEPTION 'PZ: alert % not found', p_alert; END IF;
END $$;

CREATE OR REPLACE FUNCTION issue_canary_token(p_token text, p_type text, p_version bigint, p_question bigint, p_user bigint)
RETURNS bigint LANGUAGE sql SECURITY DEFINER AS $$
  INSERT INTO canary_tokens (token, token_type, version_id, question_id, issued_to) VALUES (p_token, p_type, p_version, p_question, p_user) RETURNING id $$;

CREATE OR REPLACE FUNCTION report_canary_leak(p_token text, p_context jsonb, p_actor bigint) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE c canary_tokens%ROWTYPE;
BEGIN
  SELECT * INTO c FROM canary_tokens WHERE token = p_token FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'PZ: unknown token'; END IF;
  UPDATE canary_tokens SET triggered_at = coalesce(triggered_at, pz_now()), trigger_context = p_context WHERE id = c.id;
  RETURN raise_alert('WATERMARK_LEAK', 'CRITICAL', c.issued_to, c.question_id, 100,
         'A watermark token issued to this user was observed outside the platform', p_context || jsonb_build_object('token_id', c.id), 0);
END $$;
DO $$ DECLARE f record; BEGIN
  FOR f IN SELECT p.oid::regprocedure sig FROM pg_proc p WHERE p.pronamespace='public'::regnamespace AND p.prosecdef
           AND p.proname IN ('can_view_question','can_view_version','setter_feedback','update_alert_status','issue_canary_token','report_canary_leak') LOOP
    EXECUTE format('ALTER FUNCTION %s SET search_path = public, pg_temp', f.sig);
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION record_randomization(p_purpose text, p_etype text, p_eid bigint, p_method text, p_commitments jsonb,
        p_seed_hash text, p_sealed text, p_candidates jsonb, p_result jsonb, p_proof jsonb, p_user bigint) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE v_id bigint;
BEGIN
  PERFORM set_actor(p_user);
  INSERT INTO randomization_records (purpose, entity_type, entity_id, method, commitments, combined_seed_hash, sealed_seed,
                                     candidates, result, proof, created_by)
  VALUES (p_purpose, p_etype, p_eid, p_method, p_commitments, p_seed_hash, p_sealed, p_candidates, p_result, p_proof, p_user)
  RETURNING id INTO v_id;
  PERFORM log_audit_event(p_user, 'RANDOMIZATION_RECORDED', 'randomization_record', v_id::text, 'NOTICE',
          jsonb_build_object('purpose', p_purpose, 'entity_id', p_eid, 'seed_hash', p_seed_hash));
  RETURN v_id;
END $$;

CREATE OR REPLACE FUNCTION store_risk_score(p_user bigint, p_score numeric, p_level text, p_factors jsonb) RETURNS bigint
LANGUAGE sql SECURITY DEFINER AS $$
  INSERT INTO insider_risk_scores (user_id, score, level, factors) VALUES (p_user, p_score, p_level, p_factors) RETURNING id $$;

CREATE OR REPLACE FUNCTION set_quality_score(p_question bigint, p_score numeric) RETURNS void
LANGUAGE sql SECURITY DEFINER AS $$ UPDATE questions SET quality_score = p_score WHERE id = p_question $$;

CREATE OR REPLACE FUNCTION record_ai_finding(p_version bigint, p_service text, p_verdict text, p_detail jsonb) RETURNS void
LANGUAGE sql SECURITY DEFINER AS $$
  INSERT INTO question_ai_findings (version_id, service, verdict, detail) VALUES (p_version, p_service, p_verdict, p_detail) $$;

CREATE OR REPLACE FUNCTION add_reviewer_relationship(p_a bigint, p_b bigint, p_type text) RETURNS void
LANGUAGE sql SECURITY DEFINER AS $$
  INSERT INTO reviewer_relationships (user_a, user_b, relationship_type) VALUES (least(p_a,p_b), greatest(p_a,p_b), p_type) ON CONFLICT DO NOTHING $$;

CREATE OR REPLACE FUNCTION touch_login(p_user bigint, p_success boolean) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE v_failed int;
BEGIN
  IF p_success THEN
    UPDATE users SET failed_attempts = 0, last_login_at = pz_now() WHERE id = p_user; RETURN 0;
  END IF;
  UPDATE users SET failed_attempts = failed_attempts + 1,
         status = CASE WHEN failed_attempts + 1 >= 5 AND status = 'ACTIVE' THEN 'LOCKED' ELSE status END
   WHERE id = p_user RETURNING failed_attempts INTO v_failed;
  RETURN v_failed;
END $$;

CREATE OR REPLACE FUNCTION update_user(p_user bigint, p_actor bigint, p_name text, p_status text, p_expected_version int) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE v_ver int;
BEGIN
  PERFORM set_actor(p_actor);
  IF NOT user_has_role(p_actor, 'ADMIN') THEN RAISE EXCEPTION 'PZ: only administrators manage users'; END IF;
  SELECT row_version INTO v_ver FROM users WHERE id = p_user FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'PZ: user % not found', p_user; END IF;
  IF p_expected_version IS NOT NULL AND v_ver <> p_expected_version THEN
    RAISE EXCEPTION 'PZ: stale update (optimistic lock): user changed since you loaded it' USING ERRCODE = '40001';
  END IF;
  UPDATE users SET full_name = coalesce(p_name, full_name), status = coalesce(p_status, status),
         failed_attempts = CASE WHEN p_status = 'ACTIVE' THEN 0 ELSE failed_attempts END,
         updated_at = pz_now(), row_version = row_version + 1 WHERE id = p_user;
  PERFORM log_audit_event(p_actor, 'USER_UPDATED', 'user', p_user::text, 'NOTICE', jsonb_build_object('status', p_status, 'name_changed', p_name IS NOT NULL));
  RETURN v_ver + 1;
END $$;
ALTER FUNCTION update_user(bigint,bigint,text,text,int) SET search_path = public, pg_temp;

DO $$ DECLARE f record; BEGIN
  FOR f IN SELECT p.oid::regprocedure sig FROM pg_proc p WHERE p.pronamespace='public'::regnamespace AND p.prosecdef
           AND p.proname IN ('record_randomization','store_risk_score','set_quality_score','record_ai_finding','add_reviewer_relationship','touch_login') LOOP
    EXECUTE format('ALTER FUNCTION %s SET search_path = public, pg_temp', f.sig);
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION exam_paper_hash(p_exam bigint) RETURNS text LANGUAGE sql STABLE SECURITY DEFINER AS $$
  SELECT c.integrity_hash FROM examinations e JOIN candidate_papers c ON c.id = e.selected_paper_id WHERE e.id = p_exam $$;
ALTER FUNCTION exam_paper_hash(bigint) SET search_path = public, pg_temp;

-- ---------------------------------------------------------------- function privileges
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pz_now(), current_app_user(), setting_json(text), exposure_level_for(numeric),
  compute_audit_hash(text,bigint,bigint,text,text,text,timestamptz,jsonb), compute_block_hash(int,text,text,bigint,bigint,int),
  compute_content_hash(text,text,text,numeric,numeric,text,jsonb,text), can_view_question(bigint), can_view_version(bigint),
  user_has_role(bigint,text) TO PUBLIC;

GRANT EXECUTE ON FUNCTION create_question(bigint,bigint,bigint,text,text,text,numeric,numeric,text,jsonb,text,text,text,text[],boolean),
  create_question_version(bigint,bigint,int,text,text,text,numeric,numeric,text,jsonb,text,text,text,text),
  submit_question(bigint,bigint), setter_feedback(bigint,bigint) TO paperzero_setter;
GRANT EXECUTE ON FUNCTION submit_review(bigint,bigint,text,text,text,text,text), approve_question(bigint,bigint,text,text),
  reject_question(bigint,bigint,text,text,text), reviewer_answer_ciphertext(bigint,bigint) TO paperzero_reviewer;
GRANT EXECUTE ON FUNCTION verify_question_identity(bigint,bigint), assign_reviewers(bigint,jsonb,bigint,bigint,int,int),
  reassign_reviewer(bigint,bigint,text,bigint), release_to_vault(bigint,bigint,boolean), set_question_status(bigint,bigint,text,text),
  update_question_exposure(bigint), refresh_all_exposure(), create_examination(text,timestamptz,int,numeric,int,boolean,numeric,int,int,int,timestamptz,bigint),
  set_blueprint(bigint,jsonb,bigint), create_candidate_paper(bigint,int,text,bigint[],bigint), run_paper_constraint_validation(bigint),
  record_paper_validation(bigint,text,boolean,jsonb), finalize_paper_status(bigint), select_final_paper(bigint,bigint,bigint,bigint),
  register_release_package(bigint,bigint,bytea,bytea,jsonb,bigint), create_user(text,text,text,text,bigint,text[],text,text,bigint),
  refresh_materialized_views(), validate_blueprint(bigint), issue_canary_token(text,text,bigint,bigint,bigint),
  report_canary_leak(text,jsonb,bigint) TO paperzero_admin;
GRANT EXECUTE ON FUNCTION verify_audit_chain(bigint,bigint), verify_ledger(), seal_ledger_block(), generate_merkle_root(bigint,bigint),
  generate_exam_statistics(bigint), update_alert_status(bigint,text,bigint), app_log_event(bigint,text,text,text,text,jsonb),
  record_question_access(bigint,bigint,bigint,text,uuid,text,int)
  TO paperzero_admin, paperzero_auditor;
GRANT EXECUTE ON FUNCTION app_log_event(bigint,text,text,text,text,jsonb), record_question_access(bigint,bigint,bigint,text,uuid,text,int)
  TO paperzero_setter, paperzero_reviewer, paperzero_release_authority;
GRANT EXECUTE ON FUNCTION authorize_release(bigint,bigint,text,text,text), execute_release(bigint,bigint),
  generate_exam_statistics(bigint) TO paperzero_release_authority;
GRANT EXECUTE ON FUNCTION execute_release(bigint,bigint) TO paperzero_admin;
GRANT EXECUTE ON FUNCTION verify_audit_chain(bigint,bigint), verify_ledger(), generate_exam_statistics(bigint), recompute_version_hash(bigint) TO paperzero_readonly;
GRANT EXECUTE ON FUNCTION recompute_version_hash(bigint) TO paperzero_admin, paperzero_auditor;   -- returns only a digest, never content
GRANT EXECUTE ON FUNCTION record_randomization(text,text,bigint,text,jsonb,text,text,jsonb,jsonb,jsonb,bigint),
  store_risk_score(bigint,numeric,text,jsonb), record_ai_finding(bigint,text,text,jsonb), add_reviewer_relationship(bigint,bigint,text)
  TO paperzero_admin, paperzero_auditor;
GRANT EXECUTE ON FUNCTION update_user(bigint,bigint,text,text,int) TO paperzero_admin;
GRANT EXECUTE ON FUNCTION exam_paper_hash(bigint) TO paperzero_admin, paperzero_auditor, paperzero_release_authority, paperzero_readonly;
-- Owner-only (no grant): touch_login, set_quality_score, log_audit_event, raise_alert, system_answer_ciphertext, _insert_version,
--   compute_exposure_components, set_actor

-- ---------------------------------------------------------------- table / column privileges
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
  FOREACH r IN ARRAY ARRAY['paperzero_admin','paperzero_setter','paperzero_reviewer','paperzero_auditor','paperzero_release_authority','paperzero_readonly'] LOOP
    EXECUTE format('GRANT SELECT ON subjects, topics, institutions, roles, exam_centres, question_state_transitions TO %I', r);
  END LOOP;
END $$;
GRANT SELECT ON system_settings TO paperzero_admin, paperzero_auditor, paperzero_readonly;

-- users: never the password hash. Setters/reviewers see only themselves (RLS) -> blind review.
GRANT SELECT (id, username, email, full_name, institution_id, status, failed_attempts, last_login_at, created_at, updated_at, row_version)
  ON users TO paperzero_admin, paperzero_auditor, paperzero_readonly, paperzero_release_authority, paperzero_setter, paperzero_reviewer;
GRANT SELECT ON user_roles TO paperzero_admin, paperzero_auditor, paperzero_readonly, paperzero_release_authority, paperzero_setter, paperzero_reviewer;
GRANT SELECT (id, user_id, credential_type, public_key, fingerprint, created_at, revoked_at) ON security_credentials TO paperzero_admin, paperzero_auditor;
GRANT SELECT (id, user_id, ip_address, device_fingerprint, location, created_at, expires_at, revoked_at) ON authentication_sessions
  TO paperzero_admin, paperzero_auditor, paperzero_readonly;

-- questions
GRANT SELECT ON questions TO paperzero_admin, paperzero_auditor, paperzero_readonly, paperzero_release_authority, paperzero_setter, paperzero_reviewer;
GRANT SELECT (id, question_id, version_no, question_type, difficulty, marks, negative_marks, language, content_hash, signature, change_note, created_by, created_at)
  ON question_versions TO paperzero_admin, paperzero_auditor, paperzero_readonly;                 -- NO question_text
GRANT SELECT (id, question_id, version_no, question_text, question_type, difficulty, marks, negative_marks, language, content_hash, signature, change_note, created_at)
  ON question_versions TO paperzero_reviewer;                                                      -- NO created_by (blind review)
GRANT SELECT ON question_versions TO paperzero_setter;
GRANT SELECT ON question_options TO paperzero_setter, paperzero_reviewer;                          -- admins never see option text
GRANT SELECT ON question_tags TO paperzero_admin, paperzero_auditor, paperzero_readonly, paperzero_setter, paperzero_reviewer;
-- question_answer_keys: no grants at all.
GRANT SELECT ON question_approvals, question_ai_findings, workflow_events, exposure_history TO paperzero_admin, paperzero_auditor, paperzero_readonly;

-- reviews
GRANT SELECT ON review_cycles, review_assignments TO paperzero_admin, paperzero_auditor, paperzero_readonly, paperzero_reviewer;
GRANT SELECT ON review_records TO paperzero_auditor, paperzero_reviewer;
GRANT SELECT (id, assignment_id, decision, submitted_at) ON review_records TO paperzero_admin, paperzero_readonly;   -- no confidential comments
GRANT SELECT ON reviewer_relationships TO paperzero_admin, paperzero_auditor, paperzero_readonly;

-- security / audit
GRANT SELECT ON audit_logs, merkle_roots, ledger_blocks, security_alerts, insider_risk_scores, matview_refresh_log
  TO paperzero_admin, paperzero_auditor, paperzero_readonly;
GRANT SELECT ON question_access_logs TO paperzero_admin, paperzero_auditor, paperzero_readonly, paperzero_setter, paperzero_reviewer;
GRANT SELECT ON canary_tokens TO paperzero_admin, paperzero_auditor;
GRANT SELECT (id, purpose, entity_type, entity_id, method, commitments, combined_seed_hash, candidates, result, proof, created_by, created_at)
  ON randomization_records TO paperzero_admin, paperzero_auditor, paperzero_readonly;               -- NO sealed_seed

-- examinations
GRANT SELECT ON examinations, exam_blueprints, release_authorizations TO paperzero_admin, paperzero_auditor, paperzero_readonly, paperzero_release_authority;
GRANT SELECT ON candidate_papers, paper_questions, paper_validations TO paperzero_admin, paperzero_auditor, paperzero_readonly;
GRANT SELECT (id, examination_id, paper_id, centre_id, package_hash, key_commitments, threshold, status, created_at, released_at)
  ON release_packages TO paperzero_admin, paperzero_auditor, paperzero_readonly, paperzero_release_authority;   -- NO ciphertext

-- views & materialized views
GRANT SELECT ON v_approved_question_vault, v_reviewer_workload, v_examination_overview, v_question_exposure,
  v_pending_approvals, v_security_alert_summary, v_audit_activity, v_candidate_paper_summary, v_question_current,
  mv_exam_statistics, mv_reviewer_performance, mv_subject_question_distribution, mv_monthly_security_events,
  mv_question_exposure_analytics TO paperzero_admin, paperzero_auditor, paperzero_readonly;
GRANT SELECT ON v_question_current TO paperzero_release_authority, paperzero_setter;
GRANT SELECT (id, question_code, public_id, status, subject_id, subject_code, subject_name, topic_id, topic_name,
  current_version_no, version_id, question_type, difficulty, marks, negative_marks, language, content_hash, created_at, updated_at)
  ON v_question_current TO paperzero_reviewer;                                                    -- no creator_id / scores
GRANT SELECT ON v_examination_overview TO paperzero_release_authority;

-- ---------------------------------------------------------------- Row-Level Security
ALTER TABLE users                ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_roles           ENABLE ROW LEVEL SECURITY;
ALTER TABLE questions            ENABLE ROW LEVEL SECURITY;
ALTER TABLE question_versions    ENABLE ROW LEVEL SECURITY;
ALTER TABLE question_options     ENABLE ROW LEVEL SECURITY;
ALTER TABLE question_tags        ENABLE ROW LEVEL SECURITY;
ALTER TABLE review_cycles        ENABLE ROW LEVEL SECURITY;
ALTER TABLE review_assignments   ENABLE ROW LEVEL SECURITY;
ALTER TABLE review_records       ENABLE ROW LEVEL SECURITY;
ALTER TABLE question_access_logs ENABLE ROW LEVEL SECURITY;

-- "privileged" roles see every row of the metadata tables (column grants still hide secrets)
DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['users','user_roles','questions','question_versions','question_tags','review_cycles',
                           'review_assignments','review_records','question_access_logs'] LOOP
    EXECUTE format('CREATE POLICY rls_privileged ON %I FOR SELECT TO paperzero_admin, paperzero_auditor, paperzero_readonly USING (true)', t);
  END LOOP;
END $$;
CREATE POLICY rls_privileged_users ON users       FOR SELECT TO paperzero_release_authority USING (true);
CREATE POLICY rls_privileged_ur    ON user_roles  FOR SELECT TO paperzero_release_authority USING (true);
CREATE POLICY rls_privileged_q     ON questions   FOR SELECT TO paperzero_release_authority USING (true);

CREATE POLICY rls_self_users ON users      FOR SELECT TO paperzero_setter, paperzero_reviewer USING (id = current_app_user());
CREATE POLICY rls_self_ur    ON user_roles FOR SELECT TO paperzero_setter, paperzero_reviewer USING (user_id = current_app_user());

CREATE POLICY rls_q_scope   ON questions         FOR SELECT TO paperzero_setter, paperzero_reviewer USING (can_view_question(id));
CREATE POLICY rls_v_scope   ON question_versions FOR SELECT TO paperzero_setter, paperzero_reviewer USING (can_view_version(id));
CREATE POLICY rls_o_scope   ON question_options  FOR SELECT TO paperzero_setter, paperzero_reviewer USING (can_view_version(version_id));
CREATE POLICY rls_t_scope   ON question_tags     FOR SELECT TO paperzero_setter, paperzero_reviewer USING (can_view_question(question_id));

CREATE POLICY rls_assign_own ON review_assignments FOR SELECT TO paperzero_reviewer USING (reviewer_id = current_app_user());
CREATE POLICY rls_cycle_own  ON review_cycles FOR SELECT TO paperzero_reviewer USING (
  EXISTS (SELECT 1 FROM review_assignments a WHERE a.cycle_id = review_cycles.id AND a.reviewer_id = current_app_user()));
CREATE POLICY rls_record_own ON review_records FOR SELECT TO paperzero_reviewer USING (
  EXISTS (SELECT 1 FROM review_assignments a WHERE a.id = review_records.assignment_id AND a.reviewer_id = current_app_user()));
CREATE POLICY rls_qal_own    ON question_access_logs FOR SELECT TO paperzero_setter, paperzero_reviewer USING (user_id = current_app_user());

-- Materialized views cannot carry RLS; they are aggregates and granted above only to admin/auditor/readonly.
ANALYZE;
