from dataclasses import dataclass, field
from typing import Iterator
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.engine import Connection
import jwt as pyjwt
from app.core.security import decode_token
from app.db.session import tx, rows, one

# API role -> PostgreSQL role (the database enforces the same boundary again).
ROLE_TO_DB = {"ADMIN": "paperzero_admin", "EXAM_AUTHORITY": "paperzero_admin", "SETTER": "paperzero_setter",
              "REVIEWER": "paperzero_reviewer", "AUDITOR": "paperzero_auditor", "RELEASE_AUTHORITY": "paperzero_release_authority"}
bearer = HTTPBearer(auto_error=False)


@dataclass
class Principal:
    user_id: int
    username: str
    full_name: str
    roles: list[str]
    session_id: str
    ip: str | None = None


@dataclass
class Ctx:
    principal: Principal
    conn: Connection
    db_role: str
    extra: dict = field(default_factory=dict)

    @property
    def uid(self) -> int:
        return self.principal.user_id


def authenticate(request: Request, cred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Principal:
    if not cred:
        raise HTTPException(401, "Not authenticated")
    try:
        claims = decode_token(cred.credentials)
    except pyjwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired token")
    with tx(None, "paperzero_owner") as c:
        s = one(c, """SELECT s.id::text AS sid, u.id, u.username, u.full_name, u.status
                      FROM authentication_sessions s JOIN users u ON u.id = s.user_id
                      WHERE s.jti = :j AND s.revoked_at IS NULL AND s.expires_at > clock_timestamp()""", j=claims["jti"])
        if not s or s["status"] != "ACTIVE":
            raise HTTPException(401, "Session revoked or account inactive")
        roles = [r["code"] for r in rows(c, "SELECT r.code FROM user_roles ur JOIN roles r ON r.id = ur.role_id WHERE ur.user_id=:u", u=s["id"])]
    return Principal(s["id"], s["username"], s["full_name"], roles, s["sid"], request.client.host if request.client else None)


def ctx(*allowed: str, read_only: bool = False):
    """FastAPI dependency factory: authorise by role, then open a DB transaction as the matching PostgreSQL role."""
    allowed_set = set(allowed)

    def dep(request: Request, p: Principal = Depends(authenticate)) -> Iterator[Ctx]:
        match = [r for r in allowed if r in p.roles] if allowed else p.roles[:1]
        wanted = request.headers.get("x-acting-role")        # multi-role users choose the capacity they act in (audited via DB role)
        if wanted and wanted in match:
            match = [wanted]
        if allowed_set and not match:
            with tx(p.user_id, "paperzero_owner") as c:
                c.execute(text("SELECT app_log_event(:u,'PERMISSION_DENIED','api',:r,'WARNING', CAST(:m AS jsonb))"),
                          {"u": p.user_id, "r": "route", "m": '{"required":' + str(list(allowed_set)).replace("'", '"') + '}'})
            raise HTTPException(403, f"Requires one of: {', '.join(sorted(allowed_set))}")
        role = ROLE_TO_DB[match[0]]
        with tx(p.user_id, role, read_only=read_only) as conn:
            yield Ctx(p, conn, role)
    return dep
