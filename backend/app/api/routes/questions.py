from fastapi import APIRouter, Depends, HTTPException, Query
from app.core.permissions import ctx, Ctx
from app.db.session import rows, one
from app.schemas.schemas import QuestionIn, VersionIn
from app.services import question_service as qs, exposure_service

router = APIRouter(prefix="/api", tags=["questions"])
ANY = ("ADMIN", "EXAM_AUTHORITY", "SETTER", "REVIEWER", "AUDITOR")


@router.get("/meta/taxonomy")
def taxonomy(c: Ctx = Depends(ctx(*ANY, "RELEASE_AUTHORITY"))):
    return {"subjects": rows(c.conn, "SELECT id, code, name FROM subjects ORDER BY id"),
            "topics": rows(c.conn, "SELECT id, subject_id, name FROM topics ORDER BY subject_id, id"),
            "institutions": rows(c.conn, "SELECT id, code, name FROM institutions ORDER BY id")}


@router.get("/questions")
def list_questions(status: str | None = None, subject_id: int | None = None, topic_id: int | None = None, difficulty: str | None = None,
                   search: str | None = Query(None, max_length=60), limit: int = Query(25, ge=1, le=200), offset: int = Query(0, ge=0),
                   c: Ctx = Depends(ctx("ADMIN", "EXAM_AUTHORITY", "SETTER", "AUDITOR", "REVIEWER"))):
    return qs.list_questions(c, status, subject_id, topic_id, difficulty, search, limit, offset)


@router.post("/questions", status_code=201)
def create_question(body: QuestionIn, c: Ctx = Depends(ctx("SETTER"))):
    return {"id": qs.create_question(c, body.model_dump())}


@router.get("/questions/{qid}")
def get_question(qid: int, c: Ctx = Depends(ctx("SETTER", "REVIEWER", "ADMIN", "EXAM_AUTHORITY", "AUDITOR"))):
    return qs.get_question(c, qid)


@router.get("/questions/{qid}/status")
def question_status(qid: int, c: Ctx = Depends(ctx("SETTER", "REVIEWER", "ADMIN", "EXAM_AUTHORITY", "AUDITOR"))):
    """Change detector for live screens. Returns no content, so it is polled without creating access-log entries; RLS still applies."""
    return {"state": one(c.conn, "SELECT status, current_version_no, updated_at FROM v_question_current WHERE id=:q", q=qid)}


@router.post("/questions/{qid}/versions", status_code=201)
def new_version(qid: int, body: VersionIn, c: Ctx = Depends(ctx("SETTER"))):
    return {"version_no": qs.create_version(c, qid, body.model_dump())}


@router.post("/questions/{qid}/submit")
def submit(qid: int, c: Ctx = Depends(ctx("SETTER"))):
    return qs.submit(c, qid)


@router.get("/questions/{qid}/history")
def history(qid: int, c: Ctx = Depends(ctx("SETTER", "REVIEWER", "ADMIN", "EXAM_AUTHORITY", "AUDITOR"))):
    return qs.history(c, qid)


@router.get("/questions/{qid}/exposure")
def exposure(qid: int, c: Ctx = Depends(ctx("ADMIN", "EXAM_AUTHORITY", "AUDITOR"))):
    r = exposure_service.question_exposure(c, qid)
    if not r: raise HTTPException(404, "Question not found")
    return r
