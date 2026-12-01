"""Isolation / concurrency control: simultaneous authorisations and releases (Scenario 4)."""
import json, threading
import pytest
from sqlalchemy import text
from app.db.session import tx, engine, scalar, rows, one
from app.services import paper_generation_service as pg


def make_final_exam(uid, name, threshold=2, pool=4):
    with tx(kind="owner") as c:
        eid = scalar(c, "SELECT create_examination(:n,now()+interval '30 days',60,CAST(10 AS numeric),5,true,100,2,:t,:p,NULL,:u)", n=name, t=threshold, p=pool, u=uid["auth1"])
        rules = [{"rule_type": "SUBJECT", "subject_id": 1, "required_count": 5}] + [{"rule_type": "DIFFICULTY", "difficulty": "EASY", "required_count": 5}]
        # 5 EASY questions of marks 1 each => total 5, set marks accordingly
        c.execute(text("UPDATE examinations SET total_marks = 5 WHERE id=:e"), {"e": eid})
        scalar(c, "SELECT set_blueprint(:e,CAST(:r AS jsonb),:u)", e=eid, r=json.dumps(rules), u=uid["auth1"])
        pg.generate_candidates(c, uid["auth1"], eid, 2)
        pg.select_final(c, uid["auth1"], eid)
    return eid


def run_parallel(fns):
    barrier, out = threading.Barrier(len(fns)), [None] * len(fns)

    def wrap(i, fn):
        try:
            barrier.wait(timeout=10)
            out[i] = ("ok", fn())
        except Exception as e:                                   # noqa
            out[i] = ("err", str(e))
    ts = [threading.Thread(target=wrap, args=(i, f)) for i, f in enumerate(fns)]
    [t.start() for t in ts]; [t.join(30) for t in ts]
    return out


def authorize(eid, aid):
    def f():
        with engine("owner").connect() as conn, conn.begin():
            return conn.execute(text("SELECT authorize_release(:e,:a,'APPROVE','sig','hash')"), {"e": eid, "a": aid}).scalar()
    return f


def release(eid, uid):
    def f():
        with engine("owner").connect() as conn, conn.begin():
            return conn.execute(text("SELECT execute_release(:e,:a)"), {"e": eid, "a": uid}).scalar()
    return f


def test_two_officials_authorise_simultaneously(seeded, uid):
    eid = make_final_exam(uid, "Concurrent authorisation exam")
    res = run_parallel([authorize(eid, uid["release1"]), authorize(eid, uid["release2"])])
    assert [r[0] for r in res] == ["ok", "ok"], res
    with tx(kind="owner") as c:
        assert scalar(c, "SELECT status FROM examinations WHERE id=:e", e=eid) == "AUTHORIZED"
        assert scalar(c, "SELECT count(*) FROM release_authorizations WHERE examination_id=:e", e=eid) == 2
        assert scalar(c, "SELECT count(*) FROM audit_logs WHERE event_type='RELEASE_THRESHOLD_MET' AND entity_id=:e", e=str(eid)) == 1      # transition happened exactly once
        assert one(c, "SELECT * FROM verify_audit_chain()")["ok"]


def test_same_authority_cannot_vote_twice_concurrently(seeded, uid):
    eid = make_final_exam(uid, "Double vote exam", threshold=3)
    res = run_parallel([authorize(eid, uid["release3"]), authorize(eid, uid["release3"])])
    assert sorted(r[0] for r in res) == ["err", "ok"], res
    assert "already cast" in [r for r in res if r[0] == "err"][0][1]
    with tx(kind="owner") as c:
        assert scalar(c, "SELECT count(*) FROM release_authorizations WHERE examination_id=:e", e=eid) == 1
        assert scalar(c, "SELECT status FROM examinations WHERE id=:e", e=eid) == "FINAL_SELECTED"      # threshold (3) not bypassed by duplicates


def test_duplicate_release_is_impossible(seeded, uid):
    eid = make_final_exam(uid, "Double release exam")
    run_parallel([authorize(eid, uid["release1"]), authorize(eid, uid["release2"])])
    res = run_parallel([release(eid, uid["release1"]), release(eid, uid["release2"]), release(eid, uid["admin"])])
    oks = [r for r in res if r[0] == "ok"]
    assert len(oks) == 1, res
    assert all("already been released" in r[1] for r in res if r[0] == "err")
    with tx(kind="owner") as c:
        assert scalar(c, "SELECT count(*) FROM audit_logs WHERE event_type='EXAM_RELEASED' AND entity_id=:e", e=str(eid)) == 1
        assert scalar(c, "SELECT count(DISTINCT status) FROM release_packages WHERE examination_id=:e", e=eid) == 1


def test_authorization_after_release_is_rejected_and_immutable(seeded, uid):
    eid = make_final_exam(uid, "Late authorisation exam")
    run_parallel([authorize(eid, uid["release1"]), authorize(eid, uid["release2"])])
    run_parallel([release(eid, uid["release1"])])
    res = run_parallel([authorize(eid, uid["release4"])])
    assert res[0][0] == "err" and "before release" in res[0][1]


def test_concurrent_reviewer_submissions_do_not_double_approve(seeded, uid):
    """Two threads submit the SAME assignment: exactly one review is recorded; no duplicate approval row."""
    from app.services import review_service as rs
    with tx(kind="owner") as c:
        q = one(c, """SELECT q.id FROM questions q WHERE q.status='IDENTITY_VERIFIED' LIMIT 1""")
        asg = [r["id"] for r in rows(c, "SELECT id FROM reviewer_relationships LIMIT 0")]
        elig = rs.eligible_reviewers(c, q["id"])[:3]
        c.execute(text("SELECT assign_reviewers(:q,CAST(:a AS jsonb),NULL,:u)"), {"q": q["id"], "u": uid["admin"],
                  "a": json.dumps([{"stage": s, "reviewer_id": r} for s, r in zip(["TECHNICAL_REVIEW", "SUBJECT_REVIEW", "DIFFICULTY_REVIEW"], elig)])})
        a = one(c, "SELECT a.id, a.reviewer_id FROM review_assignments a JOIN review_cycles cy ON cy.id=a.cycle_id WHERE cy.question_id=:q AND a.stage='TECHNICAL_REVIEW'", q=q["id"])

    def submit():
        with engine("owner").connect() as conn, conn.begin():
            return conn.execute(text("SELECT approve_question(:a,:r,'ok','s')"), {"a": a["id"], "r": a["reviewer_id"]}).scalar()
    res = run_parallel([submit, submit])
    assert sorted(r[0] for r in res) == ["err", "ok"], res
    with tx(kind="owner") as c:
        assert scalar(c, "SELECT count(*) FROM review_records WHERE assignment_id=:a", a=a["id"]) == 1
        assert scalar(c, "SELECT count(*) FROM question_approvals WHERE question_id=:q AND stage='TECHNICAL_REVIEW'", q=q["id"]) == 1
        assert scalar(c, "SELECT status FROM questions WHERE id=:q", q=q["id"]) == "SUBJECT_REVIEW"


def test_audit_chain_stays_valid_under_parallel_writes(seeded, uid):
    def w():
        with engine("owner").connect() as conn, conn.begin():
            for _ in range(10):
                conn.execute(text("SELECT log_audit_event(NULL,'CONCURRENCY_PROBE','probe','1','INFO','{}')"))
    run_parallel([w] * 6)
    with tx(kind="owner") as c:
        r = one(c, "SELECT * FROM verify_audit_chain()")
        assert r["ok"], r
