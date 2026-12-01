from fastapi import APIRouter, Depends
from app.core.permissions import ctx, Ctx
from app.schemas.schemas import AuthorizeIn
from app.services import authorization_service as az

router = APIRouter(prefix="/api/releases", tags=["releases"])


@router.post("/{eid}/authorize")
def authorize(eid: int, body: AuthorizeIn, c: Ctx = Depends(ctx("RELEASE_AUTHORITY"))):
    return az.authorize(c, eid, body.decision, body.palm_proof)


@router.get("/{eid}/status")
def status(eid: int, c: Ctx = Depends(ctx("RELEASE_AUTHORITY", "ADMIN", "EXAM_AUTHORITY", "AUDITOR"))):
    return az.status(c, eid)


@router.post("/{eid}/execute")
def execute(eid: int, c: Ctx = Depends(ctx("RELEASE_AUTHORITY", "ADMIN"))):
    return az.execute(c, eid)


@router.get("/{eid}/paper")
def paper(eid: int, c: Ctx = Depends(ctx("RELEASE_AUTHORITY"))):
    return az.released_paper(c, eid)
