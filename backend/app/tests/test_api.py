"""API tests against the seeded database (authentication, RBAC, lifecycle, answer-key protection, security, audit)."""
import json, random
import pytest
from app.seed_data.question_bank import build_bank
from app.core.demo_accounts import demo_password

PW = demo_password("auditor2")


def new_question(client, H, who="setter3", subject=3, topic=7, **over):
    body = {"subject_id": subject, "topic_id": topic, "question_text": "How many moles are present in 88 g of CO2? (Molar mass 44 g/mol)", "question_type": "MCQ_SINGLE",
            "difficulty": "MEDIUM", "marks": 2, "negative_marks": 0.5, "language": "en",
            "options": [{"label": "A", "text": "1 mol"}, {"label": "B", "text": "2 mol"}, {"label": "C", "text": "4 mol"}, {"label": "D", "text": "0.5 mol"}],
            "correct_label": "B", "tags": ["pytest"]}
    body.update(over)
    r = client.post("/api/questions", json=body, headers=H(who))
    return r


# ---------------------------------------------------------------- authentication
def test_login_and_me(client, tokens, H):
    assert {"admin", "setter1", "reviewer1", "auditor1", "release1"} <= set(tokens)
    me = client.get("/api/auth/me", headers=H("admin")).json()
    assert me["roles"] == ["ADMIN"]
    assert "password" not in json.dumps(me)


def test_bad_login_and_unknown_user_audited(client):
    assert client.post("/api/auth/login", json={"username": "admin", "password": "wrong-password-1"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "ghost", "password": "wrong-password-1"}).status_code == 401


def test_requires_token(client):
    assert client.get("/api/questions").status_code == 401
    assert client.get("/api/questions", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_logout_revokes_session(client):
    t = client.post("/api/auth/login", json={"username": "auditor2", "password": PW}).json()["access_token"]
    h = {"Authorization": f"Bearer {t}"}
    assert client.get("/api/auth/me", headers=h).status_code == 200
    assert client.post("/api/auth/logout", headers=h).status_code == 200
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_account_lockout_after_failed_attempts(client, H):
    r = client.post("/api/users", headers=H("admin"), json={"username": "locktest", "email": "locktest@paperzero.example", "full_name": "Lock Test", "password": "Str0ng!Passw0rd", "institution_id": 1, "roles": ["REVIEWER"]})
    assert r.status_code == 201, r.text
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "locktest", "password": "nope-nope-nope"}).status_code == 401
    res = client.post("/api/auth/login", json={"username": "locktest", "password": "Str0ng!Passw0rd"})
    assert res.status_code == 401 and "locked" in res.json()["detail"].lower()


def test_seed_has_failed_login_and_lock_events(client, H):
    ev = client.get("/api/audit/events?event_type=LOGIN_FAILED&limit=5", headers=H("auditor1")).json()
    assert ev["total"] >= 9


# ---------------------------------------------------------------- RBAC
@pytest.mark.parametrize("who,method,url", [("reviewer1", "get", "/api/audit/events"), ("setter1", "post", "/api/examinations"), ("setter2", "get", "/api/security/alerts"),
                                           ("reviewer2", "get", "/api/analytics/database"), ("auditor1", "post", "/api/questions"), ("admin", "get", "/api/reviews/assigned"),
                                           ("release1", "get", "/api/users"), ("setter1", "get", "/api/analytics/dashboard")])
def test_forbidden_roles(client, H, who, method, url):
    r = getattr(client, method)(url, headers=H(who)) if method == "get" else client.post(url, headers=H(who), json={})
    assert r.status_code == 403, (who, url, r.status_code)


def test_permission_denied_is_audited(client, H):
    client.get("/api/audit/events", headers=H("reviewer1"))
    ev = client.get("/api/audit/events?event_type=PERMISSION_DENIED&limit=3", headers=H("auditor1")).json()
    assert ev["total"] >= 1


# ---------------------------------------------------------------- user management
def test_create_user_validation_and_duplicates(client, H):
    base = {"username": "newperson", "email": "newperson@paperzero.example", "full_name": "New Person", "password": "Str0ng!Passw0rd", "institution_id": 2, "roles": ["SETTER"]}
    assert client.post("/api/users", headers=H("admin"), json={**base, "password": "short"}).status_code == 422
    assert client.post("/api/users", headers=H("admin"), json={**base, "roles": ["GOD"]}).status_code == 422
    assert client.post("/api/users", headers=H("admin"), json=base).status_code == 201
    assert client.post("/api/users", headers=H("admin"), json=base).status_code == 409
    u = client.get("/api/users?search=newperson", headers=H("admin")).json()["items"][0]
    assert "password_hash" not in u
    assert client.patch(f"/api/users/{u['id']}", headers=H("admin"), json={"status": "DISABLED", "expected_row_version": u["row_version"]}).status_code == 200
    assert client.patch(f"/api/users/{u['id']}", headers=H("admin"), json={"status": "ACTIVE", "expected_row_version": u["row_version"]}).status_code == 409   # stale


# ---------------------------------------------------------------- question lifecycle
def test_question_input_validation(client, H):
    assert new_question(client, H, options=[{"label": "A", "text": "x"}, {"label": "A", "text": "y"}]).status_code == 422
    assert new_question(client, H, correct_label="Z").status_code == 422
    assert new_question(client, H, negative_marks=9).status_code == 422
    assert new_question(client, H, question_text="short").status_code == 422
    assert new_question(client, H, topic_id=1).status_code == 409          # topic 1 (Algebra) does not belong to subject 3: composite FK


def test_create_get_version_history_and_answer_protection(client, H):
    r = new_question(client, H); assert r.status_code == 201, r.text
    qid = r.json()["id"]
    d = client.get(f"/api/questions/{qid}", headers=H("setter3")).json()
    assert d["correct_label"] == "B" and d["content"]["options"][0]["label"] == "A" and d["watermark"]
    # other setter: not found; reviewers: not found
    assert client.get(f"/api/questions/{qid}", headers=H("setter2")).status_code == 404
    assert client.get(f"/api/questions/{qid}", headers=H("reviewer2")).status_code == 404
    # admin sees metadata only
    a = client.get(f"/api/questions/{qid}", headers=H("admin")).json()
    assert "content" not in a and "correct_label" not in json.dumps(a) and "question_text" not in json.dumps(a)
    # lists never carry keys
    lst = client.get("/api/questions?limit=200", headers=H("setter3")).text
    assert "correct_label" not in lst and "ciphertext" not in lst and "question_text" not in lst
    # new version: immutable history
    meta = d["meta"]
    v2 = client.post(f"/api/questions/{qid}/versions", headers=H("setter3"), json={**{"question_text": "How many moles are present in 132 g of CO2? (Molar mass 44 g/mol)", "difficulty": "MEDIUM", "marks": 2, "negative_marks": 0.5,
            "options": [{"label": "A", "text": "1 mol"}, {"label": "B", "text": "3 mol"}, {"label": "C", "text": "4 mol"}, {"label": "D", "text": "0.5 mol"}], "correct_label": "B"}, "expected_row_version": meta["row_version"], "change_note": "new number"})
    assert v2.status_code == 201 and v2.json()["version_no"] == 2
    stale = client.post(f"/api/questions/{qid}/versions", headers=H("setter3"), json={"question_text": "How many moles are present in 44 g of CO2? (Molar mass 44 g/mol)", "difficulty": "EASY", "marks": 1, "negative_marks": 0,
            "options": [{"label": "A", "text": "1 mol"}, {"label": "B", "text": "3 mol"}], "correct_label": "A", "expected_row_version": meta["row_version"]})
    assert stale.status_code == 409 and "stale" in stale.json()["detail"].lower()
    h = client.get(f"/api/questions/{qid}/history", headers=H("setter3")).json()
    assert [v["version_no"] for v in h["versions"]] == [1, 2] and h["versions"][0]["content_hash"] != h["versions"][1]["content_hash"]
    assert client.get(f"/api/questions/{qid}/history", headers=H("setter2")).status_code == 404


def test_full_lifecycle_via_api_with_stage_scoped_access(client, H, tokens):
    qid = new_question(client, H, "setter2", subject=2, topic=4, question_text="A car starts from rest and accelerates uniformly at 3 m/s^2 for 7 s. What is its final velocity?",
                       difficulty="EASY", marks=1, negative_marks=0.25, options=[{"label": "A", "text": "21 m/s"}, {"label": "B", "text": "10 m/s"}, {"label": "C", "text": "14 m/s"}, {"label": "D", "text": "42 m/s"}], correct_label="A").json()["id"]
    assert client.post(f"/api/questions/{qid}/submit", headers=H("setter2")).json()["identity_verified"] is True
    assert client.post(f"/api/reviews/assign/{qid}", headers=H("reviewer1")).status_code == 403
    asg = client.post(f"/api/reviews/assign/{qid}", headers=H("admin"))
    assert asg.status_code == 200 and asg.json()["eligible_pool_size"] >= 3
    assert client.post(f"/api/reviews/assign/{qid}", headers=H("admin")).status_code == 409                         # cannot assign twice
    cycle = client.get(f"/api/reviews/question/{qid}", headers=H("admin")).json()["assignments"]
    by_stage = {a["stage"]: a for a in cycle}
    assert len({a["reviewer_id"] for a in cycle}) == 3 and all(a["reviewer_id"] != 0 for a in cycle)
    names = {a["reviewer"]: a for a in cycle}
    users = {u["full_name"]: u["username"] for u in client.get("/api/users?limit=200", headers=H("admin")).json()["items"]}
    who = {st: users[a["reviewer"]] for st, a in by_stage.items()}
    HR = lambda u: {**H(u), "X-Acting-Role": "REVIEWER"}      # dual-role users (setter+reviewer) act explicitly as reviewers
    # stage-scoped visibility: only the technical reviewer can open the question now
    assert client.get(f"/api/questions/{qid}", headers=HR(who["TECHNICAL_REVIEW"])).status_code == 200
    assert client.get(f"/api/questions/{qid}", headers=HR(who["SUBJECT_REVIEW"])).status_code == 404
    # creator identity is hidden from reviewers; no answer key in the reviewer payload
    rd = client.get(f"/api/questions/{qid}", headers=HR(who["TECHNICAL_REVIEW"])).json()
    assert "creator_id" not in rd["meta"] and "correct_label" not in rd
    # answer reveal: allowed in TECHNICAL stage, audited
    assert client.post(f"/api/reviews/{by_stage['TECHNICAL_REVIEW']['id']}/reveal-answer", headers=HR(who["TECHNICAL_REVIEW"])).json()["correct_label"] == "A"
    # out-of-order submit is refused by the DB trigger
    r = client.post(f"/api/reviews/{by_stage['SUBJECT_REVIEW']['id']}/submit", headers=HR(who["SUBJECT_REVIEW"]), json={"decision": "APPROVE"})
    assert r.status_code == 409 and "sequential" in r.json()["detail"]
    for i, st in enumerate(["TECHNICAL_REVIEW", "SUBJECT_REVIEW", "DIFFICULTY_REVIEW"]):
        r = client.post(f"/api/reviews/{by_stage[st]['id']}/submit", headers=HR(who[st]), json={"decision": "APPROVE", "comments": "fine"})
        assert r.status_code == 200, r.text
    assert r.json()["question_status_after"] == "APPROVED"
    # double submit
    assert client.post(f"/api/reviews/{by_stage['DIFFICULTY_REVIEW']['id']}/submit", headers=HR(who["DIFFICULTY_REVIEW"]), json={"decision": "APPROVE"}).status_code == 409
    # setters/reviewers can no longer reveal keys at difficulty stage (question is APPROVED anyway)
    assert client.post(f"/api/reviews/{by_stage['DIFFICULTY_REVIEW']['id']}/reveal-answer", headers=HR(who["DIFFICULTY_REVIEW"])).status_code == 403
    assert client.post(f"/api/reviews/vault/{qid}", headers=H("admin")).json()["result"] == "AVAILABLE_FOR_EXAMINATION"
    hist = client.get(f"/api/questions/{qid}/history", headers=H("auditor1")).json()
    assert [a["stage"] for a in hist["approvals"]] == ["TECHNICAL_REVIEW", "SUBJECT_REVIEW", "DIFFICULTY_REVIEW"]
    assert any(w["to_state"] == "AVAILABLE_FOR_EXAMINATION" for w in hist["workflow"])


def test_reject_and_request_changes_paths(client, H):
    qid = new_question(client, H, "setter3").json()["id"]
    client.post(f"/api/questions/{qid}/submit", headers=H("setter3")); client.post(f"/api/reviews/assign/{qid}", headers=H("admin"))
    cyc = {a["stage"]: a for a in client.get(f"/api/reviews/question/{qid}", headers=H("admin")).json()["assignments"]}
    users = {u["full_name"]: u["username"] for u in client.get("/api/users?limit=200", headers=H("admin")).json()["items"]}
    rev = users[cyc["TECHNICAL_REVIEW"]["reviewer"]]
    H0 = H
    H = lambda u: {**H0(u), "X-Acting-Role": "REVIEWER"} if u == rev else H0(u)
    assert client.post(f"/api/reviews/{cyc['TECHNICAL_REVIEW']['id']}/submit", headers=H(rev), json={"decision": "REJECT"}).status_code == 422       # reason required
    r = client.post(f"/api/reviews/{cyc['TECHNICAL_REVIEW']['id']}/submit", headers=H(rev), json={"decision": "REQUEST_CHANGES", "comments": "Option C is also correct"})
    assert r.json()["question_status_after"] == "REVISION_REQUIRED"
    fb = client.get(f"/api/questions/{qid}", headers=H("setter3")).json()["feedback"]
    assert fb[0]["decision"] == "REQUEST_CHANGES" and "reviewer" not in json.dumps(fb).lower().replace("review", "")


def test_out_of_scope_access_attempt_is_logged_and_alerted(client, H):
    me = client.get("/api/auth/me", headers=H("reviewer8")).json()["id"]
    before = client.get("/api/security/access-logs?in_scope=false&limit=1", headers=H("auditor1")).json()["total"]
    items = client.get("/api/questions?status=AVAILABLE_FOR_EXAMINATION&limit=100", headers=H("admin")).json()["items"]
    q = next(i for i in items if me not in [a["reviewer_id"] for a in client.get(f"/api/reviews/question/{i['id']}", headers=H("admin")).json()["assignments"]]
             and i["creator_id"] != me)
    assert client.get(f"/api/questions/{q['id']}", headers=H("reviewer8")).status_code == 404
    after = client.get("/api/security/access-logs?in_scope=false&limit=1", headers=H("auditor1")).json()["total"]
    assert after == before + 1


def test_reviewer_list_is_scoped(client, H):
    items = client.get("/api/questions?limit=200", headers=H("reviewer4")).json()
    total = client.get("/api/questions?limit=1", headers=H("admin")).json()["total"]
    assert 0 < items["total"] < total / 3
    assigned = {a["question_id"] for a in client.get("/api/reviews/assigned", headers=H("reviewer4")).json()["items"]}
    assert {i["id"] for i in items["items"]} <= assigned


# ---------------------------------------------------------------- examinations
def _exam_body(name, n=12, th=3, pool=4, cand=3):
    return {"name": name, "exam_date": "2027-03-01T09:00:00Z", "duration_minutes": 90, "total_marks": 21, "num_questions": n, "negative_marking": True,
            "max_exposure_score": 60, "candidate_target": cand, "auth_threshold": th, "auth_pool_size": pool}


def _taxonomy(client, H):
    return client.get("/api/meta/taxonomy", headers=H("admin")).json()


def test_examination_blueprint_validation(client, H):
    tx = _taxonomy(client, H)
    eid = client.post("/api/examinations", headers=H("auth1"), json=_exam_body("Blueprint validation exam")).json()["id"]
    bad = {"rules": [{"rule_type": "SUBJECT", "subject_id": 1, "required_count": 5}, {"rule_type": "DIFFICULTY", "difficulty": "EASY", "required_count": 12}]}
    r = client.put(f"/api/examinations/{eid}/blueprint", headers=H("auth1"), json=bad)
    assert r.status_code == 409 and "blueprint" in r.json()["detail"].lower()
    assert client.post(f"/api/examinations/{eid}/generate-candidates", headers=H("auth1"), json={}).status_code == 409           # blueprint not ready
    assert client.post("/api/examinations", headers=H("auth1"), json={**_exam_body("x" * 5), "auth_pool_size": 1, "auth_threshold": 3}).status_code == 422


@pytest.fixture(scope="module")
def exam_flow(client, tokens):
    H = lambda u: {"Authorization": f"Bearer {tokens[u]}"}
    eid = client.post("/api/examinations", headers=H("auth1"), json=_exam_body("API flow examination 2027", cand=4)).json()["id"]
    rules = [{"rule_type": "SUBJECT", "subject_id": s, "required_count": 3} for s in (1, 2, 3, 4)] + [
        {"rule_type": "DIFFICULTY", "difficulty": "EASY", "required_count": 5}, {"rule_type": "DIFFICULTY", "difficulty": "MEDIUM", "required_count": 5},
        {"rule_type": "DIFFICULTY", "difficulty": "HARD", "required_count": 2}]
    assert client.put(f"/api/examinations/{eid}/blueprint", headers=H("auth1"), json={"rules": rules}).status_code == 200
    g = client.post(f"/api/examinations/{eid}/generate-candidates", headers=H("auth1"), json={"count": 4})
    assert g.status_code == 200, g.text
    return eid, g.json()


def test_generate_candidates_satisfy_blueprint(client, H, exam_flow):
    eid, g = exam_flow
    assert g["generated"] == 4 and g["algorithm"].startswith("cs-localsearch")
    cands = client.get(f"/api/examinations/{eid}/candidates", headers=H("auth1")).json()["items"]
    assert len(cands) == 4
    for c in cands:
        assert c["questions"] == 12 and float(c["total_marks"]) == 21 and len(c["integrity_hash"]) == 64
        assert sum(m["n"] for m in c["mix"]) == 12 and {m["difficulty"]: m["n"] for m in c["mix"]} == {"EASY": 5, "MEDIUM": 5, "HARD": 2}
        assert all(s["n"] == 3 for s in c["subjects"])
        assert {v["validator"] for v in c["validations"]} == {"COMPOSITION", "ANSWER_INTEGRITY", "EXPOSURE", "DUPLICATES", "SIMILARITY", "SOLVER", "AMBIGUITY"}
    # unique candidates; no duplicate question inside any candidate
    qs = [tuple(sorted(q["question_code"] for q in client.get(f"/api/examinations/{eid}/candidates/{c['paper_id']}/questions", headers=H("auth1")).json()["items"])) for c in cands]
    assert len(set(qs)) == 4 and all(len(set(q)) == 12 for q in qs)


def test_candidate_view_exposes_no_text_or_keys(client, H, exam_flow):
    eid, _ = exam_flow
    c = client.get(f"/api/examinations/{eid}/candidates", headers=H("auth1")).json()["items"][0]
    t = client.get(f"/api/examinations/{eid}/candidates/{c['paper_id']}/questions", headers=H("auth1")).text
    assert "question_text" not in t and "correct" not in t and "ciphertext" not in t
    assert client.get(f"/api/examinations/{eid}/candidates", headers=H("reviewer1")).status_code == 403


def test_final_selection_authorization_and_release(client, H, exam_flow):
    eid, _ = exam_flow
    palm = lambda u: f"SIMULATED-PALM-OK:{client.get('/api/auth/me', headers=H(u)).json()['id']}"
    # cannot authorize before final selection
    assert client.post(f"/api/releases/{eid}/authorize", headers=H("release1"), json={"palm_proof": palm("release1")}).status_code == 409
    sel = client.post(f"/api/examinations/{eid}/select-final", headers=H("auth1"))
    assert sel.status_code == 200, sel.text
    assert "seed" not in json.dumps(sel.json()).lower().replace("seed_hash", "")                # secret seed never exposed
    assert client.post(f"/api/examinations/{eid}/select-final", headers=H("auth1")).status_code == 409
    # access control + second factor
    assert client.post(f"/api/releases/{eid}/authorize", headers=H("admin"), json={}).status_code == 403
    assert client.post(f"/api/releases/{eid}/authorize", headers=H("release1"), json={"palm_proof": "forged"}).status_code == 403
    a1 = client.post(f"/api/releases/{eid}/authorize", headers=H("release1"), json={"palm_proof": palm("release1")}); assert a1.status_code == 200 and a1.json()["approvals"] == 1
    assert client.post(f"/api/releases/{eid}/authorize", headers=H("release1"), json={"palm_proof": palm("release1")}).status_code == 409          # one vote only
    assert client.post(f"/api/releases/{eid}/execute", headers=H("release1")).status_code == 409                                              # threshold not met
    assert client.post(f"/api/releases/{eid}/authorize", headers=H("release2"), json={"palm_proof": palm("release2")}).json()["status"] == "FINAL_SELECTED"
    assert client.get(f"/api/releases/{eid}/paper", headers=H("release1")).status_code == 403                                                  # not readable pre-release
    a3 = client.post(f"/api/releases/{eid}/authorize", headers=H("release3"), json={"palm_proof": palm("release3")}).json()
    assert a3["approvals"] == 3 and a3["status"] == "AUTHORIZED"
    st = client.get(f"/api/releases/{eid}/status", headers=H("auditor1")).json()
    assert st["threshold_met"] and all(a["signature_valid"] for a in st["authorizations"]) and len(st["authorizations"]) == 3
    ex = client.post(f"/api/releases/{eid}/execute", headers=H("release3"))
    assert ex.status_code == 200 and ex.json()["packages_decrypted_and_verified"] == 4
    assert client.post(f"/api/releases/{eid}/execute", headers=H("release3")).status_code == 409                                              # no duplicate release
    assert client.post(f"/api/releases/{eid}/authorize", headers=H("release4"), json={"palm_proof": palm("release4")}).status_code == 409        # too late
    paper = client.get(f"/api/releases/{eid}/paper", headers=H("release2")).json()["paper"]
    assert len(paper["questions"]) == 12 and not any(k in json.dumps(paper) for k in ("\"correct", "\"answer", "is_correct"))
    ev = {e["event_type"] for e in client.get(f"/api/audit/events?entity_id={eid}&limit=100", headers=H("auditor1")).json()["items"]}
    assert {"EXAM_CREATED", "PAPER_GENERATED", "FINAL_PAPER_SELECTED", "RELEASE_AUTHORIZED", "EXAM_RELEASED"} <= ev


def test_randomization_verification_endpoint(client, H):
    items = client.get("/api/security/randomization?limit=5", headers=H("auditor1")).json()["items"]
    assert items and all("sealed_seed" not in i for i in items)
    for i in items:
        v = client.get(f"/api/security/randomization/{i['id']}/verify", headers=H("auditor1")).json()
        assert v["ok"] and v["checks"]["replay_matches_recorded_result"]
    assert client.get(f"/api/security/randomization/{items[0]['id']}/verify", headers=H("admin")).status_code == 403


# ---------------------------------------------------------------- audit / security
def test_audit_filters_pagination_and_verify(client, H):
    a = client.get("/api/audit/events?limit=10&offset=0", headers=H("auditor1")).json()
    b = client.get("/api/audit/events?limit=10&offset=10", headers=H("auditor1")).json()
    assert a["total"] == b["total"] > 3000 and a["items"][0]["id"] > b["items"][0]["id"]
    assert all(e["severity"] == "CRITICAL" for e in client.get("/api/audit/events?severity=CRITICAL&limit=20", headers=H("auditor1")).json()["items"])
    assert all(e["event_type"] == "QUESTION_CREATED" for e in client.get("/api/audit/events?event_type=QUESTION_CREATED&limit=5", headers=H("admin")).json()["items"])
    v = client.get("/api/audit/verify", headers=H("auditor1")).json()
    assert v["ok"] is True and v["checked"] > 3000
    roots = client.get("/api/audit/merkle-roots", headers=H("auditor1")).json()["items"]
    assert len(roots) >= 4 and all(len(r["root_hash"]) == 64 for r in roots)
    both = client.post("/api/security/verify-ledger", headers=H("auditor1")).json()
    assert both["chain"]["ok"] and both["ledger"]["ok"]


def test_security_alerts_cover_seeded_scenarios(client, H):
    types = {a["alert_type"] for a in client.get("/api/security/alerts?limit=200", headers=H("auditor1")).json()["items"]}
    assert {"ACCESS_BURST", "OUT_OF_SCOPE_ACCESS", "CANARY_TRIGGERED", "WATERMARK_LEAK", "HIGH_EXPOSURE"} <= types
    one = client.get("/api/security/alerts?status=OPEN&limit=1", headers=H("auditor1")).json()["items"][0]
    assert client.patch(f"/api/security/alerts/{one['id']}", headers=H("auditor1"), json={"status": "ACKNOWLEDGED"}).status_code == 200


def test_insider_risk_ranks_the_harvesting_reviewer_first(client, H):
    r = client.get("/api/security/insider-risk", headers=H("auditor1")).json()
    top = r["scores"][0]
    assert top["user_id"] and top["max_burst"] >= 100 and top["level"] in ("MEDIUM", "HIGH", "CRITICAL")
    assert top["factors"]["burst"] == 100 and top["explanation"]
    g = r["graph"]
    assert g["nodes"] and g["edges"] and "disclaimer" in g
    assert g["unusual_overlaps"] or g["reciprocal"]                       # planted non-random overlaps / reciprocal reviews are detected
    assert any(set(c) >= {0} or len(c) >= 2 for c in g["clusters"]) or g["reciprocal"]


def test_canary_report_creates_alert(client, H):
    from app.db.session import system, scalar
    with system() as c:
        tok = scalar(c, "SELECT token FROM canary_tokens WHERE token_type='WATERMARK' AND triggered_at IS NULL LIMIT 1")
    r = client.post("/api/security/canary/report", headers=H("auditor1"), json={"token": tok, "context": {"where": "pytest"}})
    assert r.status_code == 200 and r.json()["alert_id"]
    assert client.post("/api/security/canary/report", headers=H("auditor1"), json={"token": "nonexistent-token", "context": {}}).status_code == 409


def test_exposure_endpoint_and_explainability(client, H):
    top = client.get("/api/analytics/exposure", headers=H("admin")).json()["top"][0]
    e = client.get(f"/api/questions/{top['question_id']}/exposure", headers=H("admin")).json()
    assert e["weights"] == {"viewers": 0.25, "frequency": 0.2, "unusual": 0.3, "alerts": 0.25} or e["weights"]["unusual"] == 0.3
    assert e["history"] and e["assistant"]["disclaimer"] and set(e["components"]) >= {"viewers", "frequency", "unusual", "alerts"}
    assert client.get(f"/api/questions/{top['question_id']}/exposure", headers=H("reviewer1")).status_code == 403


# ---------------------------------------------------------------- analytics + sql demo
def test_dashboard_matches_database(client, H):
    from app.db.session import system, scalar
    d = client.get("/api/analytics/dashboard", headers=H("admin")).json()
    with system() as c:
        assert d["kpis"]["total_questions"] == scalar(c, "SELECT count(*) FROM questions WHERE NOT is_canary")
        assert d["kpis"]["total_examinations"] == scalar(c, "SELECT count(*) FROM examinations")
    assert d["questions_by_subject"] and d["reviewer_workload"] and d["recent_audit"] and d["exposure_distribution"]


def test_database_intelligence_page_data(client, H):
    d = client.get("/api/analytics/database", headers=H("auditor1")).json()
    assert d["total_records"] > 5000 and len(d["table_counts"]) >= 35 and d["objects"]["triggers"] > 30 and d["objects"]["rls_policies"] >= 10
    assert any(i["name"] == "idx_qal_user_time" for i in d["indexes"]) and 0 < float(d["health"]["cache_hit_ratio"]) <= 100
    cmp = client.get("/api/analytics/matview-comparison", headers=H("admin")).json()
    assert cmp["live_query"]["avg_ms"] > 0 and cmp["materialized_view"]["avg_ms"] > 0 and "Seq Scan" in " ".join(cmp["explain_live"]) + " ".join(cmp["explain_mv"])


def test_sql_demo_panel_is_curated_and_read_only(client, H):
    demos = client.get("/api/analytics/sql-demos", headers=H("auditor1")).json()["items"]
    assert len(demos) >= 30 and {d["concept"] for d in demos} >= {"Joins", "Nested queries", "Views", "Materialized views", "Indexing & optimization"}
    r = client.post("/api/analytics/sql-demos/join_inner/run", headers=H("auditor1")).json()
    assert r["columns"] == ["question", "subject", "topic", "status"] and r["rows"]
    assert client.post("/api/analytics/sql-demos/'; DROP TABLE users;--/run", headers=H("admin")).status_code in (404, 405)
    assert client.post("/api/analytics/sql-demos/nope/run", headers=H("admin")).status_code == 404
    assert client.post("/api/analytics/sql-demos/join_inner/run", headers=H("setter1")).status_code == 403
