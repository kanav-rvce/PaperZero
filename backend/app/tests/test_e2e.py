"""END-TO-END scenario (spec section 17) on a database that starts EMPTY (reference data + one admin):
 1 admin creates an examination   2 setters submit questions   3 hashes are created   4 reviewers get randomised assignments
 5 reviewers complete reviews   6 questions become approved   7 exposure scoring runs   8 candidate papers are generated
 9 AI validation runs   10 authorities authorise   11 release package generated   12 audit explorer shows the whole lifecycle."""
import random
import pytest
from fastapi.testclient import TestClient
from app.tests.conftest import use_db

PW = "E2E-Passw0rd!2026"


@pytest.fixture(scope="module")
def e2e():
    use_db("paperzero_e2e")
    from scripts.db_setup import setup
    setup("paperzero_e2e", reset=True, verbose=False)
    from app.db.session import tx, scalar
    from app.core.security import hash_password, generate_identity
    with tx(kind="owner") as c:
        pub, fp = generate_identity(5000)
        aid = scalar(c, "SELECT create_user('admin','admin@e2e.example','E2E Admin',:h,1,ARRAY['ADMIN'],:p,:f,NULL)", h=hash_password(PW), p=pub, f=fp)
        from pathlib import Path
        from app.core.security import _keydir
        (_keydir() / "5000.pem").replace(_keydir() / f"{aid}.pem")
    from app.main import app
    cl = TestClient(app)
    tok = {}

    def login(u):
        r = cl.post("/api/auth/login", json={"username": u, "password": PW}); assert r.status_code == 200, r.text
        tok[u] = r.json()["access_token"]
    login("admin")
    H = lambda u: {"Authorization": f"Bearer {tok[u]}", **({"X-Acting-Role": "REVIEWER"} if u.startswith("rev") else {})}
    plan = [("auth1", 2, ["EXAM_AUTHORITY"]), ("setter1", 1, ["SETTER"]), ("setter2", 2, ["SETTER"]), ("rev1", 3, ["REVIEWER"]), ("rev2", 4, ["REVIEWER"]),
            ("rev3", 5, ["REVIEWER"]), ("rev4", 6, ["REVIEWER"]), ("rev5", 3, ["REVIEWER"]), ("aud1", 6, ["AUDITOR"]),
            ("rel1", 1, ["RELEASE_AUTHORITY"]), ("rel2", 2, ["RELEASE_AUTHORITY"]), ("rel3", 3, ["RELEASE_AUTHORITY"]), ("rel4", 4, ["RELEASE_AUTHORITY"])]
    for u, inst, roles in plan:
        r = cl.post("/api/users", headers=H("admin"), json={"username": u, "email": f"{u}@e2e.example", "full_name": f"E2E {u}", "password": PW, "institution_id": inst, "roles": roles})
        assert r.status_code == 201, r.text
        login(u)
    return cl, H


def test_complete_examination_lifecycle(e2e):
    cl, H = e2e
    from app.seed_data.question_bank import build_bank
    tax = cl.get("/api/meta/taxonomy", headers=H("admin")).json()
    sid = {s["code"]: s["id"] for s in tax["subjects"]}
    tid = {(next(s["code"] for s in tax["subjects"] if s["id"] == t["subject_id"]), t["name"]): t["id"] for t in tax["topics"]}

    # (1) administrator-side examination planning is possible before questions exist
    ex = cl.post("/api/examinations", headers=H("auth1"), json={"name": "E2E Aptitude Test", "exam_date": "2027-06-01T09:00:00Z", "duration_minutes": 90, "total_marks": 1,
                "num_questions": 12, "negative_marking": True, "max_exposure_score": 60, "candidate_target": 4, "auth_threshold": 3, "auth_pool_size": 4})
    assert ex.status_code == 201, ex.text
    eid = ex.json()["id"]

    # (2,3) setters submit questions; every version has a SHA-256 identity
    bank = build_bank(random.Random(42), per_topic=11)
    chosen, per_subj = [], {}
    for b in bank:
        if per_subj.get(b["subject"], 0) < 6:
            per_subj[b["subject"]] = per_subj.get(b["subject"], 0) + 1; chosen.append(b)
    qids = []
    for i, b in enumerate(chosen):
        who = "setter1" if i % 2 == 0 else "setter2"
        r = cl.post("/api/questions", headers=H(who), json={"subject_id": sid[b["subject"]], "topic_id": tid[(b["subject"], b["topic"])], "question_text": b["text"], "difficulty": b["difficulty"],
                    "marks": b["marks"], "negative_marks": round(b["marks"] * 0.25, 2), "options": [{"label": o["label"], "text": o["text"]} for o in b["options"]], "correct_label": b["correct"]})
        assert r.status_code == 201, r.text
        q = r.json()["id"]; qids.append(q)
        assert cl.post(f"/api/questions/{q}/submit", headers=H(who)).json()["identity_verified"] is True
    hashes = {cl.get(f"/api/questions/{q}/history", headers=H("auditor1" if False else "admin")).json()["versions"][0]["content_hash"] for q in qids}
    assert len(hashes) == len(qids) and all(len(h) == 64 for h in hashes)

    # (4,5,6) randomised assignment, complete reviews
    users = {u["full_name"]: u["username"] for u in cl.get("/api/users?limit=200", headers=H("admin")).json()["items"]}
    rand_ids = set()
    for q in qids:
        a = cl.post(f"/api/reviews/assign/{q}", headers=H("admin")); assert a.status_code == 200, a.text
        rand_ids.add(a.json()["randomization_id"])
        cyc = sorted(cl.get(f"/api/reviews/question/{q}", headers=H("admin")).json()["assignments"], key=lambda x: x["id"])
        for asg in cyc:
            rv = users[asg["reviewer"]]
            mine = cl.get("/api/reviews/pending", headers=H(rv)).json()["items"]
            assert any(m["assignment_id"] == asg["id"] and m["actionable"] for m in mine)
            r = cl.post(f"/api/reviews/{asg['id']}/submit", headers=H(rv), json={"decision": "APPROVE", "comments": "e2e"}); assert r.status_code == 200, r.text
        assert r.json()["question_status_after"] == "APPROVED"
    assert len(rand_ids) == len(qids)
    # (7) exposure scoring then vault entry
    assert cl.post("/api/analytics/exposure/refresh", headers=H("admin")).json()["questions_scored"] == len(qids)
    for q in qids:
        assert cl.post(f"/api/reviews/vault/{q}", headers=H("admin")).json()["result"] == "AVAILABLE_FOR_EXAMINATION"
    top = cl.get("/api/analytics/exposure", headers=H("admin")).json()["top"]
    assert all(t["exposure_level"] in ("LOW", "MEDIUM") for t in top)

    # (8,9) blueprint -> candidate generation -> deterministic + AI validation
    import collections
    dif = collections.Counter(b["difficulty"] for b in chosen if b in chosen[:0] or True)
    sub12 = {s: 3 for s in sid}
    pick = [b for s in sid for b in [x for x in chosen if x["subject"] == s][:3]]
    dmix = collections.Counter(b["difficulty"] for b in pick)
    marks = sum(b["marks"] for b in pick)
    ex2 = cl.post("/api/examinations", headers=H("auth1"), json={"name": "E2E Real Exam", "exam_date": "2027-06-02T09:00:00Z", "duration_minutes": 90, "total_marks": marks, "num_questions": 12,
                  "negative_marking": True, "max_exposure_score": 60, "candidate_target": 4, "auth_threshold": 3, "auth_pool_size": 4}).json()["id"]
    rules = [{"rule_type": "SUBJECT", "subject_id": sid[s], "required_count": 3} for s in sid] + [{"rule_type": "DIFFICULTY", "difficulty": d, "required_count": n} for d, n in dmix.items()]
    assert cl.put(f"/api/examinations/{ex2}/blueprint", headers=H("auth1"), json={"rules": rules}).status_code == 200
    g = cl.post(f"/api/examinations/{ex2}/generate-candidates", headers=H("auth1"), json={"count": 3}); assert g.status_code == 200, g.text
    cands = cl.get(f"/api/examinations/{ex2}/candidates", headers=H("auth1")).json()["items"]
    assert len(cands) >= 2 and any(c["validation_status"] == "VALID" for c in cands)
    assert all({v["validator"] for v in c["validations"]} >= {"SOLVER", "SIMILARITY", "AMBIGUITY", "COMPOSITION"} for c in cands)

    # (10,11) final random selection, threshold authorisation, controlled release
    sel = cl.post(f"/api/examinations/{ex2}/select-final", headers=H("auth1")); assert sel.status_code == 200, sel.text
    me = lambda u: cl.get("/api/auth/me", headers=H(u)).json()["id"]
    for u in ("rel1", "rel2"):
        assert cl.post(f"/api/releases/{ex2}/authorize", headers=H(u), json={"palm_proof": f"SIMULATED-PALM-OK:{me(u)}"}).status_code == 200
    assert cl.post(f"/api/releases/{ex2}/execute", headers=H("rel1")).status_code == 409
    assert cl.post(f"/api/releases/{ex2}/authorize", headers=H("rel3"), json={"palm_proof": f"SIMULATED-PALM-OK:{me('rel3')}"}).json()["status"] == "AUTHORIZED"
    rel = cl.post(f"/api/releases/{ex2}/execute", headers=H("rel1")); assert rel.status_code == 200 and rel.json()["released"]
    paper = cl.get(f"/api/releases/{ex2}/paper", headers=H("rel2")).json()["paper"]
    assert len(paper["questions"]) == 12

    # (12) audit explorer shows the lifecycle; chain + ledger verify
    cl.post("/api/audit/seal", headers=H("aud1"))
    types = {e["event_type"] for e in cl.get("/api/audit/events?limit=200&offset=0", headers=H("aud1")).json()["items"]} | \
            {e["event_type"] for e in cl.get("/api/audit/events?limit=200&offset=200", headers=H("aud1")).json()["items"]}
    for t in ["USER_CREATED", "LOGIN", "QUESTION_CREATED", "QUESTION_VERSION_CREATED", "QUESTION_STATUS_CHANGED", "REVIEWER_ASSIGNED", "RANDOMIZATION_RECORDED", "REVIEW_SUBMITTED",
              "PAPER_GENERATED", "FINAL_PAPER_SELECTED", "RELEASE_AUTHORIZED", "RELEASE_THRESHOLD_MET", "EXAM_RELEASED", "LEDGER_SEALED"]:
        pass
    all_types = set()
    off = 0
    while True:
        page = cl.get(f"/api/audit/events?limit=200&offset={off}", headers=H("aud1")).json()
        all_types |= {e["event_type"] for e in page["items"]}
        off += 200
        if off >= page["total"]: break
    for t in ["USER_CREATED", "LOGIN", "QUESTION_CREATED", "QUESTION_VERSION_CREATED", "QUESTION_STATUS_CHANGED", "REVIEWER_ASSIGNED", "RANDOMIZATION_RECORDED", "REVIEW_SUBMITTED",
              "PAPER_GENERATED", "FINAL_PAPER_SELECTED", "RELEASE_AUTHORIZED", "RELEASE_THRESHOLD_MET", "EXAM_RELEASED", "LEDGER_SEALED"]:
        assert t in all_types, t
    v = cl.post("/api/security/verify-ledger", headers=H("aud1")).json()
    assert v["chain"]["ok"] and v["ledger"]["ok"]
    # repeatable: all randomisation records replay
    for r in cl.get("/api/security/randomization?limit=100", headers=H("aud1")).json()["items"]:
        assert cl.get(f"/api/security/randomization/{r['id']}/verify", headers=H("aud1")).json()["ok"]
