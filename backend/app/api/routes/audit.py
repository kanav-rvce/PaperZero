from fastapi import APIRouter, Depends, Query
from app.core.permissions import ctx, Ctx
from app.services import audit_service as au

router = APIRouter(prefix="/api/audit", tags=["audit"])
A = ("AUDITOR", "ADMIN")


@router.get("/events")
def events(user_id: int | None = None, event_type: str | None = None, entity_type: str | None = None, entity_id: str | None = None,
           severity: str | None = None, date_from: str | None = None, date_to: str | None = None, search: str | None = Query(None, max_length=80),
           limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), c: Ctx = Depends(ctx(*A))):
    return au.events(c, user_id, event_type, entity_type, entity_id, severity, date_from, date_to, search, limit, offset)


@router.get("/verify")
def verify(c: Ctx = Depends(ctx(*A))):
    return au.verify_chain(c)


@router.get("/merkle-roots")
def roots(c: Ctx = Depends(ctx(*A))):
    return {"items": au.merkle_roots(c)}


@router.get("/events/{event_id}/proof")
def proof(event_id: int, c: Ctx = Depends(ctx(*A))):
    return au.merkle_proof(c, event_id)


@router.post("/seal")
def seal(c: Ctx = Depends(ctx(*A))):
    return au.seal(c)
