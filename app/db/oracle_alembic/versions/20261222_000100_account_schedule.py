"""Add the optional per-account usage schedule.

Oracle DDL commits independently of the Alembic version stamp. Verify an
existing column before accepting a restart after interrupted DDL.
"""

from alembic import op
from sqlalchemy import text

from app.db.oracle_baseline import OracleSchemaDriftError

revision = "20261222_000100_account_schedule"
down_revision = "20261101_000100_request_node"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    existing = connection.execute(
        text(
            "SELECT data_type, data_length, char_used, nullable, data_default FROM user_tab_columns "
            "WHERE table_name = 'ACCOUNTS' AND column_name = 'USAGE_SCHEDULE'"
        )
    ).first()
    if existing is None:
        connection.exec_driver_sql("ALTER TABLE accounts ADD (usage_schedule VARCHAR2(2049 BYTE) NULL)")
    elif tuple(existing) != ("VARCHAR2", 2049, "B", "Y", None):
        raise OracleSchemaDriftError("accounts.usage_schedule: incompatible existing column")


def downgrade() -> None:
    op.drop_column("accounts", "usage_schedule")
