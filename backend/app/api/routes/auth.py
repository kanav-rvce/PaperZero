from fastapi import APIRouter, Depends, Request
from app.core.permissions import Principal, authenticate
from app.schemas.schemas import LoginIn
from app.services import authentication

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(body: LoginIn, request: Request):
    return authentication.login(body.username, body.password, request.client.host if request.client else None, body.device or request.headers.get("user-agent"), body.location)


@router.post("/logout")
def logout(p: Principal = Depends(authenticate)):
    authentication.logout(p.user_id, p.session_id)
    return {"ok": True}


@router.get("/me")
def me(p: Principal = Depends(authenticate)):
    return {"id": p.user_id, "username": p.username, "full_name": p.full_name, "roles": p.roles}
