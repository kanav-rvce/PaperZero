import json
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import text
from app.core.config import get_settings
from app.core.security import verify_password, make_token
from app.db.session import system, one, rows, scalar


def login(username: str, password: str, ip: str | None, device: str | None, location: str | None) -> dict:
    username = username.strip().lower()
    result: dict | None = None
    failure: str | None = None
    with system() as c:
        u = one(c, "SELECT id, username, full_name, password_hash, status FROM users WHERE username=:u", u=username)
        if not u:
            c.execute(text("SELECT app_log_event(NULL,'LOGIN_FAILED','user',:u,'WARNING',CAST(:m AS jsonb))"),
                      {"u": username, "m": json.dumps({"reason": "unknown user", "ip": ip, "device": device})})
            failure = "Invalid credentials"
        elif u["status"] != "ACTIVE":
            c.execute(text("SELECT app_log_event(:i,'LOGIN_FAILED','user',:i2,'WARNING',CAST(:m AS jsonb))"),
                      {"i": u["id"], "i2": str(u["id"]), "m": json.dumps({"reason": f"account {u['status']}", "ip": ip})})
            failure = f"Account is {u['status'].lower()}"
        elif not verify_password(password, u["password_hash"]):
            n = scalar(c, "SELECT touch_login(:i,false)", i=u["id"])
            c.execute(text("SELECT app_log_event(:i,'LOGIN_FAILED','user',:i2,'WARNING',CAST(:m AS jsonb))"),
                      {"i": u["id"], "i2": str(u["id"]), "m": json.dumps({"reason": "bad password", "ip": ip, "device": device, "failed_attempts": n})})
            if n and n >= 5:
                c.execute(text("SELECT app_log_event(:i,'ACCOUNT_LOCKED','user',:i2,'ALERT','{}')"), {"i": u["id"], "i2": str(u["id"])})
            failure = "Invalid credentials"
        else:
            scalar(c, "SELECT touch_login(:i,true)", i=u["id"])
            prior = rows(c, "SELECT DISTINCT device_fingerprint FROM authentication_sessions WHERE user_id=:i", i=u["id"])
            new_device = bool(prior) and device not in [p["device_fingerprint"] for p in prior]
            tok, jti, exp = make_token(u["id"])
            c.execute(text("""INSERT INTO authentication_sessions (user_id, jti, ip_address, device_fingerprint, location, expires_at)
                              VALUES (:u,:j,:ip,:d,:l,to_timestamp(:e))"""), {"u": u["id"], "j": jti, "ip": ip, "d": device, "l": location, "e": exp})
            c.execute(text("SELECT app_log_event(:i,'LOGIN','user',:i2,:sev,CAST(:m AS jsonb))"),
                      {"i": u["id"], "i2": str(u["id"]), "sev": "NOTICE" if new_device else "INFO",
                       "m": json.dumps({"ip": ip, "device": device, "location": location, "new_device": new_device})})
            roles = [r["code"] for r in rows(c, "SELECT r.code FROM user_roles ur JOIN roles r ON r.id=ur.role_id WHERE ur.user_id=:u ORDER BY r.code", u=u["id"])]
            result = {"access_token": tok, "token_type": "bearer", "expires_at": exp,
                      "user": {"id": u["id"], "username": u["username"], "full_name": u["full_name"], "roles": roles}}
    if failure:
        raise HTTPException(401, failure)
    return result


def logout(user_id: int, session_id: str):
    with system(user_id) as c:
        c.execute(text("UPDATE authentication_sessions SET revoked_at = clock_timestamp() WHERE id = CAST(:s AS uuid)"), {"s": session_id})
        c.execute(text("SELECT app_log_event(:u,'LOGOUT','user',:u2,'INFO','{}')"), {"u": user_id, "u2": str(user_id)})
