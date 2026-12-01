import json
from fastapi import HTTPException
from sqlalchemy import text
from app.core.permissions import Ctx
from app.core.security import sign, unseal
from app.db.session import rows, one, scalar, system
from app.services import randomization_service as rz


def eligible_reviewers(conn, question_id: int) -> list[int]:
    """Exclude creator, same-institution, declared relationships, over-capacity and already-assigned reviewers."""
    r = rows(conn, """
      SELECT u.id FROM users u
      JOIN user_roles ur ON ur.user_id = u.id JOIN roles ro ON ro.id = ur.role_id AND ro.code = 'REVIEWER'
      JOIN questions q ON q.id = :q
      JOIN users cu ON cu.id = q.creator_id
      WHERE u.status = 'ACTIVE' AND u.id <> q.creator_id AND u.institution_id <> cu.institution_id
        AND NOT EXISTS (SELECT 1 FROM reviewer_relationships rr WHERE rr.user_a = least(u.id, q.creator_id) AND rr.user_b = greatest(u.id, q.creator_id))
        AND (SELECT count(*) FROM review_assignments a WHERE a.reviewer_id = u.id AND a.status = 'ASSIGNED')
              < coalesce((SELECT (value)::text::int FROM system_settings WHERE key = 'review.max_open_assignments'), 30)
        AND NOT EXISTS (SELECT 1 FROM review_assignments a JOIN review_cycles c ON c.id = a.cycle_id
                         WHERE c.question_id = q.id AND a.reviewer_id = u.id)
      ORDER BY u.id""", q=question_id)
    return [x["id"] for x in r]


def assign(ctx: Ctx, question_id: int, required: int = 1, due_days: int = 7, fixed_seed: bytes | None = None) -> dict:
    cands = eligible_reviewers(ctx.conn, question_id)
    need = required * len(rz.STAGES)
    if len(cands) < need:
        raise HTTPException(409, f"Only {len(cands)} eligible reviewers; {need} required")
    rid, result, info = rz.record(ctx.conn, "REVIEWER_ASSIGNMENT", "question", question_id, cands, {"required": required}, ctx.uid, fixed_seed)
    cycle = scalar(ctx.conn, "SELECT assign_reviewers(:q,CAST(:a AS jsonb),:r,:u,:d,:req)", q=question_id,
                   a=json.dumps(result["assignments"]), r=rid, u=ctx.uid, d=due_days, req=required)
    return {"cycle_id": cycle, "randomization_id": rid, "eligible_pool_size": len(cands), "commitments": info["commitments"], "seed_hash": info["seed_hash"]}


def my_assignments(ctx: Ctx, status: str | None = None):
    w = "a.reviewer_id = :u" + (" AND a.status = :s" if status else "")
    return rows(ctx.conn, f"""
      SELECT a.id AS assignment_id, a.stage, a.status, a.assigned_at, a.due_at, qc.id AS question_id, qc.question_code, qc.subject_name,
             qc.topic_name, qc.difficulty, qc.marks, qc.status AS question_status,
             (a.status = 'ASSIGNED' AND a.stage = qc.status) AS actionable,
             (a.status = 'ASSIGNED' AND a.due_at < clock_timestamp()) AS overdue
      FROM review_assignments a JOIN review_cycles c ON c.id = a.cycle_id JOIN v_question_current qc ON qc.id = c.question_id
      WHERE {w} ORDER BY (a.status = 'ASSIGNED') DESC, a.due_at""", u=ctx.uid, s=status)


def history(ctx: Ctx):
    return rows(ctx.conn, """
      SELECT rr.id, a.id AS assignment_id, a.stage, rr.decision, rr.comments, rr.rejection_reason, rr.technical_observations, rr.submitted_at, qc.question_code
      FROM review_records rr JOIN review_assignments a ON a.id = rr.assignment_id JOIN review_cycles c ON c.id = a.cycle_id
      JOIN v_question_current qc ON qc.id = c.question_id WHERE a.reviewer_id = :u ORDER BY rr.submitted_at DESC""", u=ctx.uid)


def submit(ctx: Ctx, assignment_id: int, decision: str, comments: str | None, reason: str | None, obs: str | None) -> dict:
    a = one(ctx.conn, "SELECT a.id, a.stage, c.question_id FROM review_assignments a JOIN review_cycles c ON c.id=a.cycle_id WHERE a.id=:i AND a.reviewer_id=:u",
            i=assignment_id, u=ctx.uid)
    if not a:
        raise HTTPException(404, "Assignment not found")
    sig = sign(ctx.uid, f"review|{assignment_id}|{decision}")
    rid = scalar(ctx.conn, "SELECT submit_review(:a,:u,:d,:c,:r,:o,:s)", a=assignment_id, u=ctx.uid, d=decision, c=comments, r=reason, o=obs, s=sig)
    st = scalar(ctx.conn, "SELECT status FROM v_question_current WHERE id=:q", q=a["question_id"])
    return {"review_id": rid, "question_status_after": st}


def reveal_answer(ctx: Ctx, assignment_id: int) -> dict:
    a = one(ctx.conn, """SELECT c.version_id, c.question_id FROM review_assignments a JOIN review_cycles c ON c.id=a.cycle_id
                         WHERE a.id=:i AND a.reviewer_id=:u""", i=assignment_id, u=ctx.uid)
    if not a:
        raise HTTPException(404, "Assignment not found")
    ct = scalar(ctx.conn, "SELECT reviewer_answer_ciphertext(:v,:u)", v=a["version_id"], u=ctx.uid)
    scalar(ctx.conn, "SELECT record_question_access(:q,:v,:u,'VIEW_ANSWER',CAST(:s AS uuid),:ip,NULL)", q=a["question_id"], v=a["version_id"], u=ctx.uid,
           s=ctx.principal.session_id, ip=ctx.principal.ip)
    if not ct:
        raise HTTPException(403, "The answer key is not available to you at this workflow stage")
    return {"correct_label": unseal(ct), "note": "this disclosure is audited and increases the question's exposure score"}
