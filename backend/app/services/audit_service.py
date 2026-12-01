import hashlib
from fastapi import HTTPException
from sqlalchemy import text
from app.core.permissions import Ctx
from app.db.session import rows, one, scalar


def events(ctx: Ctx, user_id=None, event_type=None, entity_type=None, entity_id=None, severity=None, date_from=None, date_to=None,
           search=None, limit=50, offset=0):
    w, p = ["true"], {}
    for k, v, c in [("u", user_id, "a.user_id = :u"), ("et", event_type, "a.event_type = :et"), ("ent", entity_type, "a.entity_type = :ent"),
                    ("eid", entity_id, "a.entity_id = :eid"), ("sev", severity, "a.severity = :sev"),
                    ("df", date_from, "a.created_at >= CAST(:df AS timestamptz)"), ("dt", date_to, "a.created_at < CAST(:dt AS timestamptz)")]:
        if v not in (None, ""):
            w.append(c); p[k] = v
    if search:
        w.append("(a.event_type ILIKE :s OR a.metadata::text ILIKE :s OR u.full_name ILIKE :s)"); p["s"] = f"%{search}%"
    W = " AND ".join(w)
    total = scalar(ctx.conn, f"SELECT count(*) FROM audit_logs a LEFT JOIN users u ON u.id = a.user_id WHERE {W}", **p)
    items = rows(ctx.conn, f"""SELECT a.id, a.event_uuid, a.created_at, a.event_type, a.severity, a.entity_type, a.entity_id, a.user_id,
                               u.full_name AS user_name, a.prev_hash, a.event_hash, a.metadata
                               FROM audit_logs a LEFT JOIN users u ON u.id = a.user_id WHERE {W} ORDER BY a.id DESC LIMIT :l OFFSET :o""",
                 l=limit, o=offset, **p)
    return {"items": items, "total": total}


def verify_chain(ctx: Ctx) -> dict:
    r = one(ctx.conn, "SELECT * FROM verify_audit_chain()")
    ctx.conn.execute(text("SELECT app_log_event(:u,'AUDIT_VERIFIED','audit_logs',NULL,:s,CAST(:m AS jsonb))"),
                     {"u": ctx.uid, "s": "INFO" if r["ok"] else "CRITICAL", "m": '{"ok": %s}' % str(r["ok"]).lower()})
    return r


def verify_ledger(ctx: Ctx) -> dict:
    blocks = rows(ctx.conn, "SELECT * FROM verify_ledger()")
    ok = all(b["ok"] for b in blocks)
    ctx.conn.execute(text("SELECT app_log_event(:u,'LEDGER_VERIFIED','ledger',NULL,:s,'{}')"), {"u": ctx.uid, "s": "INFO" if ok else "CRITICAL"})
    return {"ok": ok, "blocks": blocks}


def merkle_roots(ctx: Ctx):
    return rows(ctx.conn, """SELECT m.id, m.first_audit_id, m.last_audit_id, m.leaf_count, m.root_hash, m.algorithm, m.created_at,
                             b.block_no, b.block_hash, b.prev_block_hash FROM merkle_roots m LEFT JOIN ledger_blocks b ON b.merkle_root_id = m.id
                             ORDER BY m.id DESC""")


def _h(a: bytes, b: bytes) -> bytes:
    return hashlib.sha256(a + b).digest()


def merkle_proof(ctx: Ctx, event_id: int) -> dict:
    blk = one(ctx.conn, "SELECT * FROM merkle_roots WHERE :e BETWEEN first_audit_id AND last_audit_id", e=event_id)
    if not blk:
        raise HTTPException(404, "Event is not yet sealed into a ledger block")
    leaves = [bytes.fromhex(r["event_hash"]) for r in rows(ctx.conn, "SELECT event_hash FROM audit_logs WHERE id BETWEEN :a AND :b ORDER BY id", a=blk["first_audit_id"], b=blk["last_audit_id"])]
    ids = [r["id"] for r in rows(ctx.conn, "SELECT id FROM audit_logs WHERE id BETWEEN :a AND :b ORDER BY id", a=blk["first_audit_id"], b=blk["last_audit_id"])]
    idx = ids.index(event_id)
    level, path = leaves, []
    while len(level) > 1:
        sib = idx ^ 1
        sibling = level[sib] if sib < len(level) else level[idx]
        path.append({"hash": sibling.hex(), "position": "right" if idx % 2 == 0 else "left"})
        level = [_h(level[i], level[i + 1] if i + 1 < len(level) else level[i]) for i in range(0, len(level), 2)]
        idx //= 2
    return {"event_id": event_id, "leaf": leaves[ids.index(event_id)].hex(), "path": path, "root": level[0].hex(),
            "recorded_root": blk["root_hash"], "verified": level[0].hex() == blk["root_hash"]}


def seal(ctx: Ctx):
    return {"block_no": scalar(ctx.conn, "SELECT seal_ledger_block()")}
