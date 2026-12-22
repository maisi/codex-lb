"""Offline Oracle DDL restart safety for the account schedule column."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import String

from app.db.migrate import _build_alembic_config
from app.db.oracle_baseline import OracleSchemaDriftError, load_oracle_baseline
from app.db.oracle_schema import oracle_head_contract


def _revision():
    script = ScriptDirectory.from_config(_build_alembic_config("oracle+oracledb://fixture:fixture@fixture.invalid"))
    assert script.get_heads() == ["20261222_000100_account_schedule"]
    revision = script.get_revision("head")
    assert revision is not None
    assert revision.down_revision == "20261101_000100_request_node"
    return revision.module


def _connection(existing):
    return SimpleNamespace(execute=Mock(return_value=SimpleNamespace(first=lambda: existing)), exec_driver_sql=Mock())


def test_oracle_schedule_revision_fits_the_native_alembic_version_ledger():
    ledger_type = MigrationContext.configure(dialect_name="oracle")._version.c.version_num.type
    assert isinstance(ledger_type, String)
    assert ledger_type.length is not None
    assert len(_revision().revision) <= ledger_type.length


@pytest.mark.parametrize("existing", [None, ("VARCHAR2", 2049, "B", "Y", None)])
def test_oracle_schedule_column_resumes_after_ddl_commit(monkeypatch, existing):
    migration = _revision()
    connection = _connection(existing)
    monkeypatch.setattr(migration.op, "get_bind", lambda: connection)
    migration.upgrade()
    if existing is None:
        connection.exec_driver_sql.assert_called_once_with(
            "ALTER TABLE accounts ADD (usage_schedule VARCHAR2(2049 BYTE) NULL)"
        )
    else:
        connection.exec_driver_sql.assert_not_called()


@pytest.mark.parametrize("existing", [("VARCHAR2", 512, "B", "Y", None), ("VARCHAR2", 2049, "B", "N", None)])
def test_oracle_schedule_migration_rejects_incompatible_existing_column(monkeypatch, existing):
    migration = _revision()
    connection = _connection(existing)
    monkeypatch.setattr(migration.op, "get_bind", lambda: connection)
    with pytest.raises(OracleSchemaDriftError, match="incompatible existing column"):
        migration.upgrade()
    connection.exec_driver_sql.assert_not_called()


def test_oracle_contract_adds_only_the_nullable_schedule_column_to_accounts():
    [parent] = [table for table in load_oracle_baseline().tables if table.name == "accounts"]
    [evolved] = [table for table in oracle_head_contract().tables if table.name == "accounts"]
    assert evolved.columns[:-1] == parent.columns
    column = evolved.columns[-1]
    assert (column.name, column.type_sql, column.nullable, column.default_sql) == (
        "usage_schedule",
        "VARCHAR2(2049 BYTE)",
        True,
        None,
    )
