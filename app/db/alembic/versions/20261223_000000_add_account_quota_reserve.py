"""Add the optional per-account quota reserve."""

import sqlalchemy as sa
from alembic import op

revision = "20261223_000000_add_account_quota_reserve"
down_revision = "20261222_000000_add_account_usage_schedule"
branch_labels = None
depends_on = None

_COLUMNS = ("quota_reserve_primary_percent", "quota_reserve_secondary_percent")


def _existing_columns() -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns("accounts")}


def upgrade() -> None:
    existing = _existing_columns()
    for name in _COLUMNS:
        if name not in existing:
            op.add_column("accounts", sa.Column(name, sa.Integer(), nullable=True))


def downgrade() -> None:
    existing = _existing_columns()
    for name in reversed(_COLUMNS):
        if name in existing:
            op.drop_column("accounts", name)
