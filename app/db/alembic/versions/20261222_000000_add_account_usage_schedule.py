"""Add the optional per-account usage schedule."""

import sqlalchemy as sa
from alembic import op

revision = "20261222_000000_add_account_usage_schedule"
down_revision = "20261101_000000_add_request_processing_node"
branch_labels = None
depends_on = None


def _has_usage_schedule() -> bool:
    return any(column["name"] == "usage_schedule" for column in sa.inspect(op.get_bind()).get_columns("accounts"))


def upgrade() -> None:
    if not _has_usage_schedule():
        op.add_column("accounts", sa.Column("usage_schedule", sa.String(512), nullable=True))


def downgrade() -> None:
    if _has_usage_schedule():
        op.drop_column("accounts", "usage_schedule")
