-- =====================================================================
-- PaperZero :: functions.sql  -- stored functions / procedures
-- All state-changing operations are SECURITY DEFINER (owned by paperzero_owner) and are
-- granted selectively in security.sql. Integrity rules themselves live in triggers.sql.
-- =====================================================================
SET ROLE paperzero_owner;
SET search_path = public;

-- ---------------------------------------------------------------- helpers
CREATE OR REPLACE FUNCTION setting_json(p_key text) RETURNS jsonb
LANGUAGE sql STABLE AS $$ SELECT value FROM system_settings WHERE key = p_key $$;

CREATE OR REPLACE FUNCTION exposure_level_for(p_score numeric) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT CASE
    WHEN p_score >= coalesce((setting_json('exposure.thresholds')->>'critical')::numeric, 81) THEN 'CRITICAL'
    WHEN p_score >= coalesce((setting_json('exposure.thresholds')->>'high')::numeric, 61)     THEN 'HIGH'
    WHEN p_score >= coalesce((setting_json('exposure.thresholds')->>'medium')::numeric, 31)   THEN 'MEDIUM'
    ELSE 'LOW' END $$;

CREATE OR REPLACE FUNCTION user_has_role(p_user bigint, p_role text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER AS $$
  SELECT EXISTS (SELECT 1 FROM user_roles ur JOIN roles r ON r.id = ur.role_id
                 WHERE ur.user_id = p_user AND r.code = p_role) $$;

-- Make downstream triggers attribute events to the explicit actor of a function call.
CREATE OR REPLACE FUNCTION set_actor(p_user bigint) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  IF p_user IS NOT NULL THEN PERFORM set_config('paperzero.user_id', p_user::text, true); END IF;
END $$;

-- ---------------------------------------------------------------- audit hash chain
CREATE OR REPLACE FUNCTION compute_audit_hash(p_prev text, p_id bigint, p_user bigint, p_type text,
        p_etype text, p_eid text, p_ts timestamptz, p_meta jsonb) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT encode(digest(concat_ws('|', p_prev, p_id::text, coalesce(p_user::text,''), p_type,
         coalesce(p_etype,''), coalesce(p_eid,''),
         to_char(p_ts AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US'),
         coalesce(p_meta,'{}'::jsonb)::text), 'sha256'), 'hex') $$;

CREATE OR REPLACE FUNCTION log_audit_event(p_user bigint, p_type text, p_etype text, p_eid text,
        p_severity text DEFAULT 'INFO', p_meta jsonb DEFAULT '{}'::jsonb) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE v_id bigint;
BEGIN
  INSERT INTO audit_logs (user_id, event_type, entity_type, entity_id, severity, metadata)
  VALUES (coalesce(p_user, current_app_user()), p_type, p_etype, p_eid, p_severity, coalesce(p_meta,'{}'::jsonb))
  RETURNING id INTO v_id;
  RETURN v_id;
END $$;

-- Wrapper callable by application roles: restricted vocabulary so the app tier cannot forge
-- domain events (QUESTION_*, REVIEW_*, RELEASE_* ... are emitted only by triggers/functions).
CREATE OR REPLACE FUNCTION app_log_event(p_user bigint, p_type text, p_etype text, p_eid text,
        p_severity text DEFAULT 'INFO', p_meta jsonb DEFAULT '{}'::jsonb) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  IF p_type NOT IN ('LOGIN','LOGIN_FAILED','LOGOUT','ACCESS_DENIED','PERMISSION_DENIED','AUDIT_VERIFIED',
                    'LEDGER_VERIFIED','SQL_DEMO_EXECUTED','RISK_SCAN','AI_VALIDATION','RANDOMIZATION_VERIFIED',
                    'PAPER_VIEWED','ACCOUNT_LOCKED','CANARY_REPORTED') THEN
    RAISE EXCEPTION 'PZ: event type % may not be emitted by the application tier', p_type;
  END IF;
  RETURN log_audit_event(p_user, p_type, p_etype, p_eid, p_severity, p_meta);
END $$;

CREATE OR REPLACE FUNCTION verify_audit_chain(p_from bigint DEFAULT NULL, p_to bigint DEFAULT NULL)
RETURNS TABLE (ok boolean, checked bigint, first_bad_id bigint, reason text)
LANGUAGE plpgsql STABLE SECURITY DEFINER AS $$
DECLARE r record; v_prev text; v_n bigint := 0; v_first boolean := true; v_calc text;
BEGIN
  FOR r IN SELECT * FROM audit_logs
           WHERE (p_from IS NULL OR id >= p_from) AND (p_to IS NULL OR id <= p_to) ORDER BY id LOOP
    IF v_first THEN
      SELECT event_hash INTO v_prev FROM audit_logs WHERE id < r.id ORDER BY id DESC LIMIT 1;
      v_prev := coalesce(v_prev, repeat('0', 64));
      v_first := false;
    END IF;
    IF r.prev_hash <> v_prev THEN
      RETURN QUERY SELECT false, v_n, r.id, 'prev_hash does not match preceding event (row deleted or reordered)'::text;
      RETURN;
    END IF;
    v_calc := compute_audit_hash(r.prev_hash, r.id, r.user_id, r.event_type, r.entity_type, r.entity_id, r.created_at, r.metadata);
    IF v_calc <> r.event_hash THEN
      RETURN QUERY SELECT false, v_n, r.id, 'event_hash does not match recomputed hash (row content altered)'::text;
      RETURN;
    END IF;
    v_prev := r.event_hash;
    v_n := v_n + 1;
  END LOOP;
  RETURN QUERY SELECT true, v_n, NULL::bigint, 'chain intact'::text;
END $$;

-- ---------------------------------------------------------------- Merkle tree / ledger
CREATE OR REPLACE FUNCTION generate_merkle_root(p_first bigint, p_last bigint) RETURNS text
LANGUAGE plpgsql STABLE SECURITY DEFINER AS $$
DECLARE lvl bytea[]; nxt bytea[]; i int; n int;
BEGIN
  SELECT array_agg(decode(event_hash, 'hex') ORDER BY id) INTO lvl
  FROM audit_logs WHERE id BETWEEN p_first AND p_last;
  IF lvl IS NULL THEN RETURN NULL; END IF;
  WHILE array_length(lvl, 1) > 1 LOOP
    n := array_length(lvl, 1); nxt := ARRAY[]::bytea[]; i := 1;
    WHILE i <= n LOOP
      IF i < n THEN nxt := array_append(nxt, digest(lvl[i] || lvl[i+1], 'sha256'));
      ELSE          nxt := array_append(nxt, digest(lvl[i] || lvl[i],   'sha256'));
      END IF;
      i := i + 2;
    END LOOP;
    lvl := nxt;
  END LOOP;
  RETURN encode(lvl[1], 'hex');
END $$;

CREATE OR REPLACE FUNCTION compute_block_hash(p_no int, p_prev text, p_root text, p_first bigint, p_last bigint, p_count int)
RETURNS text LANGUAGE sql IMMUTABLE AS $$
  SELECT encode(digest(concat_ws('|', p_no, p_prev, p_root, p_first, p_last, p_count), 'sha256'), 'hex') $$;

CREATE OR REPLACE FUNCTION seal_ledger_block() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE v_last bigint; v_first bigint; v_max bigint; v_cnt int; v_root text; v_mid bigint;
        v_prev text; v_no int;
BEGIN
  PERFORM pg_advisory_xact_lock(727001);       -- same lock as audit inserts: range is stable & committed
  SELECT coalesce(max(last_audit_id), 0) INTO v_last FROM merkle_roots;
  SELECT min(id), max(id), count(*) INTO v_first, v_max, v_cnt FROM audit_logs WHERE id > v_last;
  IF v_cnt = 0 THEN RETURN NULL; END IF;
  v_root := generate_merkle_root(v_first, v_max);
  INSERT INTO merkle_roots (first_audit_id, last_audit_id, leaf_count, root_hash)
  VALUES (v_first, v_max, v_cnt, v_root) RETURNING id INTO v_mid;
  SELECT block_no, block_hash INTO v_no, v_prev FROM ledger_blocks ORDER BY block_no DESC LIMIT 1;
  v_no := coalesce(v_no, 0) + 1; v_prev := coalesce(v_prev, repeat('0', 64));
  INSERT INTO ledger_blocks (block_no, merkle_root_id, prev_block_hash, block_hash)
  VALUES (v_no, v_mid, v_prev, compute_block_hash(v_no, v_prev, v_root, v_first, v_max, v_cnt));
  PERFORM log_audit_event(NULL, 'LEDGER_SEALED', 'ledger_block', v_no::text, 'NOTICE',
          jsonb_build_object('first', v_first, 'last', v_max, 'leaves', v_cnt, 'root', v_root));
  RETURN v_no;
END $$;

CREATE OR REPLACE FUNCTION verify_ledger() RETURNS TABLE (block_no int, ok boolean, reason text)
LANGUAGE plpgsql STABLE SECURITY DEFINER AS $$
DECLARE b record; v_prev text := repeat('0', 64); v_root text;
BEGIN
  FOR b IN SELECT lb.block_no, lb.prev_block_hash, lb.block_hash, m.first_audit_id, m.last_audit_id,
                  m.leaf_count, m.root_hash
           FROM ledger_blocks lb JOIN merkle_roots m ON m.id = lb.merkle_root_id ORDER BY lb.block_no LOOP
    block_no := b.block_no;
    IF b.prev_block_hash <> v_prev THEN ok := false; reason := 'block link broken'; RETURN NEXT; v_prev := b.block_hash; CONTINUE; END IF;
    v_root := generate_merkle_root(b.first_audit_id, b.last_audit_id);
    IF v_root IS DISTINCT FROM b.root_hash THEN
      ok := false; reason := 'merkle root mismatch: audit events in block were altered or removed';
    ELSIF b.block_hash <> compute_block_hash(b.block_no, b.prev_block_hash, b.root_hash, b.first_audit_id, b.last_audit_id, b.leaf_count) THEN
      ok := false; reason := 'block hash mismatch';
    ELSE ok := true; reason := 'ok'; END IF;
    RETURN NEXT;
    v_prev := b.block_hash;
  END LOOP;
END $$;

-- ---------------------------------------------------------------- alerts
CREATE OR REPLACE FUNCTION raise_alert(p_type text, p_sev text, p_user bigint, p_question bigint,
        p_score numeric, p_desc text, p_evidence jsonb DEFAULT '{}'::jsonb, p_dedupe_minutes int DEFAULT 0,
        p_user_only boolean DEFAULT false)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE v_id bigint;
BEGIN
  IF p_dedupe_minutes > 0 AND EXISTS (
       SELECT 1 FROM security_alerts a WHERE a.alert_type = p_type
          AND a.user_id IS NOT DISTINCT FROM p_user AND (p_user_only OR a.question_id IS NOT DISTINCT FROM p_question)
          AND a.status IN ('OPEN','ACKNOWLEDGED')
          AND a.created_at > pz_now() - make_interval(mins => p_dedupe_minutes)) THEN
    RETURN NULL;
  END IF;
  INSERT INTO security_alerts (alert_type, severity, user_id, question_id, risk_score, description, evidence)
  VALUES (p_type, p_sev, p_user, p_question, p_score, p_desc, p_evidence) RETURNING id INTO v_id;
  RETURN v_id;
END $$;

-- ---------------------------------------------------------------- question content hash
CREATE OR REPLACE FUNCTION compute_content_hash(p_text text, p_type text, p_diff text, p_marks numeric,
        p_neg numeric, p_lang text, p_options jsonb, p_cipher text) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT encode(digest(jsonb_build_object(
    'text', p_text, 'type', p_type, 'difficulty', p_diff,
    'marks', p_marks::numeric(5,2), 'negative_marks', p_neg::numeric(5,2), 'language', p_lang,
    'options', (SELECT jsonb_agg(jsonb_build_object('label', o->>'label', 'text', o->>'text') ORDER BY o->>'label')
                FROM jsonb_array_elements(p_options) o),
    'answer_commitment', encode(digest(p_cipher, 'sha256'), 'hex'))::text, 'sha256'), 'hex') $$;

CREATE OR REPLACE FUNCTION recompute_version_hash(p_version bigint) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER AS $$
  SELECT compute_content_hash(v.question_text, v.question_type, v.difficulty, v.marks, v.negative_marks, v.language,
           (SELECT jsonb_agg(jsonb_build_object('label', o.label, 'text', o.option_text)) FROM question_options o WHERE o.version_id = v.id),
           k.ciphertext)
  FROM question_versions v JOIN question_answer_keys k ON k.version_id = v.id WHERE v.id = p_version $$;

-- internal: insert version + options + sealed answer key (all-or-nothing within caller's transaction)
CREATE OR REPLACE FUNCTION _insert_version(p_question bigint, p_no int, p_user bigint, p_text text, p_type text,
        p_diff text, p_marks numeric, p_neg numeric, p_lang text, p_options jsonb, p_cipher text,
        p_expected_hash text, p_signature text, p_note text) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE v_hash text; v_vid bigint; o jsonb; v_pos int := 0; v_n int; v_labels int;
BEGIN
  IF p_options IS NULL OR jsonb_typeof(p_options) <> 'array' THEN RAISE EXCEPTION 'PZ: options must be a JSON array'; END IF;
  v_n := jsonb_array_length(p_options);
  IF v_n < 2 OR v_n > 8 THEN RAISE EXCEPTION 'PZ: a question needs between 2 and 8 options (got %)', v_n; END IF;
  IF p_type = 'TRUE_FALSE' AND v_n <> 2 THEN RAISE EXCEPTION 'PZ: TRUE_FALSE questions need exactly 2 options'; END IF;
  SELECT count(DISTINCT x->>'label') INTO v_labels FROM jsonb_array_elements(p_options) x;
  IF v_labels <> v_n THEN RAISE EXCEPTION 'PZ: option labels must be unique'; END IF;
  IF p_cipher IS NULL OR length(p_cipher) < 20 THEN RAISE EXCEPTION 'PZ: a sealed answer key is required'; END IF;
  v_hash := compute_content_hash(p_text, p_type, p_diff, p_marks, p_neg, p_lang, p_options, p_cipher);
  IF p_expected_hash IS NOT NULL AND p_expected_hash <> v_hash THEN
    RAISE EXCEPTION 'PZ: content hash mismatch (client-computed hash differs from database hash)';
  END IF;
  INSERT INTO question_versions (question_id, version_no, question_text, question_type, difficulty, marks,
        negative_marks, language, content_hash, signature, change_note, created_by)
  VALUES (p_question, p_no, p_text, p_type, p_diff, p_marks, p_neg, p_lang, v_hash, p_signature, p_note, p_user)
  RETURNING id INTO v_vid;
  FOR o IN SELECT value FROM jsonb_array_elements(p_options) LOOP
    v_pos := v_pos + 1;
    INSERT INTO question_options (version_id, label, option_text, position) VALUES (v_vid, o->>'label', o->>'text', v_pos);
  END LOOP;
  INSERT INTO question_answer_keys (version_id, ciphertext) VALUES (v_vid, p_cipher);
  RETURN v_vid;
END $$;

-- Scenario 1: question + options + answer key + tags, atomically.
CREATE OR REPLACE FUNCTION create_question(p_subject bigint, p_topic bigint, p_creator bigint, p_text text,
        p_type text, p_diff text, p_marks numeric, p_neg numeric, p_lang text, p_options jsonb,
        p_cipher text, p_expected_hash text, p_signature text, p_tags text[] DEFAULT '{}',
        p_canary boolean DEFAULT false) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE v_qid bigint; t text;
BEGIN
  PERFORM set_actor(p_creator);
  IF NOT user_has_role(p_creator, 'SETTER') THEN RAISE EXCEPTION 'PZ: only question setters may create questions'; END IF;
  INSERT INTO questions (subject_id, topic_id, creator_id, is_canary) VALUES (p_subject, p_topic, p_creator, p_canary)
  RETURNING id INTO v_qid;
  PERFORM _insert_version(v_qid, 1, p_creator, p_text, p_type, p_diff, p_marks, p_neg, p_lang, p_options,
                          p_cipher, p_expected_hash, p_signature, 'initial version');
  FOREACH t IN ARRAY coalesce(p_tags, '{}') LOOP
    INSERT INTO question_tags (question_id, tag) VALUES (v_qid, lower(t)) ON CONFLICT DO NOTHING;
  END LOOP;
  RETURN v_qid;
END $$;

-- Immutable versioning: a change is a NEW row; optimistic lock on questions.row_version.
CREATE OR REPLACE FUNCTION create_question_version(p_question bigint, p_user bigint, p_expected_row_version int,
        p_text text, p_type text, p_diff text, p_marks numeric, p_neg numeric, p_lang text, p_options jsonb,
        p_cipher text, p_expected_hash text, p_signature text, p_note text DEFAULT NULL) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE q questions%ROWTYPE; v_no int;
BEGIN
  PERFORM set_actor(p_user);
  SELECT * INTO q FROM questions WHERE id = p_question FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'PZ: question % does not exist', p_question; END IF;
  IF q.creator_id <> p_user THEN RAISE EXCEPTION 'PZ: only the creator may revise a question'; END IF;
  IF q.status NOT IN ('DRAFT', 'REVISION_REQUIRED') THEN
    RAISE EXCEPTION 'PZ: question in status % cannot be revised', q.status;
  END IF;
  IF p_expected_row_version IS NOT NULL AND q.row_version <> p_expected_row_version THEN
    RAISE EXCEPTION 'PZ: stale update (optimistic lock): expected row_version %, found %', p_expected_row_version, q.row_version
      USING ERRCODE = '40001';
  END IF;
  v_no := q.current_version_no + 1;
  PERFORM _insert_version(p_question, v_no, p_user, p_text, p_type, p_diff, p_marks, p_neg, p_lang, p_options,
                          p_cipher, p_expected_hash, p_signature, p_note);
  UPDATE questions SET current_version_no = v_no WHERE id = p_question;
  IF q.status = 'REVISION_REQUIRED' THEN UPDATE questions SET status = 'DRAFT' WHERE id = p_question; END IF;
  RETURN v_no;
END $$;

CREATE OR REPLACE FUNCTION submit_question(p_question bigint, p_user bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE q questions%ROWTYPE;
BEGIN
  PERFORM set_actor(p_user);
  SELECT * INTO q FROM questions WHERE id = p_question FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'PZ: question % does not exist', p_question; END IF;
  IF q.creator_id <> p_user THEN RAISE EXCEPTION 'PZ: only the creator may submit the question'; END IF;
  UPDATE questions SET status = 'SUBMITTED' WHERE id = p_question;   -- transition guard in trigger
  PERFORM verify_question_identity(p_question, p_user);            -- same transaction: hash + signature + creator check
END $$;

-- SUBMITTED -> IDENTITY_VERIFIED: recompute the cryptographic identity of the current version.
CREATE OR REPLACE FUNCTION verify_question_identity(p_question bigint, p_actor bigint) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE q questions%ROWTYPE; v question_versions%ROWTYPE; v_calc text; v_creator_ok boolean;
BEGIN
  PERFORM set_actor(p_actor);
  SELECT * INTO q FROM questions WHERE id = p_question FOR UPDATE;
  IF q.status <> 'SUBMITTED' THEN RAISE EXCEPTION 'PZ: only SUBMITTED questions can be identity-verified (is %)', q.status; END IF;
  SELECT * INTO v FROM question_versions WHERE question_id = q.id AND version_no = q.current_version_no;
  v_calc := recompute_version_hash(v.id);
  SELECT (u.status = 'ACTIVE') AND v.signature IS NOT NULL INTO v_creator_ok FROM users u WHERE u.id = q.creator_id;
  IF v_calc = v.content_hash AND v_creator_ok THEN
    UPDATE questions SET status = 'IDENTITY_VERIFIED' WHERE id = q.id;
    RETURN true;
  END IF;
  UPDATE questions SET status = 'QUARANTINED' WHERE id = q.id;
  PERFORM raise_alert('IDENTITY_MISMATCH', 'CRITICAL', q.creator_id, q.id, 100,
     'Question identity verification failed (hash/signature/creator state)',
     jsonb_build_object('stored_hash', v.content_hash, 'recomputed', v_calc));
  RETURN false;
END $$;

-- ---------------------------------------------------------------- reviewer assignment
-- p_assignments: [{"stage":"TECHNICAL_REVIEW","reviewer_id":7}, ...]  (exactly `required` per stage)
CREATE OR REPLACE FUNCTION assign_reviewers(p_question bigint, p_assignments jsonb, p_rand bigint,
        p_assigned_by bigint, p_due_days int DEFAULT 7, p_required int DEFAULT 1) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE q questions%ROWTYPE; v_cycle bigint; a jsonb; s text; v_cnt int;
BEGIN
  PERFORM set_actor(p_assigned_by);
  SELECT * INTO q FROM questions WHERE id = p_question FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'PZ: question % does not exist', p_question; END IF;
  IF q.status <> 'IDENTITY_VERIFIED' THEN
    RAISE EXCEPTION 'PZ: reviewers can only be assigned after identity verification (status is %)', q.status;
  END IF;
  FOREACH s IN ARRAY ARRAY['TECHNICAL_REVIEW','SUBJECT_REVIEW','DIFFICULTY_REVIEW'] LOOP
    SELECT count(*) INTO v_cnt FROM jsonb_array_elements(p_assignments) e WHERE e->>'stage' = s;
    IF v_cnt <> p_required THEN RAISE EXCEPTION 'PZ: stage % needs exactly % reviewer(s), got %', s, p_required, v_cnt; END IF;
  END LOOP;
  INSERT INTO review_cycles (question_id, version_id, required_approvals_per_stage, opened_by)
  SELECT q.id, v.id, p_required, p_assigned_by FROM question_versions v
   WHERE v.question_id = q.id AND v.version_no = q.current_version_no
  RETURNING id INTO v_cycle;
  FOR a IN SELECT value FROM jsonb_array_elements(p_assignments) LOOP
    INSERT INTO review_assignments (cycle_id, stage, reviewer_id, assigned_by, due_at, randomization_id)
    VALUES (v_cycle, a->>'stage', (a->>'reviewer_id')::bigint, p_assigned_by,
            pz_now() + make_interval(days => p_due_days), p_rand);
  END LOOP;
  UPDATE questions SET status = 'TECHNICAL_REVIEW' WHERE id = q.id;
  RETURN v_cycle;
END $$;

CREATE OR REPLACE FUNCTION reassign_reviewer(p_assignment bigint, p_new_reviewer bigint, p_reason text, p_actor bigint)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE a review_assignments%ROWTYPE; v_new bigint;
BEGIN
  PERFORM set_actor(p_actor);
  SELECT * INTO a FROM review_assignments WHERE id = p_assignment FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'PZ: assignment % does not exist', p_assignment; END IF;
  IF a.status <> 'ASSIGNED' THEN RAISE EXCEPTION 'PZ: only open assignments can be reassigned (is %)', a.status; END IF;
  UPDATE review_assignments SET status = 'REASSIGNED', reassignment_reason = p_reason WHERE id = a.id;
  INSERT INTO review_assignments (cycle_id, stage, reviewer_id, assigned_by, due_at, randomization_id)
  VALUES (a.cycle_id, a.stage, p_new_reviewer, p_actor, pz_now() + interval '7 days', NULL) RETURNING id INTO v_new;
  PERFORM log_audit_event(p_actor, 'REVIEWER_REASSIGNED', 'review_assignment', v_new::text, 'NOTICE',
     jsonb_build_object('from_assignment', a.id, 'old_reviewer', a.reviewer_id, 'new_reviewer', p_new_reviewer, 'reason', p_reason));
  RETURN v_new;
END $$;

-- Scenario 2: verify requirements, record decision, advance state, write audit -- atomically.
CREATE OR REPLACE FUNCTION submit_review(p_assignment bigint, p_reviewer bigint, p_decision text,
        p_comments text, p_reason text, p_obs text, p_signature text) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE a review_assignments%ROWTYPE; v_id bigint;
BEGIN
  PERFORM set_actor(p_reviewer);
  SELECT * INTO a FROM review_assignments WHERE id = p_assignment FOR UPDATE;   -- serialises double submissions
  IF NOT FOUND THEN RAISE EXCEPTION 'PZ: assignment % does not exist', p_assignment; END IF;
  IF a.reviewer_id <> p_reviewer THEN RAISE EXCEPTION 'PZ: assignment % does not belong to user %', p_assignment, p_reviewer; END IF;
  INSERT INTO review_records (assignment_id, decision, comments, rejection_reason, technical_observations, signature)
  VALUES (p_assignment, p_decision, p_comments, p_reason, p_obs, p_signature) RETURNING id INTO v_id;
  RETURN v_id;     -- review_records triggers perform the workflow transition
END $$;

CREATE OR REPLACE FUNCTION approve_question(p_assignment bigint, p_reviewer bigint, p_comments text, p_signature text)
RETURNS bigint LANGUAGE sql SECURITY DEFINER AS $$
  SELECT submit_review(p_assignment, p_reviewer, 'APPROVE', p_comments, NULL, NULL, p_signature) $$;

CREATE OR REPLACE FUNCTION reject_question(p_assignment bigint, p_reviewer bigint, p_reason text, p_comments text, p_signature text)
RETURNS bigint LANGUAGE sql SECURITY DEFINER AS $$
  SELECT submit_review(p_assignment, p_reviewer, 'REJECT', p_comments, p_reason, NULL, p_signature) $$;

-- Answer key access: reviewers only during stages that need it; creators for their own questions.
CREATE OR REPLACE FUNCTION reviewer_answer_ciphertext(p_version bigint, p_user bigint) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE v_ok boolean; v_ct text;
BEGIN
  SELECT EXISTS (
     SELECT 1 FROM question_versions v JOIN questions q ON q.id = v.question_id
     WHERE v.id = p_version AND (q.creator_id = p_user OR EXISTS (
        SELECT 1 FROM review_assignments a JOIN review_cycles c ON c.id = a.cycle_id
        WHERE c.version_id = v.id AND a.reviewer_id = p_user AND a.status = 'ASSIGNED'
          AND a.stage IN ('TECHNICAL_REVIEW','SUBJECT_REVIEW') AND q.status = a.stage))) INTO v_ok;
  IF NOT v_ok THEN RETURN NULL; END IF;
  SELECT ciphertext INTO v_ct FROM question_answer_keys WHERE version_id = p_version;
  RETURN v_ct;
END $$;

CREATE OR REPLACE FUNCTION system_answer_ciphertext(p_version bigint) RETURNS text   -- owner-only (see security.sql)
LANGUAGE sql STABLE SECURITY DEFINER AS $$ SELECT ciphertext FROM question_answer_keys WHERE version_id = p_version $$;

-- ---------------------------------------------------------------- access monitoring entry point
CREATE OR REPLACE FUNCTION record_question_access(p_question bigint, p_version bigint, p_user bigint,
        p_type text, p_session uuid, p_ip text, p_duration int) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE v_id bigint;
BEGIN
  PERFORM set_actor(p_user);
  INSERT INTO question_access_logs (question_id, version_id, user_id, access_type, session_id, ip_address, duration_ms)
  VALUES (p_question, p_version, p_user, p_type, p_session, p_ip, p_duration) RETURNING id INTO v_id;
  RETURN v_id;
END $$;

-- ---------------------------------------------------------------- exposure scoring
-- Score = Σ weight_i * component_i  (each component normalised to 0..100; weights/caps in system_settings)
CREATE OR REPLACE FUNCTION compute_exposure_components(p_question bigint) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER AS $$
DECLARE caps jsonb := coalesce(setting_json('exposure.caps'), '{"viewers":6,"accesses":25,"unusual":4}');
        v_viewers int; v_acc int; v_unusual int; v_alert numeric;
BEGIN
  SELECT count(DISTINCT user_id) FILTER (WHERE in_scope AND access_type IN ('VIEW_CONTENT','VIEW_ANSWER')),
         count(*) FILTER (WHERE in_scope AND access_type IN ('VIEW_CONTENT','VIEW_ANSWER')),
         count(*) FILTER (WHERE NOT in_scope)
    INTO v_viewers, v_acc, v_unusual
  FROM question_access_logs WHERE question_id = p_question;
  SELECT coalesce(sum(CASE severity WHEN 'LOW' THEN 10 WHEN 'MEDIUM' THEN 25 WHEN 'HIGH' THEN 50 ELSE 100 END *
                      CASE WHEN status IN ('RESOLVED','FALSE_POSITIVE') THEN 0.5 ELSE 1 END), 0)
    INTO v_alert FROM security_alerts WHERE question_id = p_question AND alert_type <> 'HIGH_EXPOSURE';
  RETURN jsonb_build_object(
    'viewers',   round(least(100, v_viewers::numeric / (caps->>'viewers')::numeric * 100), 2),
    'frequency', round(least(100, v_acc::numeric     / (caps->>'accesses')::numeric * 100), 2),
    'unusual',   round(least(100, v_unusual::numeric / (caps->>'unusual')::numeric * 100), 2),
    'alerts',    round(least(100, v_alert), 2),
    'raw', jsonb_build_object('authorized_viewers', v_viewers, 'in_scope_accesses', v_acc,
                              'out_of_scope_accesses', v_unusual, 'alert_points', v_alert));
END $$;

CREATE OR REPLACE FUNCTION update_question_exposure(p_question bigint) RETURNS numeric
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE w jsonb := coalesce(setting_json('exposure.weights'), '{"viewers":0.25,"frequency":0.20,"unusual":0.30,"alerts":0.25}');
        c jsonb; v_score numeric; v_level text; q questions%ROWTYPE;
BEGIN
  SELECT * INTO q FROM questions WHERE id = p_question FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'PZ: question % does not exist', p_question; END IF;
  c := compute_exposure_components(p_question);
  v_score := round(least(100,
      (c->>'viewers')::numeric   * (w->>'viewers')::numeric   +
      (c->>'frequency')::numeric * (w->>'frequency')::numeric +
      (c->>'unusual')::numeric   * (w->>'unusual')::numeric   +
      (c->>'alerts')::numeric    * (w->>'alerts')::numeric), 2);
  v_level := exposure_level_for(v_score);
  UPDATE questions SET exposure_score = v_score, exposure_level = v_level WHERE id = p_question;
  INSERT INTO exposure_history (question_id, score, level, components) VALUES (p_question, v_score, v_level, c);
  IF v_level IN ('HIGH','CRITICAL') THEN
    PERFORM raise_alert('HIGH_EXPOSURE', CASE v_level WHEN 'CRITICAL' THEN 'CRITICAL' ELSE 'HIGH' END, NULL, p_question,
            v_score, format('Question exposure score %s (%s) requires human security review', v_score, v_level), c, 1440);
  END IF;
  IF v_level = 'CRITICAL' AND q.status IN ('APPROVED','AVAILABLE_FOR_EXAMINATION') THEN
    UPDATE questions SET status = 'QUARANTINED' WHERE id = p_question;
  END IF;
  RETURN v_score;
END $$;

CREATE OR REPLACE FUNCTION refresh_all_exposure() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE r record; n int := 0;
BEGIN
  FOR r IN SELECT id FROM questions WHERE status NOT IN ('DRAFT','ARCHIVED') ORDER BY id LOOP
    PERFORM update_question_exposure(r.id); n := n + 1;
  END LOOP;
  RETURN n;
END $$;

-- APPROVED -> AVAILABLE_FOR_EXAMINATION after the exposure gate (human override recorded in audit).
CREATE OR REPLACE FUNCTION release_to_vault(p_question bigint, p_actor bigint, p_override boolean DEFAULT false)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE q questions%ROWTYPE;
BEGIN
  PERFORM set_actor(p_actor);
  PERFORM update_question_exposure(p_question);
  SELECT * INTO q FROM questions WHERE id = p_question FOR UPDATE;
  IF q.status = 'QUARANTINED' THEN RETURN q.status; END IF;
  IF q.status NOT IN ('APPROVED') THEN RAISE EXCEPTION 'PZ: only APPROVED questions enter the vault (is %)', q.status; END IF;
  IF q.exposure_level = 'HIGH' AND NOT p_override THEN
    RETURN 'HELD_FOR_SECURITY_REVIEW';
  END IF;
  IF p_override THEN
    PERFORM log_audit_event(p_actor, 'EXPOSURE_OVERRIDE', 'question', q.id::text, 'WARNING',
            jsonb_build_object('exposure_score', q.exposure_score));
  END IF;
  UPDATE questions SET status = 'AVAILABLE_FOR_EXAMINATION' WHERE id = q.id;
  RETURN 'AVAILABLE_FOR_EXAMINATION';
END $$;

CREATE OR REPLACE FUNCTION set_question_status(p_question bigint, p_actor bigint, p_to text, p_reason text DEFAULT NULL)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  PERFORM set_actor(p_actor);
  PERFORM 1 FROM questions WHERE id = p_question FOR UPDATE;
  IF p_to NOT IN ('QUARANTINED','ARCHIVED','AVAILABLE_FOR_EXAMINATION') THEN
    RAISE EXCEPTION 'PZ: administrators may only quarantine, archive or restore questions';
  END IF;
  UPDATE questions SET status = p_to WHERE id = p_question;
  IF p_reason IS NOT NULL THEN
    PERFORM log_audit_event(p_actor, 'QUESTION_STATUS_NOTE', 'question', p_question::text, 'NOTICE', jsonb_build_object('reason', p_reason));
  END IF;
END $$;

-- ---------------------------------------------------------------- examinations
CREATE OR REPLACE FUNCTION create_examination(p_name text, p_date timestamptz, p_duration int, p_total_marks numeric,
        p_num int, p_negative boolean, p_max_exposure numeric, p_candidates int, p_threshold int, p_pool int,
        p_not_before timestamptz, p_actor bigint) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE v_id bigint;
BEGIN
  PERFORM set_actor(p_actor);
  IF NOT (user_has_role(p_actor,'ADMIN') OR user_has_role(p_actor,'EXAM_AUTHORITY')) THEN
    RAISE EXCEPTION 'PZ: only administrators / examination authorities may create examinations';
  END IF;
  INSERT INTO examinations (name, exam_date, duration_minutes, total_marks, num_questions, negative_marking,
        max_exposure_score, candidate_target, auth_threshold, auth_pool_size, release_not_before, created_by)
  VALUES (p_name, p_date, p_duration, p_total_marks, p_num, p_negative, p_max_exposure, p_candidates,
          p_threshold, p_pool, p_not_before, p_actor) RETURNING id INTO v_id;
  RETURN v_id;
END $$;

CREATE OR REPLACE FUNCTION set_blueprint(p_exam bigint, p_rules jsonb, p_actor bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE r jsonb;
BEGIN
  PERFORM set_actor(p_actor);
  PERFORM 1 FROM examinations WHERE id = p_exam AND status IN ('DRAFT','BLUEPRINT_READY') FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'PZ: blueprint can only be edited before candidates are generated'; END IF;
  UPDATE examinations SET status = 'DRAFT' WHERE id = p_exam AND status = 'BLUEPRINT_READY';
  DELETE FROM exam_blueprints WHERE examination_id = p_exam;
  FOR r IN SELECT value FROM jsonb_array_elements(p_rules) LOOP
    INSERT INTO exam_blueprints (examination_id, rule_type, subject_id, topic_id, difficulty, required_count)
    VALUES (p_exam, r->>'rule_type', (r->>'subject_id')::bigint, (r->>'topic_id')::bigint, r->>'difficulty',
            (r->>'required_count')::int);
  END LOOP;
  UPDATE examinations SET status = 'BLUEPRINT_READY' WHERE id = p_exam;   -- trigger runs validate_blueprint
END $$;

CREATE OR REPLACE FUNCTION validate_blueprint(p_exam bigint) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER AS $$
DECLARE e examinations%ROWTYPE; v_sub int; v_dif int; v_topic_sum int; v_problems text[] := '{}'; v_bad int;
BEGIN
  SELECT * INTO e FROM examinations WHERE id = p_exam;
  SELECT coalesce(sum(required_count),0) INTO v_sub FROM exam_blueprints WHERE examination_id = p_exam AND rule_type='SUBJECT';
  SELECT coalesce(sum(required_count),0) INTO v_dif FROM exam_blueprints WHERE examination_id = p_exam AND rule_type='DIFFICULTY';
  SELECT coalesce(sum(required_count),0) INTO v_topic_sum FROM exam_blueprints WHERE examination_id = p_exam AND rule_type='TOPIC';
  IF v_sub <> e.num_questions THEN v_problems := v_problems || format('subject distribution sums to %s, expected %s', v_sub, e.num_questions); END IF;
  IF v_dif <> e.num_questions THEN v_problems := v_problems || format('difficulty distribution sums to %s, expected %s', v_dif, e.num_questions); END IF;
  IF v_topic_sum > e.num_questions THEN v_problems := v_problems || format('topic minimums (%s) exceed question count', v_topic_sum); END IF;
  SELECT count(*) INTO v_bad FROM exam_blueprints b JOIN topics t ON t.id = b.topic_id
   WHERE b.examination_id = p_exam AND b.rule_type = 'TOPIC'
     AND NOT EXISTS (SELECT 1 FROM exam_blueprints s WHERE s.examination_id = p_exam AND s.rule_type='SUBJECT' AND s.subject_id = t.subject_id);
  IF v_bad > 0 THEN v_problems := v_problems || 'topic rule refers to a subject that is not part of the blueprint'; END IF;
  RETURN jsonb_build_object('ok', cardinality(v_problems) = 0, 'problems', to_jsonb(v_problems));
END $$;

-- Scenario 3: one candidate + its question mappings atomically; constraint triggers may abort everything.
CREATE OR REPLACE FUNCTION create_candidate_paper(p_exam bigint, p_no int, p_algo text, p_versions bigint[], p_actor bigint)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE e examinations%ROWTYPE; v_pid bigint; v_hash text;
BEGIN
  PERFORM set_actor(p_actor);
  SELECT * INTO e FROM examinations WHERE id = p_exam FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'PZ: examination % does not exist', p_exam; END IF;
  IF e.status NOT IN ('BLUEPRINT_READY','CANDIDATES_GENERATED') THEN
    RAISE EXCEPTION 'PZ: candidates can only be generated for BLUEPRINT_READY/CANDIDATES_GENERATED exams (is %)', e.status;
  END IF;
  IF cardinality(p_versions) <> e.num_questions THEN
    RAISE EXCEPTION 'PZ: paper has % questions, examination requires %', cardinality(p_versions), e.num_questions;
  END IF;
  SELECT encode(digest(concat_ws('|', p_exam, p_no, p_algo,
           string_agg(v.content_hash, ',' ORDER BY u.ord)), 'sha256'), 'hex') INTO v_hash
  FROM unnest(p_versions) WITH ORDINALITY u(vid, ord) JOIN question_versions v ON v.id = u.vid;
  IF v_hash IS NULL THEN RAISE EXCEPTION 'PZ: unknown question version in paper'; END IF;
  INSERT INTO candidate_papers (examination_id, candidate_no, algorithm_version, integrity_hash, created_by)
  VALUES (p_exam, p_no, p_algo, v_hash, p_actor) RETURNING id INTO v_pid;
  INSERT INTO paper_questions (paper_id, question_version_id, position)
  SELECT v_pid, u.vid, u.ord FROM unnest(p_versions) WITH ORDINALITY u(vid, ord);   -- triggers: approved-only
  IF e.status = 'BLUEPRINT_READY' THEN UPDATE examinations SET status = 'CANDIDATES_GENERATED' WHERE id = p_exam; END IF;
  RETURN v_pid;
END $$;

-- Deterministic, database-side validation of a candidate paper. Writes 4 validator rows.
CREATE OR REPLACE FUNCTION run_paper_constraint_validation(p_paper bigint) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE p candidate_papers%ROWTYPE; e examinations%ROWTYPE; v_problems text[] := '{}'; v_cnt int; v_marks numeric;
        r record; d1 jsonb; v_ok_comp boolean; v_ok_ans boolean; v_ok_exp boolean; v_ok_dup boolean; v_bad int; v_max numeric; v_crit int;
BEGIN
  SELECT * INTO p FROM candidate_papers WHERE id = p_paper FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'PZ: paper % does not exist', p_paper; END IF;
  SELECT * INTO e FROM examinations WHERE id = p.examination_id;
  -- composition
  SELECT count(*), coalesce(sum(v.marks),0) INTO v_cnt, v_marks
    FROM paper_questions pq JOIN question_versions v ON v.id = pq.question_version_id WHERE pq.paper_id = p_paper;
  IF v_cnt <> e.num_questions THEN v_problems := v_problems || format('question count %s <> %s', v_cnt, e.num_questions); END IF;
  IF v_marks <> e.total_marks THEN v_problems := v_problems || format('total marks %s <> %s', v_marks, e.total_marks); END IF;
  FOR r IN SELECT b.rule_type, b.required_count, s.code AS scode, t.name AS tname, b.difficulty,
                  CASE b.rule_type
                    WHEN 'SUBJECT' THEN (SELECT count(*) FROM paper_questions pq JOIN question_versions v ON v.id=pq.question_version_id
                                          JOIN questions q ON q.id=v.question_id WHERE pq.paper_id=p_paper AND q.subject_id=b.subject_id)
                    WHEN 'TOPIC' THEN (SELECT count(*) FROM paper_questions pq JOIN question_versions v ON v.id=pq.question_version_id
                                          JOIN questions q ON q.id=v.question_id WHERE pq.paper_id=p_paper AND q.topic_id=b.topic_id)
                    ELSE (SELECT count(*) FROM paper_questions pq JOIN question_versions v ON v.id=pq.question_version_id
                                          WHERE pq.paper_id=p_paper AND v.difficulty=b.difficulty) END AS actual
           FROM exam_blueprints b LEFT JOIN subjects s ON s.id=b.subject_id LEFT JOIN topics t ON t.id=b.topic_id
           WHERE b.examination_id = p.examination_id LOOP
    IF (r.rule_type = 'TOPIC' AND r.actual < r.required_count) OR (r.rule_type <> 'TOPIC' AND r.actual <> r.required_count) THEN
      v_problems := v_problems || format('%s %s: required %s%s, found %s', r.rule_type,
                      coalesce(r.scode, r.tname, r.difficulty), CASE WHEN r.rule_type='TOPIC' THEN '>=' ELSE '' END, r.required_count, r.actual);
    END IF;
  END LOOP;
  v_ok_comp := cardinality(v_problems) = 0;
  INSERT INTO paper_validations (paper_id, validator, passed, details)
  VALUES (p_paper, 'COMPOSITION', v_ok_comp, jsonb_build_object('problems', to_jsonb(v_problems), 'questions', v_cnt, 'marks', v_marks));
  -- answer integrity: every version hash recomputes and has a sealed key
  SELECT count(*) INTO v_bad FROM paper_questions pq JOIN question_versions v ON v.id = pq.question_version_id
   WHERE pq.paper_id = p_paper AND (recompute_version_hash(v.id) IS DISTINCT FROM v.content_hash);
  v_ok_ans := v_bad = 0;
  INSERT INTO paper_validations (paper_id, validator, passed, details)
  VALUES (p_paper, 'ANSWER_INTEGRITY', v_ok_ans, jsonb_build_object('tampered_or_keyless_versions', v_bad));
  -- exposure
  SELECT coalesce(max(q.exposure_score),0), count(*) FILTER (WHERE q.exposure_level = 'CRITICAL') INTO v_max, v_crit
    FROM paper_questions pq JOIN question_versions v ON v.id = pq.question_version_id JOIN questions q ON q.id = v.question_id
   WHERE pq.paper_id = p_paper;
  v_ok_exp := v_max <= e.max_exposure_score AND v_crit = 0;
  INSERT INTO paper_validations (paper_id, validator, passed, details)
  VALUES (p_paper, 'EXPOSURE', v_ok_exp, jsonb_build_object('max_score', v_max, 'limit', e.max_exposure_score, 'critical', v_crit));
  -- duplicates (two versions of the same question are also a duplicate)
  SELECT count(*) - count(DISTINCT v.question_id) INTO v_bad
    FROM paper_questions pq JOIN question_versions v ON v.id = pq.question_version_id WHERE pq.paper_id = p_paper;
  v_ok_dup := v_bad = 0;
  INSERT INTO paper_validations (paper_id, validator, passed, details)
  VALUES (p_paper, 'DUPLICATES', v_ok_dup, jsonb_build_object('duplicate_questions', v_bad));
  RETURN jsonb_build_object('composition', v_ok_comp, 'answer_integrity', v_ok_ans, 'exposure', v_ok_exp,
                            'duplicates', v_ok_dup, 'problems', to_jsonb(v_problems));
END $$;

CREATE OR REPLACE FUNCTION record_paper_validation(p_paper bigint, p_validator text, p_passed boolean, p_details jsonb)
RETURNS void LANGUAGE sql SECURITY DEFINER AS $$
  INSERT INTO paper_validations (paper_id, validator, passed, details) VALUES (p_paper, p_validator, p_passed, p_details) $$;

-- VALID only when all 7 validators have run (latest result per validator) and passed.
CREATE OR REPLACE FUNCTION finalize_paper_status(p_paper bigint) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE v_n int; v_hard_fail int; v_soft_fail int; v_status text;
BEGIN
  WITH latest AS (SELECT DISTINCT ON (validator) validator, passed FROM paper_validations
                  WHERE paper_id = p_paper ORDER BY validator, id DESC)
  SELECT count(*),
         count(*) FILTER (WHERE NOT passed AND validator IN ('COMPOSITION','ANSWER_INTEGRITY','EXPOSURE','DUPLICATES')),
         count(*) FILTER (WHERE NOT passed AND validator IN ('SIMILARITY','SOLVER','AMBIGUITY'))
    INTO v_n, v_hard_fail, v_soft_fail FROM latest;
  v_status := CASE WHEN v_hard_fail > 0 THEN 'INVALID' WHEN v_n < 7 THEN 'PENDING'
                   WHEN v_soft_fail > 0 THEN 'FLAGGED' ELSE 'VALID' END;
  UPDATE candidate_papers SET validation_status = v_status WHERE id = p_paper AND validation_status <> v_status;
  RETURN v_status;
END $$;

CREATE OR REPLACE FUNCTION select_final_paper(p_exam bigint, p_paper bigint, p_rand bigint, p_actor bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE e examinations%ROWTYPE; rr randomization_records%ROWTYPE;
BEGIN
  PERFORM set_actor(p_actor);
  SELECT * INTO e FROM examinations WHERE id = p_exam FOR UPDATE;
  IF e.status <> 'CANDIDATES_GENERATED' THEN RAISE EXCEPTION 'PZ: final selection requires CANDIDATES_GENERATED (is %)', e.status; END IF;
  SELECT * INTO rr FROM randomization_records WHERE id = p_rand;
  IF NOT FOUND OR rr.purpose <> 'FINAL_PAPER_SELECTION' OR rr.entity_id IS DISTINCT FROM p_exam THEN
    RAISE EXCEPTION 'PZ: a FINAL_PAPER_SELECTION randomization record for this examination is required';
  END IF;
  IF (rr.result->>'selected_paper_id')::bigint IS DISTINCT FROM p_paper THEN
    RAISE EXCEPTION 'PZ: randomization record selects paper %, not %', rr.result->>'selected_paper_id', p_paper;
  END IF;
  UPDATE candidate_papers SET is_final = true WHERE id = p_paper AND examination_id = p_exam AND validation_status = 'VALID';
  IF NOT FOUND THEN RAISE EXCEPTION 'PZ: only a VALID candidate of this examination can be final'; END IF;
  UPDATE examinations SET selected_paper_id = p_paper, status = 'FINAL_SELECTED' WHERE id = p_exam;
END $$;

CREATE OR REPLACE FUNCTION register_release_package(p_exam bigint, p_centre bigint, p_cipher bytea, p_nonce bytea,
        p_commitments jsonb, p_actor bigint) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE e examinations%ROWTYPE; v_id bigint;
BEGIN
  PERFORM set_actor(p_actor);
  SELECT * INTO e FROM examinations WHERE id = p_exam FOR UPDATE;
  IF e.status <> 'FINAL_SELECTED' THEN RAISE EXCEPTION 'PZ: release packages are sealed right after final selection (status %)', e.status; END IF;
  INSERT INTO release_packages (examination_id, paper_id, centre_id, ciphertext, nonce, package_hash, key_commitments, threshold)
  VALUES (p_exam, e.selected_paper_id, p_centre, p_cipher, p_nonce, encode(digest(p_cipher, 'sha256'), 'hex'),
          p_commitments, e.auth_threshold) RETURNING id INTO v_id;
  RETURN v_id;
END $$;

-- Threshold authorization. FOR UPDATE on the exam row serialises concurrent authorities.
CREATE OR REPLACE FUNCTION authorize_release(p_exam bigint, p_authority bigint, p_decision text,
        p_signature text, p_msg_hash text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE e examinations%ROWTYPE; v_cnt int; v_status text;
BEGIN
  PERFORM set_actor(p_authority);
  SELECT * INTO e FROM examinations WHERE id = p_exam FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'PZ: examination % does not exist', p_exam; END IF;
  INSERT INTO release_authorizations (examination_id, authority_id, decision, signature, message_hash)
  VALUES (p_exam, p_authority, p_decision, p_signature, p_msg_hash);          -- triggers enforce eligibility
  SELECT count(*) INTO v_cnt FROM release_authorizations WHERE examination_id = p_exam AND decision = 'APPROVE';
  SELECT status INTO v_status FROM examinations WHERE id = p_exam;
  RETURN jsonb_build_object('approvals', v_cnt, 'threshold', e.auth_threshold, 'status', v_status);
END $$;

CREATE OR REPLACE FUNCTION execute_release(p_exam bigint, p_actor bigint) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE e examinations%ROWTYPE; v_cnt int; v_pk int;
BEGIN
  PERFORM set_actor(p_actor);
  SELECT * INTO e FROM examinations WHERE id = p_exam FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'PZ: examination % does not exist', p_exam; END IF;
  IF e.status = 'RELEASED' THEN RAISE EXCEPTION 'PZ: examination % has already been released', p_exam; END IF;
  IF e.status <> 'AUTHORIZED' THEN RAISE EXCEPTION 'PZ: examination is %, not AUTHORIZED', e.status; END IF;
  SELECT count(*) INTO v_cnt FROM release_authorizations WHERE examination_id = p_exam AND decision = 'APPROVE';
  IF v_cnt < e.auth_threshold THEN RAISE EXCEPTION 'PZ: only % of % required authorizations', v_cnt, e.auth_threshold; END IF;
  IF e.release_not_before IS NOT NULL AND pz_now() < e.release_not_before THEN
    RAISE EXCEPTION 'PZ: release window opens at %', e.release_not_before;
  END IF;
  UPDATE release_packages SET status = 'RELEASED', released_at = pz_now() WHERE examination_id = p_exam;
  GET DIAGNOSTICS v_pk = ROW_COUNT;
  UPDATE examinations SET status = 'RELEASED', released_at = pz_now() WHERE id = p_exam;
  RETURN jsonb_build_object('released', true, 'packages', v_pk, 'approvals', v_cnt);
END $$;

CREATE OR REPLACE FUNCTION generate_exam_statistics(p_exam bigint) RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER AS $$
  SELECT jsonb_build_object(
    'examination_id', e.id, 'status', e.status,
    'candidates', (SELECT count(*) FROM candidate_papers c WHERE c.examination_id = e.id),
    'valid_candidates', (SELECT count(*) FROM candidate_papers c WHERE c.examination_id = e.id AND validation_status = 'VALID'),
    'flagged_candidates', (SELECT count(*) FROM candidate_papers c WHERE c.examination_id = e.id AND validation_status = 'FLAGGED'),
    'approvals', (SELECT count(*) FROM release_authorizations a WHERE a.examination_id = e.id AND decision = 'APPROVE'),
    'threshold', e.auth_threshold,
    'avg_exposure_final', (SELECT round(avg(q.exposure_score),2) FROM paper_questions pq JOIN question_versions v ON v.id=pq.question_version_id
                           JOIN questions q ON q.id=v.question_id WHERE pq.paper_id = e.selected_paper_id),
    'difficulty_mix_final', (SELECT coalesce(jsonb_object_agg(d, n), '{}'::jsonb) FROM (
        SELECT v.difficulty d, count(*) n FROM paper_questions pq JOIN question_versions v ON v.id=pq.question_version_id
        WHERE pq.paper_id = e.selected_paper_id GROUP BY v.difficulty) x))
  FROM examinations e WHERE e.id = p_exam $$;

-- ---------------------------------------------------------------- users (admin)
CREATE OR REPLACE FUNCTION create_user(p_username text, p_email text, p_name text, p_hash text, p_inst bigint,
        p_roles text[], p_pubkey text, p_fingerprint text, p_actor bigint) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE v_id bigint; r text;
BEGIN
  IF p_actor IS NOT NULL THEN
    PERFORM set_actor(p_actor);
    IF NOT user_has_role(p_actor, 'ADMIN') THEN RAISE EXCEPTION 'PZ: only administrators manage users'; END IF;
  END IF;
  INSERT INTO users (username, email, full_name, password_hash, institution_id)
  VALUES (lower(p_username), p_email, p_name, p_hash, p_inst) RETURNING id INTO v_id;
  FOREACH r IN ARRAY p_roles LOOP
    INSERT INTO user_roles (user_id, role_id) SELECT v_id, id FROM roles WHERE code = r;
    IF NOT FOUND THEN RAISE EXCEPTION 'PZ: unknown role %', r; END IF;
  END LOOP;
  IF p_pubkey IS NOT NULL THEN
    INSERT INTO security_credentials (user_id, credential_type, public_key, fingerprint)
    VALUES (v_id, 'ED25519_SIGNING', p_pubkey, p_fingerprint);
  END IF;
  PERFORM log_audit_event(p_actor, 'USER_CREATED', 'user', v_id::text, 'NOTICE', jsonb_build_object('roles', p_roles));
  RETURN v_id;
END $$;

-- ---------------------------------------------------------------- materialized view maintenance
CREATE OR REPLACE FUNCTION refresh_materialized_views() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE m text; t0 timestamptz; n int := 0;
BEGIN
  FOREACH m IN ARRAY ARRAY['mv_exam_statistics','mv_reviewer_performance','mv_subject_question_distribution',
                           'mv_monthly_security_events','mv_question_exposure_analytics'] LOOP
    t0 := clock_timestamp();
    EXECUTE format('REFRESH MATERIALIZED VIEW %I', m);
    INSERT INTO matview_refresh_log (view_name, duration_ms)
    VALUES (m, round((extract(epoch FROM clock_timestamp() - t0) * 1000)::numeric, 2));
    n := n + 1;
  END LOOP;
  RETURN n;
END $$;

-- Lock every SECURITY DEFINER function to a safe search_path.
DO $$ DECLARE f record; BEGIN
  FOR f IN SELECT p.oid::regprocedure AS sig FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
           WHERE n.nspname = 'public' AND p.prosecdef LOOP
    EXECUTE format('ALTER FUNCTION %s SET search_path = public, pg_temp', f.sig);
  END LOOP;
END $$;
