"""Add the optional per-account quota reserve.

Oracle DDL commits independently of the Alembic version stamp. Verify existing
columns before accepting a restart after interrupted DDL.
"""

from alembic import op
from sqlalchemy import text

from app.db.oracle_baseline import OracleSchemaDriftError

revision = "20261223_000100_quota_reserve"
down_revision = "20261222_000100_account_schedule"
branch_labels = None
depends_on = None

_COLUMNS = ("quota_reserve_primary_percent", "quota_reserve_secondary_percent")


def upgrade() -> None:
    connection = op.get_bind()
    for name in _COLUMNS:
        existing = connection.execute(
            text(
                "SELECT data_type, data_precision, data_scale, nullable, data_default FROM user_tab_columns "
                "WHERE table_name = 'ACCOUNTS' AND column_name = :name"
            ),
            {"name": name.upper()},
        ).first()
        if existing is None:
            connection.exec_driver_sql(f"ALTER TABLE accounts ADD ({name} INTEGER NULL)")
        elif tuple(existing) != ("NUMBER", None, 0, "Y", None):
            raise OracleSchemaDriftError(f"accounts.{name}: incompatible existing column")


def downgrade() -> None:
    for name in reversed(_COLUMNS):
        op.drop_column("accounts", name)
