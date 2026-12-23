"""Offline Oracle DDL restart safety for the account quota reserve columns."""

from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import String

from app.db.migrate import _build_alembic_config
from app.db.oracle_baseline import OracleSchemaDriftError, load_oracle_baseline
from app.db.oracle_schema import oracle_head_contract

_PRIMARY_DDL = "ALTER TABLE accounts ADD (quota_reserve_primary_percent INTEGER NULL)"
_SECONDARY_DDL = "ALTER TABLE accounts ADD (quota_reserve_secondary_percent INTEGER NULL)"
_INTEGER = ("NUMBER", None, 0, "Y", None)


def _revision():
    script = ScriptDirectory.from_config(_build_alembic_config("oracle+oracledb://fixture:fixture@fixture.invalid"))
    assert script.get_heads() == ["20261223_000100_quota_reserve"]
    revision = script.get_revision("head")
    assert revision is not None
    assert revision.down_revision == "20261222_000100_account_schedule"
    return revision.module


def _connection(*existing):
    rows = [SimpleNamespace(first=lambda row=row: row) for row in existing]
    return SimpleNamespace(execute=Mock(side_effect=rows), exec_driver_sql=Mock())


def test_oracle_quota_reserve_revision_fits_the_native_alembic_version_ledger():
    ledger_type = MigrationContext.configure(dialect_name="oracle")._version.c.version_num.type
    assert isinstance(ledger_type, String)
    assert ledger_type.length is not None
    assert len(_revision().revision) <= ledger_type.length


@pytest.mark.parametrize(
    ("existing", "statements"),
    [
        ((None, None), [_PRIMARY_DDL, _SECONDARY_DDL]),
        # Each ALTER commits on its own, so a restart can find only the first column.
        ((_INTEGER, None), [_SECONDARY_DDL]),
        ((_INTEGER, _INTEGER), []),
    ],
)
def test_oracle_quota_reserve_columns_resume_after_ddl_commit(monkeypatch, existing, statements):
    migration = _revision()
    connection = _connection(*existing)
    monkeypatch.setattr(migration.op, "get_bind", lambda: connection)
    migration.upgrade()
    assert connection.exec_driver_sql.call_args_list == [call(statement) for statement in statements]


@pytest.mark.parametrize(
    "existing",
    [("VARCHAR2", None, None, "Y", None), ("NUMBER", 3, 0, "Y", None), ("NUMBER", None, 0, "N", None)],
)
def test_oracle_quota_reserve_migration_rejects_incompatible_existing_column(monkeypatch, existing):
    migration = _revision()
    connection = _connection(existing)
    monkeypatch.setattr(migration.op, "get_bind", lambda: connection)
    with pytest.raises(OracleSchemaDriftError, match="incompatible existing column"):
        migration.upgrade()
    connection.exec_driver_sql.assert_not_called()


def test_oracle_contract_ends_accounts_with_the_nullable_reserve_columns():
    [parent] = [table for table in load_oracle_baseline().tables if table.name == "accounts"]
    [evolved] = [table for table in oracle_head_contract().tables if table.name == "accounts"]
    assert evolved.columns[: len(parent.columns)] == parent.columns
    assert [
        (column.name, column.type_sql, column.nullable, column.default_sql)
        for column in evolved.columns[len(parent.columns) :]
        if column.name != "usage_schedule"
    ] == [
        ("quota_reserve_primary_percent", "INTEGER", True, None),
        ("quota_reserve_secondary_percent", "INTEGER", True, None),
    ]
