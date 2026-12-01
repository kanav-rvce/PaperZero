import logging
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, IntegrityError
from app.core.config import get_settings
from app.api.routes import auth, users, questions, reviews, examinations, security, audit, releases, analytics

log = logging.getLogger("paperzero")
app = FastAPI(title="PaperZero API", version="1.0.0",
              description="Zero-trust examination paper generation & secure controlled release. PostgreSQL is the source of truth.")
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins.split(","), allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
for r in (auth, users, questions, reviews, examinations, security, audit, releases, analytics):
    app.include_router(r.router)


def _clean(msg: str) -> str:
    return msg.replace("PZ: ", "").split("\nCONTEXT")[0].strip()


@app.exception_handler(DBAPIError)
async def db_error(_: Request, exc: DBAPIError):
    o = exc.orig
    state = getattr(o, "sqlstate", None) or getattr(getattr(o, "diag", None), "sqlstate", None)
    msg = _clean(getattr(getattr(o, "diag", None), "message_primary", None) or str(o))
    code = {"P0001": 409, "42501": 403, "23505": 409, "23503": 409, "23514": 422, "23502": 422, "22P02": 422, "40001": 409, "40P01": 409, "57014": 408}.get(state or "", 500)
    if code == 500:
        log.exception("database error")
        msg = "Database error"
    elif state == "23503":
        msg = f"Referential integrity violation: {msg}"
    elif state == "23505":
        msg = f"Duplicate rejected by database constraint: {msg}"
    return JSONResponse({"detail": msg, "sqlstate": state}, status_code=code)


@app.get("/api/health")
def health():
    from app.db.session import system, scalar
    with system() as c:
        return {"status": "ok", "database": scalar(c, "SELECT current_database()"), "time": str(scalar(c, "SELECT now()"))}
