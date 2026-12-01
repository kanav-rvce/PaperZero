"""Apply the per-account demo passwords to an existing database without reseeding (keeps all data).

Usage (from backend/):  python scripts/set_demo_passwords.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text
from app.core.demo_accounts import DEMO_PASSWORDS
from app.core.security import hash_password
from app.db.session import tx

if __name__ == "__main__":
    n = 0
    with tx(kind="owner") as c:
        for username, pw in DEMO_PASSWORDS.items():
            n += c.execute(text("UPDATE users SET password_hash = :h, failed_attempts = CASE WHEN status = 'ACTIVE' THEN 0 ELSE failed_attempts END "
                                "WHERE username = :u"), {"h": hash_password(pw), "u": username}).rowcount
        c.execute(text("SELECT log_audit_event(NULL,'DEMO_PASSWORDS_ROTATED','user','demo','NOTICE',CAST('{}' AS jsonb))"))
    print(f"updated {n} demo accounts")
