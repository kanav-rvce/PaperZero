"""baseline: apply database/*.sql in dependency order

Revision ID: 0001
Revises:
"""
from pathlib import Path
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

DB = Path(__file__).resolve().parents[3] / "database"
ORDER = ["roles.sql", "schema.sql", "functions.sql", "triggers.sql", "views.sql", "indexes.sql", "seed.sql", "security.sql"]


def upgrade() -> None:
    conn = op.get_bind()
    for f in ORDER:
        conn.exec_driver_sql((DB / f).read_text().replace("%", "%%"))
        conn.exec_driver_sql("RESET ROLE")


def downgrade() -> None:
    conn = op.get_bind()
    conn.exec_driver_sql("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
