"""SQLAlchemy engine + transaction helpers.

Every request runs inside ONE transaction on which we execute
    SET LOCAL ROLE <paperzero_*>;  SELECT set_config('paperzero.user_id', <id>, true)
so PostgreSQL GRANTs and Row-Level-Security apply to the acting user, not just the API layer.
"""
from contextlib import contextmanager
from typing import Any, Iterator
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from app.core.config import get_settings

DB_ROLES = {"paperzero_admin", "paperzero_setter", "paperzero_reviewer", "paperzero_auditor",
            "paperzero_release_authority", "paperzero_readonly", "paperzero_owner"}
_engines: dict[str, Engine] = {}


def engine(kind: str = "app") -> Engine:
    if kind not in _engines:
        s = get_settings()
        _engines[kind] = create_engine(s.app_url if kind == "app" else s.owner_url, pool_size=10, max_overflow=20, pool_pre_ping=True)
    return _engines[kind]


def reset_engines() -> None:
    for e in _engines.values():
        e.dispose()
    _engines.clear()


@contextmanager
def tx(user_id: int | None = None, db_role: str = "paperzero_owner", *, kind: str = "app",
       isolation: str | None = None, read_only: bool = False) -> Iterator[Connection]:
    """One transaction as <db_role> acting for <user_id>. Commits on success, rolls back on error."""
    if db_role not in DB_ROLES:
        raise ValueError(f"unknown db role {db_role}")
    eng = engine(kind)
    with eng.connect() as conn:
        if isolation:
            conn = conn.execution_options(isolation_level=isolation)
        with conn.begin():
            if db_role != "paperzero_owner" or kind == "app":
                conn.execute(text(f"SET LOCAL ROLE {db_role}"))
            conn.execute(text("SELECT set_config('paperzero.user_id', :u, true)"), {"u": str(user_id) if user_id else ""})
            if read_only:
                conn.execute(text("SET TRANSACTION READ ONLY"))
            yield conn


def system(user_id: int | None = None, **kw):
    """Trusted internal service context (assembly, AI validators, authentication)."""
    return tx(user_id, "paperzero_owner", **kw)


def rows(conn: Connection, sql: str, **params: Any) -> list[dict]:
    return [dict(r._mapping) for r in conn.execute(text(sql), params)]


def one(conn: Connection, sql: str, **params: Any) -> dict | None:
    r = conn.execute(text(sql), params).first()
    return dict(r._mapping) if r else None


def scalar(conn: Connection, sql: str, **params: Any) -> Any:
    return conn.execute(text(sql), params).scalar()
