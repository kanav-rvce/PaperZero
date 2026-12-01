-- =====================================================================
-- PaperZero :: triggers.sql
-- Integrity rules enforced INSIDE the database (cannot be bypassed by the API or frontend).
--  T1 question/version audit          T4 access monitoring
--  T2 version immutability            T5 approval-integrity & state-machine
--  T3 review workflow                 T6 audit protection (+ hash chain)
-- plus examination/authorization guards. Recursion is avoided because every audit trigger
-- only INSERTs into audit_logs/workflow_events (never UPDATEs the table that fired it).
-- =====================================================================
SET ROLE paperzero_owner;
SET search_path = public;

-- ====================================================== T6  audit chain + protection
CREATE OR REPLACE FUNCTION audit_logs_before_insert() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE v_prev text;
BEGIN
  PERFORM pg_advisory_xact_lock(727001);                  -- serialise: id order == chain order == commit order
  NEW.id := nextval('audit_logs_id_seq');
  SELECT event_hash INTO v_prev FROM audit_logs ORDER BY id DESC LIMIT 1;
  NEW.created_at := pz_now();
  NEW.prev_hash  := coalesce(v_prev, repeat('0', 64));
  NEW.event_hash := compute_audit_hash(NEW.prev_hash, NEW.id, NEW.user_id, NEW.event_type, NEW.entity_type,
                                       NEW.entity_id, NEW.created_at, NEW.metadata);
  RETURN NEW;
END $$;
CREATE TRIGGER trg_audit_chain BEFORE INSERT ON audit_logs FOR EACH ROW EXECUTE FUNCTION audit_logs_before_insert();

-- Generic append-only guard (UPDATE / DELETE / TRUNCATE are all refused, even for the owner).
CREATE OR REPLACE FUNCTION append_only_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'PZ: % is append-only; % is not permitted', TG_TABLE_NAME, TG_OP USING ERRCODE = 'insufficient_privilege';
END $$;

DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['audit_logs','merkle_roots','ledger_blocks','workflow_events','release_authorizations',
                           'question_approvals','paper_questions','paper_validations','randomization_records',
                           'exposure_history','question_options','question_answer_keys','question_versions',
                           'review_records'] LOOP
    EXECUTE format('CREATE TRIGGER trg_%1$s_append_only BEFORE UPDATE OR DELETE ON %1$I FOR EACH ROW EXECUTE FUNCTION append_only_guard()', t);
    EXECUTE format('CREATE TRIGGER trg_%1$s_no_truncate BEFORE TRUNCATE ON %1$I FOR EACH STATEMENT EXECUTE FUNCTION append_only_guard()', t);
  END LOOP;
END $$;

-- ====================================================== T2 (message for version immutability)
-- question_versions uses the generic guard above; this explicit wrapper gives a clearer message first.
CREATE OR REPLACE FUNCTION question_version_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'PZ: question version % is immutable; create a new version instead', OLD.id USING ERRCODE = 'insufficient_privilege';
END $$;
CREATE TRIGGER trg_a_question_versions_immutable BEFORE UPDATE OR DELETE ON question_versions
  FOR EACH ROW EXECUTE FUNCTION question_version_immutable();    -- 'a_' sorts before the generic guard

-- ====================================================== state machine / approval integrity (T5)
CREATE OR REPLACE FUNCTION questions_before_insert() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status <> 'DRAFT' THEN RAISE EXCEPTION 'PZ: a question must be created in DRAFT status'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_questions_bi BEFORE INSERT ON questions FOR EACH ROW EXECUTE FUNCTION questions_before_insert();

CREATE OR REPLACE FUNCTION questions_before_update() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_vid bigint; v_stages int; v_assign int;
BEGIN
  IF NEW.id <> OLD.id OR NEW.creator_id <> OLD.creator_id OR NEW.public_id <> OLD.public_id
     OR NEW.subject_id <> OLD.subject_id OR NEW.topic_id <> OLD.topic_id THEN
    RAISE EXCEPTION 'PZ: question identity (id, creator, subject, topic) is immutable';
  END IF;
  IF NEW.status IS DISTINCT FROM OLD.status THEN
    IF NOT EXISTS (SELECT 1 FROM question_state_transitions WHERE from_state = OLD.status AND to_state = NEW.status) THEN
      RAISE EXCEPTION 'PZ: illegal question transition % -> %', OLD.status, NEW.status;
    END IF;
    SELECT id INTO v_vid FROM question_versions WHERE question_id = NEW.id AND version_no = NEW.current_version_no;
    IF NEW.status = 'TECHNICAL_REVIEW' THEN
      SELECT count(DISTINCT a.stage) INTO v_stages FROM review_assignments a JOIN review_cycles c ON c.id = a.cycle_id
       WHERE c.version_id = v_vid AND a.status = 'ASSIGNED';
      IF v_stages < 3 THEN RAISE EXCEPTION 'PZ: review cycle with all three stages assigned is required'; END IF;
    END IF;
    IF NEW.status IN ('APPROVED','AVAILABLE_FOR_EXAMINATION') THEN     -- also covers QUARANTINED -> AVAILABLE
      SELECT count(*) INTO v_stages FROM question_approvals WHERE version_id = v_vid;
      IF v_stages < 3 THEN
        RAISE EXCEPTION 'PZ: question cannot be % without technical, subject and difficulty approval of its current version (have %)', NEW.status, v_stages;
      END IF;
    END IF;
    IF NEW.status = 'AVAILABLE_FOR_EXAMINATION' AND OLD.status = 'QUARANTINED' AND NEW.exposure_level = 'CRITICAL' THEN
      RAISE EXCEPTION 'PZ: a CRITICAL-exposure question cannot be restored from quarantine';
    END IF;
    NEW.row_version := OLD.row_version + 1;
  END IF;
  IF NEW.current_version_no IS DISTINCT FROM OLD.current_version_no THEN
    IF NEW.current_version_no <> OLD.current_version_no + 1 THEN RAISE EXCEPTION 'PZ: version numbers must increase by one'; END IF;
    NEW.row_version := OLD.row_version + 1;
  END IF;
  NEW.updated_at := pz_now();
  RETURN NEW;
END $$;
CREATE TRIGGER trg_questions_bu BEFORE UPDATE ON questions FOR EACH ROW EXECUTE FUNCTION questions_before_update();

-- ====================================================== T1 question audit
CREATE OR REPLACE FUNCTION questions_audit() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM log_audit_event(NULL, 'QUESTION_CREATED', 'question', NEW.id::text, 'INFO',
            jsonb_build_object('public_id', NEW.public_id, 'subject_id', NEW.subject_id, 'topic_id', NEW.topic_id, 'creator_id', NEW.creator_id));
    INSERT INTO workflow_events (entity_type, entity_id, from_state, to_state, actor_id, note)
    VALUES ('question', NEW.id, NULL, NEW.status, current_app_user(), 'created');
  ELSIF NEW.status IS DISTINCT FROM OLD.status THEN
    PERFORM log_audit_event(NULL, 'QUESTION_STATUS_CHANGED', 'question', NEW.id::text,
            CASE WHEN NEW.status IN ('QUARANTINED','REJECTED') THEN 'WARNING' ELSE 'INFO' END,
            jsonb_build_object('from', OLD.status, 'to', NEW.status));
    INSERT INTO workflow_events (entity_type, entity_id, from_state, to_state, actor_id)
    VALUES ('question', NEW.id, OLD.status, NEW.status, current_app_user());
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER trg_questions_audit_ins AFTER INSERT ON questions FOR EACH ROW EXECUTE FUNCTION questions_audit();
CREATE TRIGGER trg_questions_audit_upd AFTER UPDATE OF status ON questions
  FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status) EXECUTE FUNCTION questions_audit();

CREATE OR REPLACE FUNCTION question_versions_audit() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  PERFORM log_audit_event(NEW.created_by, 'QUESTION_VERSION_CREATED', 'question_version', NEW.id::text, 'INFO',
          jsonb_build_object('question_id', NEW.question_id, 'version_no', NEW.version_no, 'content_hash', NEW.content_hash));
  RETURN NULL;
END $$;
CREATE TRIGGER trg_question_versions_audit AFTER INSERT ON question_versions FOR EACH ROW EXECUTE FUNCTION question_versions_audit();

-- ====================================================== assignment conflict checks
CREATE OR REPLACE FUNCTION review_assignments_before_insert() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE v_creator bigint; v_cinst bigint; v_rinst bigint; v_cap int; v_open int; v_status text;
BEGIN
  SELECT q.creator_id, u.institution_id INTO v_creator, v_cinst
    FROM review_cycles c JOIN questions q ON q.id = c.question_id JOIN users u ON u.id = q.creator_id WHERE c.id = NEW.cycle_id;
  IF NOT user_has_role(NEW.reviewer_id, 'REVIEWER') THEN RAISE EXCEPTION 'PZ: user % does not hold the REVIEWER role', NEW.reviewer_id; END IF;
  SELECT institution_id, status INTO v_rinst, v_status FROM users WHERE id = NEW.reviewer_id;
  IF v_status <> 'ACTIVE' THEN RAISE EXCEPTION 'PZ: reviewer % is not ACTIVE', NEW.reviewer_id; END IF;
  IF NEW.reviewer_id = v_creator THEN RAISE EXCEPTION 'PZ: conflict of interest: a creator cannot review their own question'; END IF;
  IF v_rinst = v_cinst THEN RAISE EXCEPTION 'PZ: conflict of interest: reviewer and creator belong to the same institution'; END IF;
  IF EXISTS (SELECT 1 FROM reviewer_relationships WHERE user_a = least(NEW.reviewer_id, v_creator) AND user_b = greatest(NEW.reviewer_id, v_creator)) THEN
    RAISE EXCEPTION 'PZ: conflict of interest: declared relationship between reviewer and creator';
  END IF;
  v_cap := coalesce((setting_json('review.max_open_assignments'))::text::int, 30);
  SELECT count(*) INTO v_open FROM review_assignments WHERE reviewer_id = NEW.reviewer_id AND status = 'ASSIGNED';
  IF v_open >= v_cap THEN RAISE EXCEPTION 'PZ: reviewer % is at workload limit (%)', NEW.reviewer_id, v_cap; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_assign_bi BEFORE INSERT ON review_assignments FOR EACH ROW EXECUTE FUNCTION review_assignments_before_insert();

CREATE OR REPLACE FUNCTION review_assignments_audit() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  PERFORM log_audit_event(NULL, 'REVIEWER_ASSIGNED', 'review_assignment', NEW.id::text, 'INFO',
          jsonb_build_object('cycle_id', NEW.cycle_id, 'stage', NEW.stage, 'reviewer_id', NEW.reviewer_id, 'randomization_id', NEW.randomization_id));
  RETURN NULL;
END $$;
CREATE TRIGGER trg_assign_audit AFTER INSERT ON review_assignments FOR EACH ROW EXECUTE FUNCTION review_assignments_audit();

-- ====================================================== T3 review workflow
CREATE OR REPLACE FUNCTION review_records_before_insert() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE a review_assignments%ROWTYPE; c review_cycles%ROWTYPE; q questions%ROWTYPE;
BEGIN
  SELECT * INTO a FROM review_assignments WHERE id = NEW.assignment_id FOR UPDATE;
  SELECT * INTO c FROM review_cycles WHERE id = a.cycle_id FOR UPDATE;
  SELECT * INTO q FROM questions WHERE id = c.question_id FOR UPDATE;
  IF a.status <> 'ASSIGNED' THEN RAISE EXCEPTION 'PZ: assignment % is % and cannot receive a review', a.id, a.status; END IF;
  IF c.status <> 'OPEN' THEN RAISE EXCEPTION 'PZ: review cycle is %', c.status; END IF;
  IF q.status <> a.stage THEN
    RAISE EXCEPTION 'PZ: question is in % but this assignment is for stage % (stages are strictly sequential)', q.status, a.stage;
  END IF;
  IF q.creator_id = a.reviewer_id THEN RAISE EXCEPTION 'PZ: a reviewer cannot review their own question'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_review_bi BEFORE INSERT ON review_records FOR EACH ROW EXECUTE FUNCTION review_records_before_insert();

CREATE OR REPLACE FUNCTION review_records_after_insert() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE a review_assignments%ROWTYPE; c review_cycles%ROWTYPE; v_ok int; v_next text;
BEGIN
  SELECT * INTO a FROM review_assignments WHERE id = NEW.assignment_id;
  SELECT * INTO c FROM review_cycles WHERE id = a.cycle_id;
  UPDATE review_assignments SET status = 'COMPLETED' WHERE id = a.id;
  PERFORM log_audit_event(a.reviewer_id, 'REVIEW_SUBMITTED', 'review_record', NEW.id::text, 'INFO',
          jsonb_build_object('assignment_id', a.id, 'stage', a.stage, 'decision', NEW.decision, 'question_id', c.question_id));
  IF NEW.decision = 'REJECT' THEN
    UPDATE review_assignments SET status = 'CANCELLED' WHERE cycle_id = c.id AND status = 'ASSIGNED';
    UPDATE review_cycles SET status = 'REJECTED', closed_at = pz_now() WHERE id = c.id;
    UPDATE questions SET status = 'REJECTED' WHERE id = c.question_id;
  ELSIF NEW.decision = 'REQUEST_CHANGES' THEN
    UPDATE review_assignments SET status = 'CANCELLED' WHERE cycle_id = c.id AND status = 'ASSIGNED';
    UPDATE review_cycles SET status = 'CANCELLED', closed_at = pz_now() WHERE id = c.id;
    UPDATE questions SET status = 'REVISION_REQUIRED' WHERE id = c.question_id;
  ELSE
    SELECT count(*) INTO v_ok FROM review_records rr JOIN review_assignments ra ON ra.id = rr.assignment_id
     WHERE ra.cycle_id = c.id AND ra.stage = a.stage AND rr.decision = 'APPROVE';
    IF v_ok >= c.required_approvals_per_stage THEN
      INSERT INTO question_approvals (question_id, version_id, stage, approved_by, signature)
      VALUES (c.question_id, c.version_id, a.stage, a.reviewer_id, NEW.signature);
      v_next := CASE a.stage WHEN 'TECHNICAL_REVIEW' THEN 'SUBJECT_REVIEW' WHEN 'SUBJECT_REVIEW' THEN 'DIFFICULTY_REVIEW' ELSE 'APPROVED' END;
      IF v_next = 'APPROVED' THEN
        UPDATE review_cycles SET status = 'COMPLETED', closed_at = pz_now() WHERE id = c.id;
      END IF;
      UPDATE questions SET status = v_next WHERE id = c.question_id;
    END IF;
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER trg_review_ai AFTER INSERT ON review_records FOR EACH ROW EXECUTE FUNCTION review_records_after_insert();

-- Approval integrity (T5): stages must be cleared in order, once, while the question sits in that stage.
CREATE OR REPLACE FUNCTION question_approvals_before_insert() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE q questions%ROWTYPE; v_prev int;
BEGIN
  SELECT * INTO q FROM questions WHERE id = NEW.question_id;
  IF q.status <> NEW.stage THEN RAISE EXCEPTION 'PZ: cannot approve stage % while question is %', NEW.stage, q.status; END IF;
  IF NEW.approved_by = q.creator_id THEN RAISE EXCEPTION 'PZ: creator cannot approve own question'; END IF;
  IF NOT EXISTS (SELECT 1 FROM question_versions WHERE id = NEW.version_id AND question_id = NEW.question_id
                 AND version_no = q.current_version_no) THEN
    RAISE EXCEPTION 'PZ: approvals apply only to the current version';
  END IF;
  SELECT count(*) INTO v_prev FROM question_approvals WHERE version_id = NEW.version_id
     AND stage = CASE NEW.stage WHEN 'SUBJECT_REVIEW' THEN 'TECHNICAL_REVIEW' WHEN 'DIFFICULTY_REVIEW' THEN 'SUBJECT_REVIEW' ELSE NEW.stage END;
  IF NEW.stage <> 'TECHNICAL_REVIEW' AND v_prev = 0 THEN RAISE EXCEPTION 'PZ: earlier review stage has not been approved'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_approvals_bi BEFORE INSERT ON question_approvals FOR EACH ROW EXECUTE FUNCTION question_approvals_before_insert();

-- ====================================================== T4 access monitoring
CREATE OR REPLACE FUNCTION qal_before_insert() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE q questions%ROWTYPE; v_assigned boolean; v_stage_ok boolean; v_priv boolean;
BEGIN
  SELECT * INTO q FROM questions WHERE id = NEW.question_id;
  v_assigned := EXISTS (SELECT 1 FROM review_assignments a JOIN review_cycles c ON c.id = a.cycle_id
                        WHERE c.question_id = q.id AND a.reviewer_id = NEW.user_id
                          AND (a.status = 'COMPLETED' OR (a.status = 'ASSIGNED' AND a.stage = q.status)));
  v_stage_ok := EXISTS (SELECT 1 FROM review_assignments a JOIN review_cycles c ON c.id = a.cycle_id
                        WHERE c.question_id = q.id AND a.reviewer_id = NEW.user_id AND a.status = 'ASSIGNED'
                          AND a.stage IN ('TECHNICAL_REVIEW','SUBJECT_REVIEW') AND a.stage = q.status);
  v_priv := user_has_role(NEW.user_id,'ADMIN') OR user_has_role(NEW.user_id,'EXAM_AUTHORITY')
         OR user_has_role(NEW.user_id,'AUDITOR') OR user_has_role(NEW.user_id,'RELEASE_AUTHORITY');
  NEW.in_scope := CASE NEW.access_type
      WHEN 'VIEW_METADATA' THEN (q.creator_id = NEW.user_id OR v_assigned OR v_priv)
      WHEN 'VIEW_CONTENT'  THEN (q.creator_id = NEW.user_id OR v_assigned)
      WHEN 'VIEW_ANSWER'   THEN (q.creator_id = NEW.user_id OR v_stage_ok)
      ELSE false END;
  IF q.is_canary THEN NEW.in_scope := false; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_qal_bi BEFORE INSERT ON question_access_logs FOR EACH ROW EXECUTE FUNCTION qal_before_insert();

CREATE OR REPLACE FUNCTION qal_after_insert() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE q questions%ROWTYPE; v_burst int; v_thr int; v_win int;
BEGIN
  SELECT * INTO q FROM questions WHERE id = NEW.question_id;
  PERFORM log_audit_event(NEW.user_id, 'QUESTION_VIEWED', 'question', NEW.question_id::text,
          CASE WHEN NEW.in_scope THEN 'INFO' ELSE 'WARNING' END,
          jsonb_build_object('access_type', NEW.access_type, 'in_scope', NEW.in_scope, 'ip', NEW.ip_address));
  IF q.is_canary THEN
    UPDATE canary_tokens SET triggered_at = coalesce(triggered_at, pz_now()),
           trigger_context = jsonb_build_object('user_id', NEW.user_id, 'ip', NEW.ip_address)
     WHERE question_id = q.id AND token_type = 'HONEYPOT';
    PERFORM raise_alert('CANARY_TRIGGERED', 'CRITICAL', NEW.user_id, q.id, 100,
            'Honeypot (canary) question was accessed - possible bulk harvesting', jsonb_build_object('access_id', NEW.id), 60);
  ELSIF NOT NEW.in_scope THEN
    PERFORM raise_alert('OUT_OF_SCOPE_ACCESS', 'HIGH', NEW.user_id, NEW.question_id, 70,
            'Access to a question outside the user''s assignment scope', jsonb_build_object('access_type', NEW.access_type, 'access_id', NEW.id), 10, true);
  END IF;
  v_thr := coalesce((setting_json('monitoring.burst_threshold'))::text::int, 50);
  v_win := coalesce((setting_json('monitoring.burst_window_minutes'))::text::int, 10);
  SELECT count(DISTINCT question_id) INTO v_burst FROM question_access_logs
   WHERE user_id = NEW.user_id AND accessed_at BETWEEN NEW.accessed_at - make_interval(mins => v_win) AND NEW.accessed_at;
  IF v_burst >= v_thr THEN
    PERFORM raise_alert('ACCESS_BURST', 'CRITICAL', NEW.user_id, NULL, 95,
            format('%s distinct questions accessed within %s minutes (threshold %s)', v_burst, v_win, v_thr),
            jsonb_build_object('distinct_questions', v_burst, 'window_minutes', v_win), 30);
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER trg_qal_ai AFTER INSERT ON question_access_logs FOR EACH ROW EXECUTE FUNCTION qal_after_insert();

-- ====================================================== alerts audit
CREATE OR REPLACE FUNCTION security_alerts_audit() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM log_audit_event(NEW.user_id, 'SECURITY_ALERT_RAISED', 'security_alert', NEW.id::text,
            CASE NEW.severity WHEN 'CRITICAL' THEN 'CRITICAL' WHEN 'HIGH' THEN 'ALERT' ELSE 'WARNING' END,
            jsonb_build_object('type', NEW.alert_type, 'severity', NEW.severity, 'question_id', NEW.question_id));
  ELSE
    PERFORM log_audit_event(NULL, 'SECURITY_ALERT_UPDATED', 'security_alert', NEW.id::text, 'NOTICE',
            jsonb_build_object('from', OLD.status, 'to', NEW.status));
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER trg_alerts_ai AFTER INSERT ON security_alerts FOR EACH ROW EXECUTE FUNCTION security_alerts_audit();
CREATE TRIGGER trg_alerts_au AFTER UPDATE OF status ON security_alerts
  FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status) EXECUTE FUNCTION security_alerts_audit();

-- ====================================================== examination guards
CREATE OR REPLACE FUNCTION paper_questions_before_insert() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE q questions%ROWTYPE; v question_versions%ROWTYPE;
BEGIN
  SELECT * INTO v FROM question_versions WHERE id = NEW.question_version_id;
  SELECT * INTO q FROM questions WHERE id = v.question_id;
  IF q.status <> 'AVAILABLE_FOR_EXAMINATION' THEN
    RAISE EXCEPTION 'PZ: question % is % - only AVAILABLE_FOR_EXAMINATION questions may enter a paper', q.id, q.status;
  END IF;
  IF q.is_canary THEN RAISE EXCEPTION 'PZ: decoy question cannot be used'; END IF;
  IF v.version_no <> q.current_version_no THEN RAISE EXCEPTION 'PZ: only the current approved version may be used'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_pq_bi BEFORE INSERT ON paper_questions FOR EACH ROW EXECUTE FUNCTION paper_questions_before_insert();

CREATE OR REPLACE FUNCTION candidate_papers_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'PZ: candidate papers are never deleted' USING ERRCODE = 'insufficient_privilege'; END IF;
  IF NEW.integrity_hash <> OLD.integrity_hash OR NEW.examination_id <> OLD.examination_id OR NEW.candidate_no <> OLD.candidate_no THEN
    RAISE EXCEPTION 'PZ: candidate paper identity/integrity hash is immutable';
  END IF;
  IF OLD.is_final AND (NEW.is_final = false OR NEW.validation_status <> OLD.validation_status) THEN
    RAISE EXCEPTION 'PZ: the final paper can no longer change';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_cp_guard BEFORE UPDATE OR DELETE ON candidate_papers FOR EACH ROW EXECUTE FUNCTION candidate_papers_guard();

CREATE OR REPLACE FUNCTION candidate_papers_audit() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM log_audit_event(NEW.created_by, 'PAPER_GENERATED', 'candidate_paper', NEW.id::text, 'INFO',
            jsonb_build_object('examination_id', NEW.examination_id, 'candidate_no', NEW.candidate_no,
                               'algorithm', NEW.algorithm_version, 'integrity_hash', NEW.integrity_hash));
  ELSE
    PERFORM log_audit_event(NULL, 'PAPER_VALIDATION_STATUS', 'candidate_paper', NEW.id::text, 'INFO',
            jsonb_build_object('from', OLD.validation_status, 'to', NEW.validation_status));
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER trg_cp_ai AFTER INSERT ON candidate_papers FOR EACH ROW EXECUTE FUNCTION candidate_papers_audit();
CREATE TRIGGER trg_cp_au AFTER UPDATE OF validation_status ON candidate_papers
  FOR EACH ROW WHEN (OLD.validation_status IS DISTINCT FROM NEW.validation_status) EXECUTE FUNCTION candidate_papers_audit();

CREATE OR REPLACE FUNCTION blueprints_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_status text;
BEGIN
  SELECT status INTO v_status FROM examinations WHERE id = coalesce(NEW.examination_id, OLD.examination_id);
  IF v_status <> 'DRAFT' THEN RAISE EXCEPTION 'PZ: blueprint is frozen once the examination is %', v_status; END IF;
  RETURN coalesce(NEW, OLD);
END $$;
CREATE TRIGGER trg_bp_guard BEFORE INSERT OR UPDATE OR DELETE ON exam_blueprints FOR EACH ROW EXECUTE FUNCTION blueprints_guard();

CREATE OR REPLACE FUNCTION examinations_before_update() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE v_cnt int; v_bp jsonb; v_ok boolean;
BEGIN
  IF OLD.status = 'RELEASED' THEN RAISE EXCEPTION 'PZ: a released examination is immutable' USING ERRCODE = 'insufficient_privilege'; END IF;
  IF NEW.status IS DISTINCT FROM OLD.status THEN
    IF NOT ((OLD.status, NEW.status) IN (('DRAFT','BLUEPRINT_READY'), ('BLUEPRINT_READY','DRAFT'),
             ('BLUEPRINT_READY','CANDIDATES_GENERATED'), ('CANDIDATES_GENERATED','FINAL_SELECTED'),
             ('FINAL_SELECTED','AUTHORIZED'), ('AUTHORIZED','RELEASED'))
            OR (NEW.status = 'CANCELLED' AND OLD.status <> 'CANCELLED')) THEN
      RAISE EXCEPTION 'PZ: illegal examination transition % -> %', OLD.status, NEW.status;
    END IF;
    IF NEW.status = 'BLUEPRINT_READY' THEN
      v_bp := validate_blueprint(NEW.id);
      IF NOT (v_bp->>'ok')::boolean THEN RAISE EXCEPTION 'PZ: invalid blueprint: %', v_bp->'problems'; END IF;
    ELSIF NEW.status = 'FINAL_SELECTED' THEN
      IF NOT EXISTS (SELECT 1 FROM candidate_papers WHERE id = NEW.selected_paper_id AND examination_id = NEW.id
                     AND validation_status = 'VALID' AND is_final) THEN
        RAISE EXCEPTION 'PZ: FINAL_SELECTED requires a VALID final candidate paper';
      END IF;
    ELSIF NEW.status = 'AUTHORIZED' THEN
      SELECT count(*) INTO v_cnt FROM release_authorizations WHERE examination_id = NEW.id AND decision = 'APPROVE';
      IF v_cnt < NEW.auth_threshold THEN RAISE EXCEPTION 'PZ: % of % required authorizations', v_cnt, NEW.auth_threshold; END IF;
    ELSIF NEW.status = 'RELEASED' THEN
      SELECT count(*) INTO v_cnt FROM release_authorizations WHERE examination_id = NEW.id AND decision = 'APPROVE';
      IF v_cnt < NEW.auth_threshold THEN RAISE EXCEPTION 'PZ: cannot release before threshold (% of %)', v_cnt, NEW.auth_threshold; END IF;
      IF NOT EXISTS (SELECT 1 FROM release_packages WHERE examination_id = NEW.id) THEN
        RAISE EXCEPTION 'PZ: cannot release without sealed release packages';
      END IF;
    END IF;
    NEW.row_version := OLD.row_version + 1;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_exam_bu BEFORE UPDATE ON examinations FOR EACH ROW EXECUTE FUNCTION examinations_before_update();

CREATE OR REPLACE FUNCTION examinations_audit() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM log_audit_event(NEW.created_by, 'EXAM_CREATED', 'examination', NEW.id::text, 'INFO',
            jsonb_build_object('name', NEW.name, 'threshold', NEW.auth_threshold));
  ELSE
    PERFORM log_audit_event(NULL, CASE NEW.status WHEN 'RELEASED' THEN 'EXAM_RELEASED' WHEN 'FINAL_SELECTED' THEN 'FINAL_PAPER_SELECTED'
                                 WHEN 'AUTHORIZED' THEN 'RELEASE_THRESHOLD_MET' ELSE 'EXAM_STATUS_CHANGED' END,
            'examination', NEW.id::text, CASE WHEN NEW.status = 'RELEASED' THEN 'ALERT' ELSE 'NOTICE' END,
            jsonb_build_object('from', OLD.status, 'to', NEW.status, 'selected_paper_id', NEW.selected_paper_id));
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER trg_exam_ai AFTER INSERT ON examinations FOR EACH ROW EXECUTE FUNCTION examinations_audit();
CREATE TRIGGER trg_exam_au AFTER UPDATE OF status ON examinations
  FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status) EXECUTE FUNCTION examinations_audit();

-- release authorization: eligibility + double-vote + post-release immutability (the record table is append-only above)
CREATE OR REPLACE FUNCTION release_auth_before_insert() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE e examinations%ROWTYPE;
BEGIN
  SELECT * INTO e FROM examinations WHERE id = NEW.examination_id FOR UPDATE;      -- defence in depth; serialises
  IF e.status NOT IN ('FINAL_SELECTED','AUTHORIZED') THEN
    RAISE EXCEPTION 'PZ: examination is % - authorizations are only accepted after final selection and before release', e.status;
  END IF;
  IF NOT user_has_role(NEW.authority_id, 'RELEASE_AUTHORITY') THEN
    RAISE EXCEPTION 'PZ: user % is not an eligible release authority', NEW.authority_id;
  END IF;
  IF NEW.authority_id = e.created_by THEN RAISE EXCEPTION 'PZ: the examination creator cannot also authorize its release'; END IF;
  IF EXISTS (SELECT 1 FROM release_authorizations WHERE examination_id = NEW.examination_id AND authority_id = NEW.authority_id) THEN
    RAISE EXCEPTION 'PZ: authority % has already cast a decision for this examination', NEW.authority_id USING ERRCODE = '23505';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_ra_bi BEFORE INSERT ON release_authorizations FOR EACH ROW EXECUTE FUNCTION release_auth_before_insert();

CREATE OR REPLACE FUNCTION release_auth_after_insert() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE e examinations%ROWTYPE; v_cnt int;
BEGIN
  PERFORM log_audit_event(NEW.authority_id, 'RELEASE_AUTHORIZED', 'examination', NEW.examination_id::text, 'ALERT',
          jsonb_build_object('decision', NEW.decision, 'message_hash', NEW.message_hash));
  SELECT * INTO e FROM examinations WHERE id = NEW.examination_id;
  SELECT count(*) INTO v_cnt FROM release_authorizations WHERE examination_id = NEW.examination_id AND decision = 'APPROVE';
  IF e.status = 'FINAL_SELECTED' AND v_cnt >= e.auth_threshold THEN
    UPDATE examinations SET status = 'AUTHORIZED' WHERE id = e.id;
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER trg_ra_ai AFTER INSERT ON release_authorizations FOR EACH ROW EXECUTE FUNCTION release_auth_after_insert();
