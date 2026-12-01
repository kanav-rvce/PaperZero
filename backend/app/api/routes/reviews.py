from fastapi import APIRouter, Depends
from app.core.permissions import ctx, Ctx
from app.db.session import rows, scalar
from app.schemas.schemas import ReviewIn, AssignIn, ReassignIn
from app.services import review_service as rs

router = APIRouter(prefix="/api/reviews", tags=["reviews"])


@router.get("/assigned")
def assigned(c: Ctx = Depends(ctx("REVIEWER"))):
    # Later-stage assignments are hidden by row-level security until their stage starts; only their number is reported.
    waiting = scalar(c.conn, """SELECT count(*) FROM review_assignments a WHERE a.reviewer_id = :u AND a.status = 'ASSIGNED'
                                AND NOT EXISTS (SELECT 1 FROM review_cycles cy JOIN questions q ON q.id = cy.question_id
                                                WHERE cy.id = a.cycle_id AND q.status = a.stage)""", u=c.uid)
    return {"items": rs.my_assignments(c), "waiting": waiting}


@router.get("/pending")
def pending(c: Ctx = Depends(ctx("REVIEWER"))):
    return {"items": [x for x in rs.my_assignments(c, "ASSIGNED")]}


@router.get("/history")
def history(c: Ctx = Depends(ctx("REVIEWER"))):
    return {"items": rs.history(c)}


@router.post("/{assignment_id}/submit")
def submit(assignment_id: int, body: ReviewIn, c: Ctx = Depends(ctx("REVIEWER"))):
    return rs.submit(c, assignment_id, body.decision, body.comments, body.rejection_reason, body.technical_observations)


@router.post("/{assignment_id}/reveal-answer")
def reveal(assignment_id: int, c: Ctx = Depends(ctx("REVIEWER"))):
    return rs.reveal_answer(c, assignment_id)


@router.post("/assign/{question_id}")
def assign(question_id: int, body: AssignIn = AssignIn(), c: Ctx = Depends(ctx("ADMIN", "EXAM_AUTHORITY"))):
    return rs.assign(c, question_id, body.required_per_stage, body.due_days)


@router.get("/question/{question_id}")
def question_cycle(question_id: int, c: Ctx = Depends(ctx("ADMIN", "EXAM_AUTHORITY", "AUDITOR"))):
    return {"assignments": rows(c.conn, """SELECT a.id, a.stage, a.status, a.reviewer_id, u.full_name AS reviewer, u.username AS reviewer_username, a.assigned_at, a.due_at, a.randomization_id, a.reassignment_reason,
                                           rr.decision, rr.submitted_at FROM review_assignments a JOIN review_cycles cy ON cy.id = a.cycle_id JOIN users u ON u.id = a.reviewer_id
                                           LEFT JOIN review_records rr ON rr.assignment_id = a.id WHERE cy.question_id = :q ORDER BY a.id""", q=question_id)}


@router.post("/{assignment_id}/reassign")
def reassign(assignment_id: int, body: ReassignIn, c: Ctx = Depends(ctx("ADMIN"))):
    return {"new_assignment_id": scalar(c.conn, "SELECT reassign_reviewer(:a,:n,:r,:u)", a=assignment_id, n=body.new_reviewer_id, r=body.reason, u=c.uid)}


@router.post("/vault/{question_id}")
def to_vault(question_id: int, override: bool = False, c: Ctx = Depends(ctx("ADMIN", "EXAM_AUTHORITY"))):
    return {"result": scalar(c.conn, "SELECT release_to_vault(:q,:u,:o)", q=question_id, u=c.uid, o=override)}
