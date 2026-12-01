from fastapi import APIRouter, Depends
from app.core.permissions import ctx, Ctx
from app.schemas.schemas import AlertPatch, LeakReport
from app.services import security_service as ss, audit_service, randomization_service as rz

router = APIRouter(prefix="/api/security", tags=["security"])
SEC = ("AUDITOR", "ADMIN")


@router.get("/alerts")
def alerts(status: str | None = None, severity: str | None = None, alert_type: str | None = None, limit: int = 50, offset: int = 0, c: Ctx = Depends(ctx(*SEC))):
    return ss.alerts(c, status, severity, alert_type, min(limit, 200), offset)


@router.patch("/alerts/{alert_id}")
def patch_alert(alert_id: int, body: AlertPatch, c: Ctx = Depends(ctx(*SEC))):
    ss.set_alert_status(c, alert_id, body.status); return {"ok": True}


@router.get("/access-logs")
def access_logs(user_id: int | None = None, question_id: int | None = None, in_scope: bool | None = None, limit: int = 50, offset: int = 0, c: Ctx = Depends(ctx(*SEC))):
    return ss.access_logs(c, user_id, in_scope, question_id, min(limit, 200), offset)


@router.get("/insider-risk")
def insider(persist: bool = False, c: Ctx = Depends(ctx(*SEC))):
    return ss.insider_risk(c, persist)


@router.post("/verify-ledger")
def verify_ledger(c: Ctx = Depends(ctx(*SEC))):
    return {"chain": audit_service.verify_chain(c), "ledger": audit_service.verify_ledger(c)}


@router.post("/canary/report")
def canary(body: LeakReport, c: Ctx = Depends(ctx(*SEC))):
    return ss.report_leak(c, body.token, body.context)


@router.get("/randomization/{rid}/verify")
def verify_rand(rid: int, c: Ctx = Depends(ctx("AUDITOR"))):
    return rz.verify_record(rid)


@router.get("/randomization")
def list_rand(limit: int = 30, c: Ctx = Depends(ctx(*SEC))):
    from app.db.session import rows
    return {"items": rows(c.conn, """SELECT id, purpose, entity_type, entity_id, method, combined_seed_hash, result, created_at FROM randomization_records ORDER BY id DESC LIMIT :l""", l=min(limit, 100))}
