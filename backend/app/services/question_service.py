import json, secrets
from fastapi import HTTPException
from sqlalchemy import text
from app.core.permissions import Ctx
from app.core.security import seal, unseal, sign
from app.db.session import rows, one, scalar, system


def _opts(options):
    return json.dumps([{"label": o["label"].upper(), "text": o["text"].strip()} for o in options])


def _hash_and_sig(ctx: Ctx, d: dict, cipher: str):
    h = scalar(ctx.conn, "SELECT compute_content_hash(:t,:ty,:d,CAST(:m AS numeric),CAST(:n AS numeric),:l,CAST(:o AS jsonb),:c)",
               t=d["question_text"], ty=d["question_type"], d=d["difficulty"], m=d["marks"], n=d["negative_marks"],
               l=d["language"], o=_opts(d["options"]), c=cipher)
    return h, sign(ctx.uid, h)


def create_question(ctx: Ctx, d: dict) -> int:
    labels = [o["label"].upper() for o in d["options"]]
    if d["correct_label"].upper() not in labels:
        raise HTTPException(422, "correct_label must be one of the option labels")
    cipher = seal(d["correct_label"].upper())
    h, sig = _hash_and_sig(ctx, d, cipher)
    qid = scalar(ctx.conn, """SELECT create_question(:s,:t,:u,:txt,:ty,:df,CAST(:m AS numeric),CAST(:n AS numeric),:l,CAST(:o AS jsonb),:c,:h,:sig,CAST(:tags AS text[]),false)""",
                 s=d["subject_id"], t=d["topic_id"], u=ctx.uid, txt=d["question_text"], ty=d["question_type"], df=d["difficulty"],
                 m=d["marks"], n=d["negative_marks"], l=d["language"], o=_opts(d["options"]), c=cipher, h=h, sig=sig,
                 tags=d.get("tags") or [])
    return qid


def create_version(ctx: Ctx, qid: int, d: dict) -> int:
    cipher = seal(d["correct_label"].upper())
    h, sig = _hash_and_sig(ctx, d, cipher)
    return scalar(ctx.conn, "SELECT create_question_version(:q,:u,:rv,:txt,:ty,:df,CAST(:m AS numeric),CAST(:n AS numeric),:l,CAST(:o AS jsonb),:c,:h,:sig,:note)",
                  q=qid, u=ctx.uid, rv=d.get("expected_row_version"), txt=d["question_text"], ty=d["question_type"], df=d["difficulty"],
                  m=d["marks"], n=d["negative_marks"], l=d["language"], o=_opts(d["options"]), c=cipher, h=h, sig=sig,
                  note=d.get("change_note"))


def list_questions(ctx: Ctx, status=None, subject_id=None, topic_id=None, difficulty=None, search=None, limit=25, offset=0):
    cols = ("question_code, id, status, subject_code, subject_name, topic_id, topic_name, difficulty, marks, current_version_no, content_hash, "
            "created_at, updated_at")
    if ctx.db_role != "paperzero_reviewer":
        cols += ", creator_id, exposure_score, exposure_level, quality_score, row_version"
    where, p = ["NOT is_canary" if ctx.db_role != "paperzero_reviewer" else "true"], {}
    for k, v, cond in [("status", status, "status = :status"), ("sid", subject_id, "subject_id = :sid"), ("tid", topic_id, "topic_id = :tid"),
                       ("diff", difficulty, "difficulty = :diff")]:
        if v:
            where.append(cond); p[k] = v
    if search:
        where.append("(question_code ILIKE :s OR topic_name ILIKE :s OR subject_name ILIKE :s)"); p["s"] = f"%{search}%"
    w = " AND ".join(where)
    total = scalar(ctx.conn, f"SELECT count(*) FROM v_question_current WHERE {w}", **p)
    items = rows(ctx.conn, f"SELECT {cols} FROM v_question_current WHERE {w} ORDER BY id DESC LIMIT :l OFFSET :o", l=limit, o=offset, **p)
    return {"items": items, "total": total}


def _denied(ctx: Ctx, qid: int):
    """Record the out-of-scope attempt in its own transaction (it must survive the 404 rollback)."""
    with system(ctx.uid) as sc:
        if scalar(sc, "SELECT 1 FROM questions WHERE id=:q", q=qid):
            sc.execute(text("SELECT record_question_access(:q,NULL,:u,'VIEW_CONTENT',CAST(:s AS uuid),:ip,NULL)"),
                       {"q": qid, "u": ctx.uid, "s": ctx.principal.session_id, "ip": ctx.principal.ip})
    raise HTTPException(404, "Question not found or not within your authorised scope")


def get_question(ctx: Ctx, qid: int) -> dict:
    cols = "*" if ctx.db_role != "paperzero_reviewer" else ("question_code, id, status, subject_id, subject_code, subject_name, topic_id, topic_name, "
                                                           "current_version_no, version_id, question_type, difficulty, marks, negative_marks, language, content_hash")
    meta = one(ctx.conn, f"SELECT {cols} FROM v_question_current WHERE id=:q", q=qid)
    if not meta:
        _denied(ctx, qid)
    out = {"meta": meta}
    if ctx.db_role in ("paperzero_setter", "paperzero_reviewer"):
        v = one(ctx.conn, "SELECT id, version_no, question_text, content_hash, signature, created_at FROM question_versions WHERE id=:v", v=meta["version_id"])
        if not v:   # visible metadata but no content scope (e.g. reviewer outside active stage)
            raise HTTPException(403, "Content is not available in the current workflow stage")
        options = rows(ctx.conn, "SELECT label, option_text FROM question_options WHERE version_id=:v ORDER BY position", v=v["id"])
        out["content"] = {"question_text": v["question_text"], "options": options, "version_no": v["version_no"], "signature": v["signature"]}
        scalar(ctx.conn, "SELECT record_question_access(:q,:v,:u,'VIEW_CONTENT',CAST(:s AS uuid),:ip,NULL)", q=qid, v=v["id"], u=ctx.uid,
               s=ctx.principal.session_id, ip=ctx.principal.ip)
        tok = secrets.token_hex(8)
        with system(ctx.uid) as sc:    # watermark token issued per (viewer, question): see security_service.report_leak
            sc.execute(text("SELECT issue_canary_token(:t,'WATERMARK',:v,:q,:u)"), {"t": tok, "v": v["id"], "q": qid, "u": ctx.uid})
        out["watermark"] = tok
        if ctx.db_role == "paperzero_setter" and meta["creator_id"] == ctx.uid:      # key + feedback only for the question's own creator
            with system(ctx.uid) as sc:
                ct = scalar(sc, "SELECT system_answer_ciphertext(:v)", v=v["id"])
            out["correct_label"] = unseal(ct)
            out["feedback"] = rows(ctx.conn, "SELECT * FROM setter_feedback(:q,:u)", q=qid, u=ctx.uid)
    else:
        scalar(ctx.conn, "SELECT record_question_access(:q,:v,:u,'VIEW_METADATA',CAST(:s AS uuid),:ip,NULL)", q=qid, v=meta["version_id"], u=ctx.uid,
               s=ctx.principal.session_id, ip=ctx.principal.ip)
    return out


def history(ctx: Ctx, qid: int) -> dict:
    if not one(ctx.conn, "SELECT 1 FROM questions WHERE id=:q", q=qid):
        _denied(ctx, qid)
    vcols = "id, version_no, difficulty, marks, negative_marks, content_hash, signature, change_note, created_at"
    if ctx.db_role != "paperzero_reviewer":
        vcols += ", created_by"
    out = {"versions": rows(ctx.conn, f"SELECT {vcols} FROM question_versions WHERE question_id=:q ORDER BY version_no", q=qid)}
    if ctx.db_role in ("paperzero_admin", "paperzero_auditor", "paperzero_readonly"):
        out["approvals"] = rows(ctx.conn, """SELECT qa.stage, qa.version_id, u.full_name AS approved_by, qa.created_at, qa.signature
                                             FROM question_approvals qa JOIN users u ON u.id = qa.approved_by WHERE qa.question_id=:q ORDER BY qa.id""", q=qid)
        out["workflow"] = rows(ctx.conn, "SELECT from_state, to_state, actor_id, note, created_at FROM workflow_events WHERE entity_type='question' AND entity_id=:q ORDER BY id", q=qid)
    return out


def submit(ctx: Ctx, qid: int):
    """submit_question() also performs identity verification (content hash recompute + signature + creator state) in the SAME transaction."""
    ctx.conn.execute(text("SELECT submit_question(:q,:u)"), {"q": qid, "u": ctx.uid})
    st = scalar(ctx.conn, "SELECT status FROM v_question_current WHERE id=:q", q=qid)
    return {"identity_verified": st == "IDENTITY_VERIFIED", "status": st}
