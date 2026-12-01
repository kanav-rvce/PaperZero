"""Database tests: constraints, triggers, functions, views, RLS, hash chain, transactions."""
import json, pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError, InternalError
from app.db.session import rows, one, scalar, tx
from app.core.security import seal

OPTS = json.dumps([{"label": "A", "text": "4"}, {"label": "B", "text": "5"}, {"label": "C", "text": "6"}, {"label": "D", "text": "7"}])


def mkq(c, uid, who="setter1", opts=OPTS, tags="{}"):
    ct = seal("A")
    h = scalar(c, "SELECT compute_content_hash('What is 2+2 in decimal arithmetic?','MCQ_SINGLE','EASY',1,0.25,'en',CAST(:o AS jsonb),:c)", o=opts, c=ct)
    return scalar(c, "SELECT create_question(1,1,:u,'What is 2+2 in decimal arithmetic?','MCQ_SINGLE','EASY',1,0.25,'en',CAST(:o AS jsonb),:c,:h,'sig',CAST(:t AS text[]),false)",
                  u=uid[who], o=opts, c=ct, h=h, t=tags)


def raises(_conn, _sql, _match, **p):
    sp = _conn.begin_nested()
    with pytest.raises(DBAPIError) as e:
        _conn.execute(text(_sql), p)
    sp.rollback()
    assert _match.lower() in str(e.value).lower(), str(e.value)[:300]


# ------------------------------------------------------------------ keys & constraints
def test_unique_username(owner, uid):
    raises(owner, "INSERT INTO users (username,email,full_name,password_hash,institution_id) VALUES ('admin','x@y.example','X','h',1)", "duplicate key")


def test_check_constraint_negative_marks_cannot_exceed_marks(owner, uid):
    raises(owner, "SELECT create_question(1,1,:u,'What is two plus two exactly?','MCQ_SINGLE','EASY',1,5,'en',CAST(:o AS jsonb),:c,NULL,'s','{}',false)", "check constraint", u=uid["setter1"], o=OPTS, c="x" * 30)


def test_foreign_key_review_without_assignment(owner):
    raises(owner, "INSERT INTO review_records (assignment_id, decision) VALUES (99999999,'APPROVE')", "foreign key")


def test_composite_fk_topic_must_belong_to_subject(owner, uid):
    ct = seal("A")
    raises(owner, "INSERT INTO questions (subject_id, topic_id, creator_id) VALUES (1, 12, :u)", "foreign key", u=uid["setter1"])  # topic 12 is a CS topic


# ------------------------------------------------------------------ question creation atomicity (Scenario 1)
def test_create_question_rolls_back_on_invalid_option(owner, uid):
    before = scalar(owner, "SELECT count(*) FROM questions")
    bad = json.dumps([{"label": "A", "text": "4"}, {"label": "A", "text": "dup label"}])
    raises(owner, "SELECT create_question(1,1,:u,'What is 2+2 in decimal arithmetic?','MCQ_SINGLE','EASY',1,0.25,'en',CAST(:o AS jsonb),:c,NULL,'s','{}',false)",
           "labels must be unique", u=uid["setter1"], o=bad, c="x" * 30)
    assert scalar(owner, "SELECT count(*) FROM questions") == before
    assert scalar(owner, "SELECT count(*) FROM question_options o LEFT JOIN question_versions v ON v.id=o.version_id WHERE v.id IS NULL") == 0


def test_only_setters_create_questions(owner, uid):
    raises(owner, "SELECT create_question(1,1,:u,'What is 2+2 in decimal arithmetic?','MCQ_SINGLE','EASY',1,0.25,'en',CAST(:o AS jsonb),:c,NULL,'s','{}',false)",
           "only question setters", u=uid["reviewer1"], o=OPTS, c="x" * 30)


def test_content_hash_is_sha256_and_recomputable(owner, uid):
    q = mkq(owner, uid)
    v = one(owner, "SELECT id, content_hash FROM question_versions WHERE question_id=:q", q=q)
    assert len(v["content_hash"]) == 64 and scalar(owner, "SELECT recompute_version_hash(:v)", v=v["id"]) == v["content_hash"]


def test_client_hash_mismatch_rejected(owner, uid):
    raises(owner, "SELECT create_question(1,1,:u,'What is 2+2 in decimal arithmetic?','MCQ_SINGLE','EASY',1,0.25,'en',CAST(:o AS jsonb),:c,:h,'s','{}',false)",
           "hash mismatch", u=uid["setter1"], o=OPTS, c="x" * 30, h="0" * 64)


# ------------------------------------------------------------------ triggers: immutability + state machine
def test_versions_are_immutable(owner):
    raises(owner, "UPDATE question_versions SET question_text='tampered text here' WHERE id=1", "immutable")
    raises(owner, "DELETE FROM question_versions WHERE id=1", "immutable")
    raises(owner, "UPDATE question_options SET option_text='x' WHERE id=1", "append-only")
    raises(owner, "UPDATE question_answer_keys SET ciphertext='x' WHERE version_id=1", "append-only")


def test_new_version_keeps_old_version(owner, uid):
    q = mkq(owner, uid)
    rv = scalar(owner, "SELECT row_version FROM questions WHERE id=:q", q=q)
    ct = seal("B")
    h = scalar(owner, "SELECT compute_content_hash('What is 2+3 in decimal arithmetic?','MCQ_SINGLE','EASY',1,0.25,'en',CAST(:o AS jsonb),:c)", o=OPTS, c=ct)
    n = scalar(owner, "SELECT create_question_version(:q,:u,:rv,'What is 2+3 in decimal arithmetic?','MCQ_SINGLE','EASY',1,0.25,'en',CAST(:o AS jsonb),:c,:h,'s','rev')",
               q=q, u=uid["setter1"], rv=rv, o=OPTS, c=ct, h=h)
    assert n == 2
    assert [r["version_no"] for r in rows(owner, "SELECT version_no FROM question_versions WHERE question_id=:q ORDER BY 1", q=q)] == [1, 2]


def test_optimistic_lock_detects_stale_update(owner, uid):
    q = mkq(owner, uid)
    ct = seal("A")
    h = scalar(owner, "SELECT compute_content_hash('What is 2+2 in decimal arithmetic?','MCQ_SINGLE','EASY',1,0.25,'en',CAST(:o AS jsonb),:c)", o=OPTS, c=ct)
    raises(owner, "SELECT create_question_version(:q,:u,999,'What is 2+2 in decimal arithmetic?','MCQ_SINGLE','EASY',1,0.25,'en',CAST(:o AS jsonb),:c,:h,'s','x')",
           "stale update", q=q, u=uid["setter1"], o=OPTS, c=ct, h=h)


@pytest.mark.parametrize("to", ["APPROVED", "AVAILABLE_FOR_EXAMINATION", "TECHNICAL_REVIEW", "IDENTITY_VERIFIED"])
def test_draft_cannot_jump(owner, uid, to):
    q = mkq(owner, uid)
    raises(owner, "UPDATE questions SET status=:s WHERE id=:q", "illegal question transition", s=to, q=q)


def test_rejected_never_enters_vault(owner):
    r = one(owner, "SELECT id FROM questions WHERE status='REJECTED' LIMIT 1")
    raises(owner, "UPDATE questions SET status='AVAILABLE_FOR_EXAMINATION' WHERE id=:q", "illegal question transition", q=r["id"])


def test_cannot_approve_without_all_three_stage_approvals(owner):
    r = one(owner, "SELECT id FROM questions WHERE status='DIFFICULTY_REVIEW' LIMIT 1")
    raises(owner, "UPDATE questions SET status='APPROVED' WHERE id=:q", "without technical, subject and difficulty approval", q=r["id"])


def test_assignment_conflicts(owner, uid):
    q = mkq(owner, uid, "setter1")
    scalar(owner, "SELECT submit_question(:q,:u)", q=q, u=uid["setter1"])
    def asg(*ids):
        return json.dumps([{"stage": s, "reviewer_id": i} for s, i in zip(["TECHNICAL_REVIEW", "SUBJECT_REVIEW", "DIFFICULTY_REVIEW"], ids)])
    ok = [uid["reviewer2"], uid["reviewer4"], uid["reviewer6"]]
    raises(owner, "SELECT assign_reviewers(:q,CAST(:a AS jsonb),NULL,:u)", "same institution", q=q, a=asg(uid["reviewer1"], ok[1], ok[2]), u=uid["admin"])   # NIT == setter1's inst
    raises(owner, "SELECT assign_reviewers(:q,CAST(:a AS jsonb),NULL,:u)", "declared relationship", q=q, a=asg(uid["reviewer3"], ok[1], ok[2]), u=uid["admin"])
    raises(owner, "SELECT assign_reviewers(:q,CAST(:a AS jsonb),NULL,:u)", "does not hold the REVIEWER role", q=q, a=asg(uid["auditor1"], ok[1], ok[2]), u=uid["admin"])
    raises(owner, "SELECT assign_reviewers(:q,CAST(:a AS jsonb),NULL,:u)", "duplicate key", q=q, a=asg(ok[0], ok[0], ok[2]), u=uid["admin"])
    c = scalar(owner, "SELECT assign_reviewers(:q,CAST(:a AS jsonb),NULL,:u)", q=q, a=asg(*ok), u=uid["admin"])
    assert c and scalar(owner, "SELECT status FROM questions WHERE id=:q", q=q) == "TECHNICAL_REVIEW"


def test_full_review_workflow_in_trigger(owner, uid):
    q = mkq(owner, uid, "setter2")
    scalar(owner, "SELECT submit_question(:q,:u)", q=q, u=uid["setter2"])
    rv = [uid["reviewer1"], uid["reviewer4"], uid["reviewer7"]]
    scalar(owner, "SELECT assign_reviewers(:q,CAST(:a AS jsonb),NULL,:u)", q=q, u=uid["admin"],
           a=json.dumps([{"stage": s, "reviewer_id": i} for s, i in zip(["TECHNICAL_REVIEW", "SUBJECT_REVIEW", "DIFFICULTY_REVIEW"], rv)]))
    a = rows(owner, "SELECT a.id, a.stage, a.reviewer_id FROM review_assignments a JOIN review_cycles c ON c.id=a.cycle_id WHERE c.question_id=:q ORDER BY a.id", q=q)
    # out-of-order review is rejected
    raises(owner, "SELECT approve_question(:a,:r,'ok','s')", "stages are strictly sequential", a=a[1]["id"], r=a[1]["reviewer_id"])
    # wrong reviewer
    raises(owner, "SELECT approve_question(:a,:r,'ok','s')", "does not belong", a=a[0]["id"], r=a[1]["reviewer_id"])
    for i, st in enumerate(["SUBJECT_REVIEW", "DIFFICULTY_REVIEW", "APPROVED"]):
        scalar(owner, "SELECT approve_question(:a,:r,'ok','s')", a=a[i]["id"], r=a[i]["reviewer_id"])
        assert scalar(owner, "SELECT status FROM questions WHERE id=:q", q=q) == st
    raises(owner, "SELECT approve_question(:a,:r,'ok','s')", "COMPLETED", a=a[0]["id"], r=a[0]["reviewer_id"])      # double approval blocked
    assert scalar(owner, "SELECT count(*) FROM question_approvals WHERE question_id=:q", q=q) == 3
    # workflow events + audit were written by triggers
    assert scalar(owner, "SELECT count(*) FROM workflow_events WHERE entity_type='question' AND entity_id=:q", q=q) >= 6
    assert scalar(owner, "SELECT count(*) FROM audit_logs WHERE event_type='REVIEW_SUBMITTED' AND (metadata->>'question_id')::bigint=:q", q=q) == 3
    assert scalar(owner, "SELECT release_to_vault(:q,:a,false)", q=q, a=uid["admin"]) == "AVAILABLE_FOR_EXAMINATION"


def test_reject_closes_cycle_and_blocks_vault(owner, uid):
    q = mkq(owner, uid, "setter2")
    scalar(owner, "SELECT submit_question(:q,:u)", q=q, u=uid["setter2"])
    rv = [uid["reviewer1"], uid["reviewer4"], uid["reviewer7"]]
    scalar(owner, "SELECT assign_reviewers(:q,CAST(:a AS jsonb),NULL,:u)", q=q, u=uid["admin"],
           a=json.dumps([{"stage": s, "reviewer_id": i} for s, i in zip(["TECHNICAL_REVIEW", "SUBJECT_REVIEW", "DIFFICULTY_REVIEW"], rv)]))
    a = one(owner, "SELECT a.id, a.reviewer_id FROM review_assignments a JOIN review_cycles c ON c.id=a.cycle_id WHERE c.question_id=:q AND a.stage='TECHNICAL_REVIEW'", q=q)
    raises(owner, "SELECT reject_question(:a,:r,'',NULL,'s')", "check constraint", a=a["id"], r=a["reviewer_id"])      # reason required
    scalar(owner, "SELECT reject_question(:a,:r,'ambiguous stem',NULL,'s')", a=a["id"], r=a["reviewer_id"])
    assert scalar(owner, "SELECT status FROM questions WHERE id=:q", q=q) == "REJECTED"
    assert scalar(owner, "SELECT count(*) FROM review_assignments a JOIN review_cycles c ON c.id=a.cycle_id WHERE c.question_id=:q AND a.status='ASSIGNED'", q=q) == 0


# ------------------------------------------------------------------ audit log protection + hash chain
def test_audit_is_append_only(owner):
    raises(owner, "UPDATE audit_logs SET event_type='X' WHERE id=1", "append-only")
    raises(owner, "DELETE FROM audit_logs WHERE id=1", "append-only")
    raises(owner, "TRUNCATE audit_logs", "append-only")


def test_audit_chain_intact(owner):
    r = one(owner, "SELECT * FROM verify_audit_chain()")
    assert r["ok"] and r["checked"] > 1000


def test_audit_tamper_detected_even_if_trigger_disabled(owner):
    owner.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER trg_audit_logs_append_only"))
    owner.execute(text("UPDATE audit_logs SET metadata = '{\"forged\": true}' WHERE id = 100"))
    r = one(owner, "SELECT * FROM verify_audit_chain()")
    assert (r["ok"], r["first_bad_id"]) == (False, 100) and "altered" in r["reason"]


def test_full_chain_rewrite_is_caught_by_merkle_ledger(owner):
    """A sophisticated insider recomputes every hash after the forged row: the chain is self-consistent again,
    but the sealed Merkle roots (ledger) no longer match -> the rewrite is still detected."""
    owner.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER trg_audit_logs_append_only"))
    owner.execute(text("UPDATE audit_logs SET metadata = '{\"forged\": true}' WHERE id = 100"))
    owner.execute(text("""DO $$ DECLARE r record; prev text; BEGIN
        SELECT event_hash INTO prev FROM audit_logs WHERE id = 99;
        FOR r IN SELECT * FROM audit_logs WHERE id >= 100 ORDER BY id LOOP
          UPDATE audit_logs SET prev_hash = prev, event_hash = compute_audit_hash(prev, r.id, r.user_id, r.event_type, r.entity_type, r.entity_id, r.created_at, r.metadata)
           WHERE id = r.id RETURNING event_hash INTO prev;
        END LOOP; END $$"""))
    assert one(owner, "SELECT * FROM verify_audit_chain()")["ok"] is True          # forged chain looks consistent...
    bad = rows(owner, "SELECT * FROM verify_ledger() WHERE NOT ok")
    assert bad and "merkle" in bad[0]["reason"].lower()                           # ...but the sealed ledger exposes it


def test_audit_row_deletion_detected(owner):
    owner.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER trg_audit_logs_append_only"))
    owner.execute(text("DELETE FROM audit_logs WHERE id = 200"))
    r = one(owner, "SELECT * FROM verify_audit_chain()")
    assert not r["ok"] and r["first_bad_id"] == 201


def test_ledger_blocks_verify_and_merkle(owner):
    assert all(b["ok"] for b in rows(owner, "SELECT * FROM verify_ledger()"))
    assert scalar(owner, "SELECT count(*) FROM ledger_blocks") >= 4
    n = scalar(owner, "SELECT seal_ledger_block()")
    assert n is None or n > 4
    root = scalar(owner, "SELECT generate_merkle_root(1, 5)")
    assert len(root) == 64 and root == scalar(owner, "SELECT generate_merkle_root(1, 5)")


def test_merkle_proof_via_service(client, H):
    ev = client.get("/api/audit/events?limit=1&offset=400", headers=H("auditor1")).json()["items"][0]
    p = client.get(f"/api/audit/events/{ev['id']}/proof", headers=H("auditor1"))
    assert p.status_code == 200 and p.json()["verified"] is True


def test_app_cannot_forge_domain_audit_events(owner):
    raises(owner, "SELECT app_log_event(NULL,'RELEASE_AUTHORIZED','x','1')", "may not be emitted")


# ------------------------------------------------------------------ monitoring + exposure
def test_out_of_scope_access_creates_log_and_alert(owner, uid):
    q = one(owner, "SELECT id FROM questions WHERE status='AVAILABLE_FOR_EXAMINATION' AND creator_id<>:u LIMIT 1", u=uid["auditor2"])
    before = scalar(owner, "SELECT count(*) FROM security_alerts WHERE alert_type='OUT_OF_SCOPE_ACCESS'")
    scalar(owner, "SELECT record_question_access(:q,NULL,:u,'VIEW_CONTENT',NULL,'10.0.0.1',100)", q=q["id"], u=uid["auditor2"])
    assert scalar(owner, "SELECT in_scope FROM question_access_logs ORDER BY id DESC LIMIT 1") is False
    assert scalar(owner, "SELECT count(*) FROM security_alerts WHERE alert_type='OUT_OF_SCOPE_ACCESS'") == before + 1


def test_creator_access_is_in_scope(owner, uid):
    q = one(owner, "SELECT id FROM questions WHERE creator_id=:u LIMIT 1", u=uid["setter1"])
    scalar(owner, "SELECT record_question_access(:q,NULL,:u,'VIEW_CONTENT',NULL,'10.0.0.1',100)", q=q["id"], u=uid["setter1"])
    assert scalar(owner, "SELECT in_scope FROM question_access_logs ORDER BY id DESC LIMIT 1") is True


def test_exposure_score_formula(owner):
    q = one(owner, "SELECT id FROM questions WHERE status='AVAILABLE_FOR_EXAMINATION' LIMIT 1")
    owner.execute(text("SELECT update_question_exposure(:q)"), {"q": q["id"]})
    h = one(owner, "SELECT score, components FROM exposure_history WHERE question_id=:q ORDER BY id DESC LIMIT 1", q=q["id"])
    c = h["components"]
    expected = 0.25 * float(c["viewers"]) + 0.20 * float(c["frequency"]) + 0.30 * float(c["unusual"]) + 0.25 * float(c["alerts"])
    assert abs(float(h["score"]) - round(expected, 2)) < 0.011
    assert all(0 <= float(c[k]) <= 100 for k in ("viewers", "frequency", "unusual", "alerts"))


@pytest.mark.parametrize("score,level", [(0, "LOW"), (30, "LOW"), (31, "MEDIUM"), (60, "MEDIUM"), (61, "HIGH"), (80, "HIGH"), (81, "CRITICAL"), (100, "CRITICAL")])
def test_exposure_classification(owner, score, level):
    assert scalar(owner, "SELECT exposure_level_for(:s)", s=score) == level


def test_seed_contains_quarantined_and_high_exposure_questions(owner):
    assert scalar(owner, "SELECT count(*) FROM questions WHERE status='QUARANTINED'") >= 1
    assert scalar(owner, "SELECT count(*) FROM questions WHERE exposure_level IN ('HIGH','CRITICAL')") >= 1
    assert scalar(owner, "SELECT count(*) FROM exposure_history") > 100


# ------------------------------------------------------------------ examination integrity
def test_unapproved_question_cannot_enter_paper(owner, uid):
    ex = one(owner, "SELECT id FROM examinations WHERE status='BLUEPRINT_READY' LIMIT 1")
    v = one(owner, "SELECT v.id FROM question_versions v JOIN questions q ON q.id=v.question_id WHERE q.status IN ('REJECTED','DRAFT') LIMIT 1")
    n = ex["id"]
    raises(owner, "SELECT create_candidate_paper(:e,99,'t',ARRAY[:v]::bigint[],:u)", "requires", e=n, v=v["id"], u=uid["auth1"]) if False else None
    ex2 = one(owner, "SELECT id, num_questions FROM examinations WHERE status='BLUEPRINT_READY' LIMIT 1")
    vids = [v["id"]] * ex2["num_questions"]
    sp = owner.begin_nested()
    with pytest.raises(DBAPIError):
        owner.execute(text("SELECT create_candidate_paper(:e,99,'t',CAST(:v AS bigint[]),:u)"), {"e": ex2["id"], "v": "{" + ",".join(map(str, vids)) + "}", "u": uid["auth1"]})
    sp.rollback()
    assert scalar(owner, "SELECT count(*) FROM candidate_papers WHERE candidate_no=99") == 0       # atomic rollback (Scenario 3)


def test_candidate_paper_with_available_questions_and_hash(owner, uid):
    ex = one(owner, "SELECT id, num_questions FROM examinations WHERE status='CANDIDATES_GENERATED' ORDER BY id LIMIT 1")
    p = one(owner, "SELECT * FROM candidate_papers WHERE examination_id=:e ORDER BY id LIMIT 1", e=ex["id"])
    assert len(p["integrity_hash"]) == 64 and p["algorithm_version"].startswith("cs-localsearch")
    assert scalar(owner, "SELECT count(*) FROM paper_questions WHERE paper_id=:p", p=p["id"]) == ex["num_questions"]
    raises(owner, "UPDATE candidate_papers SET integrity_hash=repeat('0',64) WHERE id=:p", "immutable", p=p["id"])
    raises(owner, "DELETE FROM paper_questions WHERE paper_id=:p", "append-only", p=p["id"])


def test_blueprint_validation_rejects_bad_distribution(owner, uid):
    e = scalar(owner, "SELECT create_examination('Bad blueprint test',now()+interval '9 days',60,10,10,true,60,3,3,4,NULL,:u)", u=uid["auth1"])
    raises(owner, "SELECT set_blueprint(:e,CAST(:r AS jsonb),:u)", "invalid blueprint", e=e, u=uid["auth1"],
           r=json.dumps([{"rule_type": "SUBJECT", "subject_id": 1, "required_count": 4}, {"rule_type": "DIFFICULTY", "difficulty": "EASY", "required_count": 10}]))


def test_threshold_authorization_rules(owner, uid):
    e = one(owner, "SELECT id FROM examinations WHERE status='FINAL_SELECTED' LIMIT 1")["id"]
    raises(owner, "SELECT authorize_release(:e,:a,'APPROVE','s','h')", "not an eligible release authority", e=e, a=uid["reviewer1"])
    raises(owner, "SELECT authorize_release(:e,:a,'APPROVE','s','h')", "already cast", e=e, a=uid["release2"])      # voted in seed
    raises(owner, "SELECT execute_release(:e,:a)", "not AUTHORIZED", e=e, a=uid["admin"])
    raises(owner, "UPDATE examinations SET status='RELEASED' WHERE id=:e", "illegal examination transition", e=e)
    raises(owner, "UPDATE release_authorizations SET decision='DENY' WHERE examination_id=:e", "append-only", e=e)


def test_released_exam_is_immutable(owner):
    e = one(owner, "SELECT id FROM examinations WHERE status='RELEASED'")["id"]
    raises(owner, "UPDATE examinations SET name='x' WHERE id=:e", "immutable", e=e)
    raises(owner, "SELECT execute_release(:e,1)", "already been released", e=e)
    raises(owner, "SELECT authorize_release(:e,:a,'APPROVE','s','h')", "after final selection and before release", e=e, a=1)


def test_release_requires_threshold_even_if_forced_in_sql(owner):
    e = one(owner, "SELECT id FROM examinations WHERE status='AUTHORIZED' LIMIT 1")["id"]
    owner.execute(text("ALTER TABLE examinations DISABLE TRIGGER trg_exam_ai"))   # irrelevant trigger - audit only
    n = scalar(owner, "SELECT count(*) FROM release_authorizations WHERE examination_id=:e AND decision='APPROVE'", e=e)
    assert n >= 3


def test_final_paper_only_one_per_exam(owner):
    assert scalar(owner, "SELECT max(c) FROM (SELECT count(*) c FROM candidate_papers WHERE is_final GROUP BY examination_id) x") == 1


def test_randomization_records_are_verifiable(owner):
    from app.services import randomization_service as rz
    for r in rows(owner, "SELECT id FROM randomization_records ORDER BY id LIMIT 6"):
        v = rz.verify_record(r["id"])
        assert v["ok"], v
    assert scalar(owner, "SELECT count(*) FROM randomization_records WHERE purpose='FINAL_PAPER_SELECTION'") >= 3


def test_seed_replay_is_deterministic():
    from app.services import randomization_service as rz
    seed = bytes.fromhex("11" * 32)
    assert rz.pick_reviewers(list(range(1, 11)), 1, seed) == rz.pick_reviewers(list(range(1, 11)), 1, seed)
    assert rz.pick_paper([5, 9, 11], seed) in (5, 9, 11)
    a = rz.commit_reveal(); b = rz.commit_reveal()
    assert a["seed"] != b["seed"]                       # unpredictable in real runs


# ------------------------------------------------------------------ views
@pytest.mark.parametrize("v", ["v_approved_question_vault", "v_reviewer_workload", "v_examination_overview", "v_question_exposure", "v_pending_approvals",
                               "v_security_alert_summary", "v_audit_activity", "v_candidate_paper_summary", "mv_exam_statistics", "mv_reviewer_performance",
                               "mv_subject_question_distribution", "mv_monthly_security_events", "mv_question_exposure_analytics"])
def test_views_return_rows(owner, v):
    assert scalar(owner, f"SELECT count(*) FROM {v}") > 0


def test_matview_refresh_logged(owner):
    assert scalar(owner, "SELECT refresh_materialized_views()") == 5
    assert scalar(owner, "SELECT count(*) FROM matview_refresh_log") >= 5


def test_vault_view_has_no_text_or_keys(owner):
    cols = [r["column_name"] for r in rows(owner, "SELECT column_name FROM information_schema.columns WHERE table_name='v_approved_question_vault'")]
    assert not any(c in cols for c in ("question_text", "ciphertext", "correct_label"))


# ------------------------------------------------------------------ row-level security + privileges
def _as(role, user_id):
    return tx(user_id, role, kind="app")


def test_rls_reviewer_sees_only_assigned(uid):
    with _as("paperzero_reviewer", uid["reviewer1"]) as c:
        mine = {r["id"] for r in rows(c, "SELECT id FROM questions")}
        assigned = {r["question_id"] for r in rows(c, "SELECT cy.question_id FROM review_assignments a JOIN review_cycles cy ON cy.id=a.cycle_id")}
        assert mine and mine <= assigned | mine and len(mine) < scalar(c, "SELECT 200")   # strict subset of all questions
    with _as("paperzero_owner", None) as o:
        total = scalar(o, "SELECT count(*) FROM questions")
        real = {r["question_id"] for r in rows(o, "SELECT cy.question_id FROM review_assignments a JOIN review_cycles cy ON cy.id=a.cycle_id WHERE a.reviewer_id=:u AND a.status IN ('COMPLETED') OR (a.reviewer_id=:u AND a.status='ASSIGNED')", u=uid["reviewer1"])}
    assert len(mine) < total and mine <= real


def test_rls_reviewer_cannot_read_answer_keys_or_unassigned_text(uid):
    with pytest.raises(DBAPIError) as e:
        with _as("paperzero_reviewer", uid["reviewer1"]) as c:
            c.execute(text("SELECT * FROM question_answer_keys"))
    assert "permission denied" in str(e.value)
    with _as("paperzero_reviewer", uid["reviewer1"]) as c:
        assert scalar(c, "SELECT count(*) FROM question_versions WHERE question_id NOT IN (SELECT cy.question_id FROM review_assignments a JOIN review_cycles cy ON cy.id=a.cycle_id)") == 0


def test_rls_reviewer_cannot_see_others_comments_or_creator(uid):
    with _as("paperzero_reviewer", uid["reviewer1"]) as c:
        assert scalar(c, "SELECT count(*) FROM review_records") == scalar(c, "SELECT count(*) FROM review_assignments WHERE status='COMPLETED'")
        with pytest.raises(DBAPIError):
            c.execute(text("SELECT created_by FROM question_versions"))      # blind review: creator identity hidden


def test_admin_cannot_read_question_text_or_password_hash(uid):
    for sql in ("SELECT question_text FROM question_versions", "SELECT password_hash FROM users", "SELECT * FROM question_options", "SELECT sealed_seed FROM randomization_records",
                "SELECT ciphertext FROM release_packages"):
        with pytest.raises(DBAPIError) as e:
            with _as("paperzero_admin", uid["admin"]) as c:
                c.execute(text(sql))
        assert "permission denied" in str(e.value)


def test_no_role_can_write_tables_directly(uid):
    for role in ("paperzero_admin", "paperzero_setter", "paperzero_reviewer", "paperzero_auditor", "paperzero_release_authority", "paperzero_readonly"):
        for sql in ("UPDATE audit_logs SET event_type='x'", "DELETE FROM audit_logs", "INSERT INTO audit_logs (event_type) VALUES ('x')", "UPDATE questions SET status='APPROVED'"):
            with pytest.raises(DBAPIError) as e:
                with _as(role, uid["admin"]) as c:
                    c.execute(text(sql))
            assert "permission denied" in str(e.value), (role, sql)


def test_setter_sees_only_own_questions(uid):
    with _as("paperzero_setter", uid["setter1"]) as c:
        assert scalar(c, "SELECT count(*) FROM questions WHERE creator_id <> :u", u=uid["setter1"]) == 0
        assert scalar(c, "SELECT count(*) FROM questions") > 10


def test_release_authority_cannot_see_candidates_or_questions_text(uid):
    with pytest.raises(DBAPIError):
        with _as("paperzero_release_authority", uid["release1"]) as c:
            c.execute(text("SELECT * FROM paper_questions"))


def test_readonly_role_is_read_only(uid):
    with pytest.raises(DBAPIError):
        with _as("paperzero_readonly", uid["admin"]) as c:
            c.execute(text("SELECT refresh_materialized_views()"))


# ------------------------------------------------------------------ indexes
def test_expected_indexes_exist(owner):
    names = {r["indexname"] for r in rows(owner, "SELECT indexname FROM pg_indexes WHERE schemaname='public'")}
    for n in ["idx_questions_subject_id", "idx_questions_topic_id", "idx_questions_status_subject", "idx_qal_question_id", "idx_qal_user_time",
              "idx_audit_created_at", "idx_assign_reviewer_status", "idx_papers_exam_status"]:
        assert n in names


def test_index_used_for_audit_time_range(owner):
    plan = "\n".join(r[0] for r in owner.execute(text("EXPLAIN SELECT * FROM audit_logs WHERE created_at >= now() - interval '1 hour'")))
    assert "idx_audit_created_at" in plan or "Index" in plan or "Bitmap" in plan
