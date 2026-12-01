"""Alembic environment. PaperZero is DATABASE-FIRST: the authoritative DDL (tables, functions, triggers, RLS, views)
lives in ../database/*.sql, so migrations execute those files rather than autogenerating from ORM models.
Run as a PostgreSQL superuser:  PZ_MIGRATE_URL=postgresql+psycopg:///paperzero alembic upgrade head"""
import os
from alembic import context
from sqlalchemy import create_engine

url = os.environ.get("PZ_MIGRATE_URL", "postgresql+psycopg:///paperzero")


def run_migrations_online():
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        connection.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS migrations")      # keeps alembic_version out of the owner-managed public schema
        context.configure(connection=connection, target_metadata=None, version_table_schema="migrations")
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
