"""Create / reset the PaperZero database by executing database/*.sql in order.

Usage:  python scripts/db_setup.py [--db paperzero] [--reset]
Connects as a PostgreSQL superuser (env PZ_ADMIN_DSN, default: local socket, current OS user).
"""
import argparse, os, sys
from pathlib import Path
import psycopg

DB_DIR = Path(__file__).resolve().parents[2] / "database"
ORDER = ["roles.sql", "schema.sql", "functions.sql", "triggers.sql", "views.sql", "indexes.sql", "seed.sql", "security.sql"]


def admin_dsn(db: str) -> str:
    base = os.environ.get("PZ_ADMIN_DSN", "")
    return f"{base} dbname={db}".strip() if base else f"dbname={db}"


def setup(db: str = "paperzero", reset: bool = False, verbose: bool = True) -> None:
    with psycopg.connect(admin_dsn("postgres"), autocommit=True) as c:
        exists = c.execute("SELECT 1 FROM pg_database WHERE datname=%s", (db,)).fetchone()
        if exists and reset:
            c.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()", (db,))
            c.execute(f'DROP DATABASE "{db}"'); exists = None
        if not exists:
            c.execute(f'CREATE DATABASE "{db}"')
    with psycopg.connect(admin_dsn(db), autocommit=True) as c:
        has = c.execute("SELECT to_regclass('public.users')").fetchone()[0]
        if has:
            if verbose: print(f"{db}: schema already present (use --reset to rebuild)")
            return
        for f in ORDER:
            sql = (DB_DIR / f).read_text()
            if f == "roles.sql":
                sql = sql.replace("ON DATABASE paperzero", f'ON DATABASE "{db}"')
            c.execute(sql)
            c.execute("RESET ROLE")
            if verbose: print(f"  applied {f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--db", default="paperzero"); ap.add_argument("--reset", action="store_true")
    a = ap.parse_args(); setup(a.db, a.reset)
