from fastapi import APIRouter, Depends, HTTPException
from app.core.permissions import ctx, Ctx
from app.core.security import hash_password, generate_identity
from app.db.session import rows, one, scalar, system
from app.schemas.schemas import UserCreate, UserPatch

router = APIRouter(prefix="/api/users", tags=["users"])
_SEL = """SELECT u.id, u.username, u.email, u.full_name, i.code AS institution, u.institution_id, u.status, u.failed_attempts, u.last_login_at,
          u.created_at, u.row_version, array_agg(r.code ORDER BY r.code) AS roles FROM users u JOIN institutions i ON i.id = u.institution_id
          LEFT JOIN user_roles ur ON ur.user_id = u.id LEFT JOIN roles r ON r.id = ur.role_id"""


@router.get("")
def list_users(role: str | None = None, search: str | None = None, limit: int = 50, offset: int = 0, c: Ctx = Depends(ctx("ADMIN", "AUDITOR"))):
    w, p = ["true"], {}
    if search: w.append("(u.full_name ILIKE :s OR u.username ILIKE :s)"); p["s"] = f"%{search}%"
    having = "HAVING :role = ANY(array_agg(r.code))" if role else ""
    if role: p["role"] = role
    items = rows(c.conn, f"{_SEL} WHERE {' AND '.join(w)} GROUP BY u.id, i.code {having} ORDER BY u.id LIMIT :l OFFSET :o", l=min(limit, 200), o=offset, **p)
    return {"items": items, "total": scalar(c.conn, "SELECT count(*) FROM users")}


@router.post("", status_code=201)
def create_user(body: UserCreate, c: Ctx = Depends(ctx("ADMIN"))):
    uid_hint = scalar(c.conn, "SELECT coalesce(max(id),0)+1 FROM users")
    pub, fp = generate_identity(uid_hint)  # key file is renamed to the real id below
    new_id = scalar(c.conn, "SELECT create_user(:u,:e,:n,:h,:i,CAST(:r AS text[]),:pk,:fp,:a)", u=body.username, e=body.email, n=body.full_name,
                    h=hash_password(body.password), i=body.institution_id, r=body.roles, pk=pub, fp=fp, a=c.uid)
    if new_id != uid_hint:
        from app.core.security import _keydir
        (_keydir() / f"{uid_hint}.pem").rename(_keydir() / f"{new_id}.pem")
    return {"id": new_id}


@router.get("/{user_id}")
def get_user(user_id: int, c: Ctx = Depends(ctx("ADMIN", "AUDITOR"))):
    r = one(c.conn, f"{_SEL} WHERE u.id = :i GROUP BY u.id, i.code", i=user_id)
    if not r: raise HTTPException(404, "User not found")
    return r


@router.patch("/{user_id}")
def patch_user(user_id: int, body: UserPatch, c: Ctx = Depends(ctx("ADMIN"))):
    v = scalar(c.conn, "SELECT update_user(:i,:a,:n,:s,:v)", i=user_id, a=c.uid, n=body.full_name, s=body.status, v=body.expected_row_version)
    return {"row_version": v}
