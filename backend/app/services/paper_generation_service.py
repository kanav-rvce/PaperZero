"""Examination engine: constraint-based candidate assembly, DB validation, AI validation, verifiable final selection."""
import json, secrets
from collections import defaultdict
from fastapi import HTTPException
from sqlalchemy import text
from app.core.config import get_settings
from app.core.security import unseal, aes_encrypt, shamir_split, share_dir, sha256_hex
from app.db.session import rows, one, scalar
from app.ai import assembler, similarity, solver, ambiguity
from app.services import randomization_service as rz

SIM_FAIL_THRESHOLD = 0.92


def exam_rules(conn, exam_id: int):
    e = one(conn, "SELECT * FROM examinations WHERE id=:e", e=exam_id)
    if not e:
        raise HTTPException(404, "Examination not found")
    bp = rows(conn, "SELECT * FROM exam_blueprints WHERE examination_id=:e", e=exam_id)
    r = assembler.Rules(e["num_questions"], float(e["total_marks"]),
                        {b["subject_id"]: b["required_count"] for b in bp if b["rule_type"] == "SUBJECT"},
                        {b["difficulty"]: b["required_count"] for b in bp if b["rule_type"] == "DIFFICULTY"},
                        {b["topic_id"]: b["required_count"] for b in bp if b["rule_type"] == "TOPIC"}, float(e["max_exposure_score"]))
    return e, r


def load_pool(conn):
    return rows(conn, """SELECT v.id AS version_id, q.id AS question_id, q.subject_id, q.topic_id, v.difficulty, v.marks, q.exposure_score, v.question_text
                         FROM questions q JOIN question_versions v ON v.question_id = q.id AND v.version_no = q.current_version_no
                         WHERE q.status = 'AVAILABLE_FOR_EXAMINATION' AND NOT q.is_canary
                           AND NOT EXISTS (SELECT 1 FROM question_ai_findings f WHERE f.version_id = v.id AND f.service = 'SOLVER' AND f.verdict = 'FLAG')
                         ORDER BY v.id""")


def _paper_material(conn, paper_id: int):
    qs = rows(conn, """SELECT pq.position, v.id AS version_id, v.question_text, v.marks, v.difficulty, q.id AS question_id, q.subject_id
                       FROM paper_questions pq JOIN question_versions v ON v.id = pq.question_version_id JOIN questions q ON q.id = v.question_id
                       WHERE pq.paper_id = :p ORDER BY pq.position""", p=paper_id)
    for q in qs:
        q["options"] = rows(conn, "SELECT label, option_text FROM question_options WHERE version_id=:v ORDER BY position", v=q["version_id"])
        q["key"] = unseal(scalar(conn, "SELECT system_answer_ciphertext(:v)", v=q["version_id"]))
    return qs


def ai_validate(conn, paper_id: int) -> dict:
    qs = _paper_material(conn, paper_id)
    out = {}
    pairs = similarity.similar_pairs([q["question_text"] for q in qs], SIM_FAIL_THRESHOLD)
    out["SIMILARITY"] = (not pairs, {"threshold": SIM_FAIL_THRESHOLD, "near_duplicate_pairs": [{"positions": [qs[i]["position"], qs[j]["position"]], "similarity": s} for i, j, s in pairs]})
    flagged, abstain, ok, amb = [], 0, 0, []
    for q in qs:
        r = solver.check(q["question_text"], q["options"], q["key"])
        conn.execute(text("SELECT record_ai_finding(:v,'SOLVER',:vd,CAST(:d AS jsonb))"), {"v": q["version_id"], "vd": r["verdict"], "d": json.dumps({k: v for k, v in r.items() if k != "verdict"})})
        if r["verdict"] == "FLAG": flagged.append({"position": q["position"], "version_id": q["version_id"], **{k: r[k] for k in r if k != "verdict"}})
        elif r["verdict"] == "ABSTAIN": abstain += 1
        else: ok += 1
        a = ambiguity.detect(q["question_text"], q["options"])
        conn.execute(text("SELECT record_ai_finding(:v,'AMBIGUITY',:vd,CAST(:d AS jsonb))"), {"v": q["version_id"], "vd": a["verdict"], "d": json.dumps({"issues": a["issues"]})})
        if a["verdict"] == "FLAG": amb.append({"position": q["position"], "issues": a["issues"]})
    # NOTE: key labels are compared in memory only; they never enter a response.
    out["SOLVER"] = (not flagged, {"agree": ok, "abstained": abstain, "disagreements": flagged, "official_key_modified": False})
    out["AMBIGUITY"] = (not amb, {"flagged_questions": amb})
    for name, (passed, details) in out.items():
        conn.execute(text("SELECT record_paper_validation(:p,:n,:ok,CAST(:d AS jsonb))"), {"p": paper_id, "n": name, "ok": passed, "d": json.dumps(details)})
    return {k: v[0] for k, v in out.items()}


def generate_candidates(conn, actor: int, exam_id: int, count: int | None = None) -> dict:
    """ONE transaction (the caller's): either every candidate + mapping + validation row persists, or none."""
    e, rules = exam_rules(conn, exam_id)
    if e["status"] not in ("BLUEPRINT_READY", "CANDIDATES_GENERATED"):
        raise HTTPException(409, f"Examination is {e['status']}; blueprint must be ready")
    pool = load_pool(conn)
    if not pool:
        raise HTTPException(409, "The approved question vault is empty")
    count = count or e["candidate_target"]
    sim = similarity.similarity_matrix([p["question_text"] for p in pool])
    rng = assembler.RNG()
    seen, made = set(), []
    nxt = (scalar(conn, "SELECT coalesce(max(candidate_no),0) FROM candidate_papers WHERE examination_id=:e", e=exam_id) or 0) + 1
    attempts = 0
    while len(made) < count and attempts < count * 25:
        attempts += 1
        sel = assembler.assemble(pool, rules, rng, sim)
        if sel is None or tuple(sorted(sel)) in seen:
            continue
        seen.add(tuple(sorted(sel)))
        pid = scalar(conn, "SELECT create_candidate_paper(:e,:n,:a,CAST(:v AS bigint[]),:u)", e=exam_id, n=nxt, a=assembler.ALGORITHM_VERSION,
                     v="{" + ",".join(map(str, sel)) + "}", u=actor)
        made.append({"paper_id": pid, "candidate_no": nxt}); nxt += 1
    if not made:
        raise HTTPException(409, "Blueprint constraints cannot be satisfied by the approved vault (check pool size, topics, exposure cap)")
    for m in made:
        db = scalar(conn, "SELECT run_paper_constraint_validation(:p)", p=m["paper_id"])
        ai = ai_validate(conn, m["paper_id"])
        m["status"] = scalar(conn, "SELECT finalize_paper_status(:p)", p=m["paper_id"])
        m["validation"] = {"database": db, "ai": ai}
    return {"generated": len(made), "requested": count, "candidates": made, "algorithm": assembler.ALGORITHM_VERSION}


def candidate_list(conn, exam_id: int):
    papers = rows(conn, "SELECT * FROM v_candidate_paper_summary WHERE examination_id=:e ORDER BY candidate_no", e=exam_id)
    for p in papers:
        p["validations"] = rows(conn, """SELECT DISTINCT ON (validator) validator, passed, details, created_at FROM paper_validations
                                         WHERE paper_id=:p ORDER BY validator, id DESC""", p=p["paper_id"])
        p["mix"] = rows(conn, """SELECT v.difficulty, count(*) AS n FROM paper_questions pq JOIN question_versions v ON v.id = pq.question_version_id
                                 WHERE pq.paper_id=:p GROUP BY 1 ORDER BY 1""", p=p["paper_id"])
        p["subjects"] = rows(conn, """SELECT s.code, count(*) AS n FROM paper_questions pq JOIN question_versions v ON v.id = pq.question_version_id
                                      JOIN questions q ON q.id = v.question_id JOIN subjects s ON s.id = q.subject_id WHERE pq.paper_id=:p GROUP BY 1 ORDER BY 1""", p=p["paper_id"])
    return papers


def candidate_questions(conn, paper_id: int):
    """Metadata only (no text, no keys): what an administrator may see of an unreleased paper."""
    return rows(conn, """SELECT pq.position, qc.question_code, qc.subject_code, qc.topic_name, qc.difficulty, qc.marks, qc.exposure_score, qc.exposure_level, v.content_hash
                         FROM paper_questions pq JOIN question_versions v ON v.id = pq.question_version_id
                         JOIN v_question_current qc ON qc.id = v.question_id WHERE pq.paper_id=:p ORDER BY pq.position""", p=paper_id)


def select_final(conn, actor: int, exam_id: int, fixed_seed: bytes | None = None) -> dict:
    e = one(conn, "SELECT * FROM examinations WHERE id=:e FOR UPDATE", e=exam_id)
    if not e:
        raise HTTPException(404, "Examination not found")
    if e["status"] != "CANDIDATES_GENERATED":
        raise HTTPException(409, f"Examination is {e['status']}")
    valid = [r["id"] for r in rows(conn, "SELECT id FROM candidate_papers WHERE examination_id=:e AND validation_status='VALID' ORDER BY id", e=exam_id)]
    if not valid:
        raise HTTPException(409, "No VALID candidate paper is available (flagged candidates need human review)")
    rid, result, info = rz.record(conn, "FINAL_PAPER_SELECTION", "examination", exam_id, valid, {"valid_pool": len(valid)}, actor, fixed_seed)
    paper_id = result["selected_paper_id"]
    conn.execute(text("SELECT select_final_paper(:e,:p,:r,:u)"), {"e": exam_id, "p": paper_id, "r": rid, "u": actor})
    seal_packages(conn, actor, exam_id, paper_id)
    return {"selected": "hidden-until-release-details-visible-to-authorities", "paper_id": paper_id, "randomization_id": rid, **info,
            "valid_pool_size": len(valid)}


def seal_packages(conn, actor: int, exam_id: int, paper_id: int):
    """Encrypt the final paper once per centre (AES-256-GCM). The key is split with Shamir (t-of-n) into SIMULATED custody."""
    e = one(conn, "SELECT * FROM examinations WHERE id=:e", e=exam_id)
    qs = _paper_material(conn, paper_id)
    paper = {"examination": e["name"], "duration_minutes": e["duration_minutes"], "total_marks": float(e["total_marks"]),
             "questions": [{"position": q["position"], "text": q["question_text"], "marks": float(q["marks"]),
                            "options": [{"label": o["label"], "text": o["option_text"]} for o in q["options"]]} for q in qs]}
    plaintext = json.dumps(paper, sort_keys=True).encode()
    authorities = rows(conn, """SELECT u.id FROM users u JOIN user_roles ur ON ur.user_id = u.id JOIN roles r ON r.id = ur.role_id AND r.code = 'RELEASE_AUTHORITY'
                                WHERE u.status = 'ACTIVE' AND u.id <> :c ORDER BY u.id LIMIT :n""", c=e["created_by"], n=e["auth_pool_size"])
    if len(authorities) < e["auth_threshold"]:
        raise HTTPException(409, "Not enough eligible release authorities for the configured threshold")
    key = secrets.token_bytes(32)
    shares = shamir_split(key, len(authorities), e["auth_threshold"])
    d = share_dir() / str(exam_id); d.mkdir(parents=True, exist_ok=True)
    commits = []
    for (x, y), a in zip(shares, authorities):
        blob = json.dumps({"exam_id": exam_id, "authority_id": a["id"], "x": x, "y": hex(y)})
        (d / f"{a['id']}.json").write_text(blob)
        commits.append({"authority_id": a["id"], "share_sha256": sha256_hex(blob)})
    meta = {"shares": commits, "plaintext_sha256": sha256_hex(plaintext), "custody": "SIMULATED (files in keystore/shares), not an HSM"}
    for c in rows(conn, "SELECT id, code FROM exam_centres ORDER BY id"):
        ct, nonce = aes_encrypt(key, plaintext, f"exam:{exam_id}:centre:{c['code']}".encode())
        conn.execute(text("SELECT register_release_package(:e,:c,:ct,:n,CAST(:m AS jsonb),:u)"),
                     {"e": exam_id, "c": c["id"], "ct": ct, "n": nonce, "m": json.dumps(meta), "u": actor})
