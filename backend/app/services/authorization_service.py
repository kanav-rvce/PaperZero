import json
from fastapi import HTTPException
from sqlalchemy import text
from app.core.security import sign, verify_signature, sha256_hex, shamir_combine, share_dir, aes_decrypt
from app.db.session import rows, one, scalar, system
from app.services.second_factor import get_second_factor


def authorize(ctx, exam_id: int, decision: str, palm_proof: str | None) -> dict:
    sf = get_second_factor().verify(ctx.uid, palm_proof)
    if not sf["verified"]:
        with system(ctx.uid) as sc:
            sc.execute(text("SELECT app_log_event(:u,'LOGIN_FAILED','examination',:e,'ALERT',CAST(:m AS jsonb))"),
                       {"u": ctx.uid, "e": str(exam_id), "m": json.dumps({"reason": "second factor failed", "adapter": sf["adapter"]})})
        raise HTTPException(403, "Second-factor verification failed (simulated palm-vein adapter)")
    if not one(ctx.conn, "SELECT 1 FROM examinations WHERE id=:e", e=exam_id):
        raise HTTPException(404, "Examination not found")
    msg = f"AUTHORIZE|exam={exam_id}|authority={ctx.uid}|paper={scalar(ctx.conn, 'SELECT exam_paper_hash(:e)', e=exam_id)}|decision={decision}"
    sig = sign(ctx.uid, msg)
    res = scalar(ctx.conn, "SELECT authorize_release(:e,:u,:d,:s,:h)", e=exam_id, u=ctx.uid, d=decision, s=sig, h=sha256_hex(msg))
    return {**res, "second_factor": {"adapter": sf["adapter"], "simulated": True}}


def status(ctx, exam_id: int) -> dict:
    e = one(ctx.conn, "SELECT id, name, status, auth_threshold, auth_pool_size, release_not_before, released_at FROM examinations WHERE id=:e", e=exam_id)
    if not e:
        raise HTTPException(404, "Examination not found")
    paper_hash = scalar(ctx.conn, "SELECT exam_paper_hash(:e)", e=exam_id)
    auths = rows(ctx.conn, """SELECT ra.id, ra.authority_id, u.full_name, ra.decision, ra.created_at, ra.signature, ra.message_hash, sc.public_key
                              FROM release_authorizations ra JOIN users u ON u.id = ra.authority_id
                              LEFT JOIN security_credentials sc ON sc.user_id = u.id AND sc.credential_type = 'ED25519_SIGNING'
                              WHERE ra.examination_id=:e ORDER BY ra.id""", e=exam_id)
    for a in auths:
        msg = f"AUTHORIZE|exam={exam_id}|authority={a['authority_id']}|paper={paper_hash}|decision={a['decision']}"
        a["signature_valid"] = bool(a["public_key"]) and verify_signature(a["public_key"], a["signature"], msg)
        a.pop("public_key")
    eligible = rows(ctx.conn, """SELECT u.id, u.full_name FROM users u JOIN user_roles ur ON ur.user_id = u.id JOIN roles r ON r.id = ur.role_id AND r.code = 'RELEASE_AUTHORITY'
                                 WHERE u.status = 'ACTIVE' ORDER BY u.id""")
    pk = rows(ctx.conn, "SELECT centre_id, package_hash, status, released_at FROM release_packages WHERE examination_id=:e ORDER BY centre_id", e=exam_id)
    approvals = sum(1 for a in auths if a["decision"] == "APPROVE")
    return {"examination": e, "approvals": approvals, "threshold": e["auth_threshold"], "threshold_met": approvals >= e["auth_threshold"],
            "authorizations": auths, "eligible_authorities": eligible, "packages": pk,
            "custody_note": "Threshold approval is a database-enforced workflow; key-share custody is SIMULATED (see docs/security_model.md)"}


def _reconstruct(exam_id: int, approving: list[int], commitments: list[dict]):
    from app.core.security import _P  # noqa
    shares = []
    cm = {c["authority_id"]: c["share_sha256"] for c in commitments}
    for a in approving:
        f = share_dir() / str(exam_id) / f"{a}.json"
        if not f.exists():
            continue
        blob = f.read_text()
        if sha256_hex(blob) != cm.get(a):
            raise HTTPException(500, f"Key share of authority {a} fails its commitment check")
        j = json.loads(blob)
        shares.append((j["x"], int(j["y"], 16)))
    return shares


def _decrypt_packages(conn, exam_id: int, only_first: bool = False):
    approving = [r["authority_id"] for r in rows(conn, "SELECT authority_id FROM release_authorizations WHERE examination_id=:e AND decision='APPROVE' ORDER BY id", e=exam_id)]
    pk = rows(conn, """SELECT p.*, c.code FROM release_packages p JOIN exam_centres c ON c.id = p.centre_id WHERE p.examination_id=:e ORDER BY p.id""", e=exam_id)
    if not pk:
        raise HTTPException(409, "No release packages")
    th = pk[0]["threshold"]
    shares = _reconstruct(exam_id, approving, pk[0]["key_commitments"]["shares"])
    if len(shares) < th:
        raise HTTPException(409, f"Only {len(shares)} key shares available; {th} required")
    key = shamir_combine(shares[:th])
    out = []
    for p in pk[:1] if only_first else pk:
        try:
            plain = aes_decrypt(key, bytes(p["ciphertext"]), bytes(p["nonce"]), f"exam:{exam_id}:centre:{p['code']}".encode())
        except Exception:
            raise HTTPException(500, "Package decryption failed - key reconstruction or ciphertext integrity error")
        if sha256_hex(plain) != p["key_commitments"]["plaintext_sha256"]:
            raise HTTPException(500, "Decrypted package does not match its commitment")
        out.append((p["code"], plain))
    return out


def execute(ctx, exam_id: int) -> dict:
    res = scalar(ctx.conn, "SELECT execute_release(:e,:u)", e=exam_id, u=ctx.uid)       # DB enforces threshold, state, window, no double release
    with system(ctx.uid) as sc:
        # the same transaction cannot see the ctx tx's changes, so verification reads the sealed packages (unchanged by release)
        pk = _decrypt_packages(sc, exam_id)
    res["packages_decrypted_and_verified"] = len(pk)
    return res


def released_paper(ctx, exam_id: int) -> dict:
    st = scalar(ctx.conn, "SELECT status FROM examinations WHERE id=:e", e=exam_id)
    if st != "RELEASED":
        raise HTTPException(403, "The paper does not exist in readable form before authorised release")
    with system(ctx.uid) as sc:
        code, plain = _decrypt_packages(sc, exam_id, only_first=True)[0]
        sc.execute(text("SELECT app_log_event(:u,'PAPER_VIEWED','examination',:e,'ALERT','{}')"), {"u": ctx.uid, "e": str(exam_id)})
    return {"centre": code, "paper": json.loads(plain)}
