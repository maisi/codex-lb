"""The account schedule column is additive: existing accounts stay unscheduled."""

from alembic import command
from sqlalchemy import create_engine, inspect, text

from app.db.migrate import _build_alembic_config, check_schema_drift, run_upgrade

PARENT = "20261101_000000_add_request_processing_node"
_INSERT = (
    "INSERT INTO accounts (id, codex_installation_id, email, plan_type, access_token_encrypted, "
    "refresh_token_encrypted, id_token_encrypted, last_refresh, status) "
    "VALUES (:id, :id, 'fixture@example.invalid', 'plus', x'00', x'00', x'00', '2026-01-01 12:00:00', 'ACTIVE')"
)


def test_account_schedule_upgrade_keeps_existing_accounts_and_downgrades(tmp_path):
    url = f"sqlite:///{tmp_path / 'account-schedule.sqlite'}"
    run_upgrade(url, PARENT, bootstrap_legacy=False)
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(text(_INSERT), {"id": "existing"})
        run_upgrade(url, bootstrap_legacy=False)
        [column] = [c for c in inspect(engine).get_columns("accounts") if c["name"] == "usage_schedule"]
        assert (column["nullable"], column["default"]) == (True, None)
        assert check_schema_drift(url) == ()
        with engine.begin() as connection:
            assert connection.scalar(text("SELECT usage_schedule FROM accounts")) is None
            connection.execute(text("UPDATE accounts SET usage_schedule = '{}'"))

        # Replaying over a model-created schema must keep stored schedules.
        command.stamp(_build_alembic_config(url), PARENT)
        run_upgrade(url, bootstrap_legacy=False)
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT usage_schedule FROM accounts")) == "{}"

        command.downgrade(_build_alembic_config(url), PARENT)
        assert "usage_schedule" not in {c["name"] for c in inspect(engine).get_columns("accounts")}
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT count(*) FROM accounts")) == 1
    finally:
        engine.dispose()
