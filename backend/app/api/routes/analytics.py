from fastapi import APIRouter, Depends
from app.core.permissions import ctx, Ctx
from app.services import analytics_service as an, exposure_service as ex

router = APIRouter(prefix="/api/analytics", tags=["analytics"])
A = ("ADMIN", "EXAM_AUTHORITY", "AUDITOR")


@router.get("/dashboard")
def dashboard(c: Ctx = Depends(ctx(*A))): return an.dashboard(c)


@router.get("/questions")
def questions(c: Ctx = Depends(ctx(*A))): return an.questions_analytics(c)


@router.get("/reviewers")
def reviewers(c: Ctx = Depends(ctx(*A))): return an.reviewers_analytics(c)


@router.get("/exposure")
def exposure(c: Ctx = Depends(ctx(*A))): return ex.analytics(c)


@router.post("/exposure/refresh")
def refresh_exposure(c: Ctx = Depends(ctx("ADMIN", "EXAM_AUTHORITY"))): return ex.refresh_all(c)


@router.get("/database")
def database(c: Ctx = Depends(ctx("ADMIN", "AUDITOR"))): return an.database_stats()


@router.get("/sql-demos")
def demos(c: Ctx = Depends(ctx("ADMIN", "AUDITOR"))): return {"items": [{k: v for k, v in d.items()} for d in an.load_demos()]}


@router.post("/sql-demos/{demo_id}/run")
def run_demo(demo_id: str, c: Ctx = Depends(ctx("ADMIN", "AUDITOR"))): return an.run_demo(demo_id, c.uid)


@router.get("/matview-comparison")
def mvcmp(c: Ctx = Depends(ctx("ADMIN", "AUDITOR"))): return an.matview_vs_live()


@router.post("/matviews/refresh")
def refresh_mv(c: Ctx = Depends(ctx("ADMIN"))):
    from sqlalchemy import text
    return {"refreshed": c.conn.execute(text("SELECT refresh_materialized_views()")).scalar()}
