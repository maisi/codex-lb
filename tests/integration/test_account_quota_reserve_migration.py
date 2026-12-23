"""The quota reserve columns are additive: existing accounts stay without a reserve."""

from alembic import command
from sqlalchemy import create_engine, inspect, text

from app.db.migrate import _build_alembic_config, check_schema_drift, run_upgrade

PARENT = "20261222_000000_add_account_usage_schedule"
_COLUMNS = ("quota_reserve_primary_percent", "quota_reserve_secondary_percent")
_SELECT = text(f"SELECT {', '.join(_COLUMNS)} FROM accounts")
_INSERT = (
    "INSERT INTO accounts (id, codex_installation_id, email, plan_type, access_token_encrypted, "
    "refresh_token_encrypted, id_token_encrypted, last_refresh, status) "
    "VALUES (:id, :id, 'fixture@example.invalid', 'plus', x'00', x'00', x'00', '2026-01-01 12:00:00', 'ACTIVE')"
)


def test_quota_reserve_upgrade_keeps_existing_accounts_and_downgrades(tmp_path):
    url = f"sqlite:///{tmp_path / 'quota-reserve.sqlite'}"
    run_upgrade(url, PARENT, bootstrap_legacy=False)
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(text(_INSERT), {"id": "existing"})
        run_upgrade(url, bootstrap_legacy=False)
        columns = {column["name"]: column for column in inspect(engine).get_columns("accounts")}
        assert [(columns[name]["nullable"], columns[name]["default"]) for name in _COLUMNS] == [(True, None)] * 2
        assert check_schema_drift(url) == ()
        with engine.begin() as connection:
            assert connection.execute(_SELECT).all() == [(None, None)]
            connection.execute(text(f"UPDATE accounts SET {_COLUMNS[0]} = 20, {_COLUMNS[1]} = 5"))

        # Replaying over a model-created schema must keep stored reserves.
        command.stamp(_build_alembic_config(url), PARENT)
        run_upgrade(url, bootstrap_legacy=False)
        with engine.connect() as connection:
            assert connection.execute(_SELECT).all() == [(20, 5)]

        command.downgrade(_build_alembic_config(url), PARENT)
        assert not {column["name"] for column in inspect(engine).get_columns("accounts")} & set(_COLUMNS)
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT count(*) FROM accounts")) == 1
    finally:
        engine.dispose()
