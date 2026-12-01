import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from app.core.permissions import ctx, Ctx
from app.db.session import rows, one, scalar, system
from app.schemas.schemas import ExamIn, BlueprintIn, GenerateIn
from app.services import paper_generation_service as pg

router = APIRouter(prefix="/api/examinations", tags=["examinations"])
EX = ("ADMIN", "EXAM_AUTHORITY")


@router.get("")
def list_exams(c: Ctx = Depends(ctx(*EX, "AUDITOR", "RELEASE_AUTHORITY"))):
    return {"items": rows(c.conn, "SELECT * FROM v_examination_overview ORDER BY examination_id DESC")}


@router.post("", status_code=201)
def create(body: ExamIn, c: Ctx = Depends(ctx(*EX))):
    d = body.model_dump()
    return {"id": scalar(c.conn, "SELECT create_examination(:n,:d,:du,CAST(:tm AS numeric),:nq,:neg,CAST(:mx AS numeric),:ct,:th,:ps,:nb,:u)", n=d["name"], d=d["exam_date"], du=d["duration_minutes"],
                         tm=d["total_marks"], nq=d["num_questions"], neg=d["negative_marking"], mx=d["max_exposure_score"], ct=d["candidate_target"],
                         th=d["auth_threshold"], ps=d["auth_pool_size"], nb=d["release_not_before"], u=c.uid)}


@router.get("/{eid}")
def get(eid: int, c: Ctx = Depends(ctx(*EX, "AUDITOR", "RELEASE_AUTHORITY"))):
    e = one(c.conn, "SELECT * FROM examinations WHERE id=:e", e=eid)
    if not e: raise HTTPException(404, "Examination not found")
    bp = rows(c.conn, """SELECT b.*, s.name AS subject_name, t.name AS topic_name FROM exam_blueprints b LEFT JOIN subjects s ON s.id = b.subject_id
                         LEFT JOIN topics t ON t.id = b.topic_id WHERE b.examination_id=:e ORDER BY b.rule_type, b.id""", e=eid)
    stats = scalar(c.conn, "SELECT generate_exam_statistics(:e)", e=eid)
    return {"examination": e, "blueprint": bp, "statistics": stats}


@router.put("/{eid}/blueprint")
def blueprint(eid: int, body: BlueprintIn, c: Ctx = Depends(ctx(*EX))):
    c.conn.execute(text("SELECT set_blueprint(:e, CAST(:r AS jsonb), :u)"), {"e": eid, "r": json.dumps([r.model_dump() for r in body.rules]), "u": c.uid})
    return {"ok": True}


@router.post("/{eid}/generate-candidates")
def generate(eid: int, body: GenerateIn = GenerateIn(), c: Ctx = Depends(ctx(*EX))):
    # trusted system service (reads question text for assembly & AI checks); one transaction => all-or-nothing
    from app.db.session import system
    with system(c.uid) as sc:
        return pg.generate_candidates(sc, c.uid, eid, body.count)


@router.get("/{eid}/candidates")
def candidates(eid: int, c: Ctx = Depends(ctx(*EX, "AUDITOR"))):
    return {"items": pg.candidate_list(c.conn, eid)}


@router.get("/{eid}/candidates/{pid}/questions")
def candidate_questions(eid: int, pid: int, c: Ctx = Depends(ctx(*EX, "AUDITOR"))):
    return {"items": pg.candidate_questions(c.conn, pid)}


@router.post("/{eid}/select-final")
def select_final(eid: int, c: Ctx = Depends(ctx(*EX))):
    from app.db.session import system
    with system(c.uid) as sc:
        return pg.select_final(sc, c.uid, eid)
