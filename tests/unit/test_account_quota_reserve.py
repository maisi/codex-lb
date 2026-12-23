from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from app.db.models import Account, AccountStatus, UsageHistory
from app.modules.accounts.schedule import Reservation
from app.modules.proxy.load_balancer import _build_states
from app.modules.proxy.quota_reserve import quota_reservation, quota_reservations

pytestmark = pytest.mark.unit

_NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc).timestamp()
_FIVE_HOUR_RESET = int(_NOW) + 2 * 3600
_LONG_RESET = int(_NOW) + 72 * 3600
_WINDOW_MINUTES = {"primary": 300, "secondary": 10_080, "monthly": 43_200}


def _account(*, plan: str = "plus", primary: int | None = None, secondary: int | None = None) -> Account:
    return Account(
        id="acc-reserve",
        email="reserve@example.com",
        plan_type=plan,
        status=AccountStatus.ACTIVE,
        quota_reserve_primary_percent=primary,
        quota_reserve_secondary_percent=secondary,
    )


def _usage(
    window: str, used: float, *, reset_at: int | None, minutes: int | None = None, age: float = 0
) -> UsageHistory:
    recorded_at = datetime.fromtimestamp(_NOW, timezone.utc).replace(tzinfo=None) - timedelta(seconds=age)
    return UsageHistory(
        account_id="acc-reserve",
        window=window,
        used_percent=used,
        reset_at=reset_at,
        window_minutes=minutes or _WINDOW_MINUTES[window],
        recorded_at=recorded_at,
    )


def _hold(account: Account, **entries: Any) -> Reservation | None:
    rows: dict[str, Any] = {"primary_entry": None, "secondary_entry": None, "monthly_entry": None, "now": _NOW}
    return quota_reservation(account, **{**rows, **entries})


@pytest.mark.parametrize(
    ("used", "held"),
    [(0.0, False), (79.0, False), (79.99, False), (80.0, True), (80.01, True), (100.0, True)],
)
@pytest.mark.parametrize(
    ("window", "account", "reset_at"),
    [("primary", _account(primary=20), _FIVE_HOUR_RESET), ("secondary", _account(secondary=20), _LONG_RESET)],
)
def test_account_is_held_once_only_the_reserve_is_left(
    window: str, account: Account, reset_at: int, used: float, held: bool
) -> None:
    hold = _hold(account, **{f"{window}_entry": _usage(window, used, reset_at=reset_at)})
    assert hold == (Reservation(until=reset_at) if held else None)


def test_each_window_only_answers_to_its_own_reserve() -> None:
    rows = {
        "primary_entry": _usage("primary", 95.0, reset_at=_FIVE_HOUR_RESET),
        "secondary_entry": _usage("secondary", 50.0, reset_at=_LONG_RESET),
    }
    assert _hold(_account(), **rows) is None
    assert _hold(_account(secondary=20), **rows) is None
    assert _hold(_account(primary=5, secondary=20), **rows) == Reservation(until=_FIVE_HOUR_RESET)
    # The account returns only when every reached window has reset.
    assert _hold(_account(primary=5, secondary=50), **rows) == Reservation(until=_LONG_RESET)


def test_hold_ends_with_the_window_and_not_with_the_age_of_the_report() -> None:
    account = _account(secondary=20)
    old = _usage("secondary", 85.0, reset_at=_LONG_RESET, age=48 * 3600)
    assert _hold(account, secondary_entry=old) == Reservation(until=_LONG_RESET)
    assert _hold(account, secondary_entry=old, now=_LONG_RESET - 1) == Reservation(until=_LONG_RESET)
    assert _hold(account, secondary_entry=old, now=_LONG_RESET) is None


def test_unknown_reset_means_no_known_end() -> None:
    account = _account(primary=20, secondary=20)
    unknown = _usage("primary", 90.0, reset_at=None)
    assert _hold(account, primary_entry=unknown) == Reservation(until=None)
    weekly = _usage("secondary", 90.0, reset_at=_LONG_RESET)
    assert _hold(account, primary_entry=unknown, secondary_entry=weekly) == Reservation(until=None)


def test_unreported_usage_holds_nothing() -> None:
    assert _hold(_account(primary=99, secondary=99)) is None


def test_weekly_usage_in_the_primary_slot_counts_as_weekly() -> None:
    weekly = _usage("primary", 85.0, reset_at=_LONG_RESET, minutes=10_080)
    assert _hold(_account(primary=20), primary_entry=weekly) is None
    assert _hold(_account(secondary=20), primary_entry=weekly) == Reservation(until=_LONG_RESET)

    superseded = _usage("primary", 85.0, reset_at=_LONG_RESET, minutes=10_080, age=3600)
    current = _usage("secondary", 10.0, reset_at=_LONG_RESET)
    assert _hold(_account(primary=20, secondary=20), primary_entry=superseded, secondary_entry=current) is None


def test_long_window_reserve_covers_the_monthly_quota_of_monthly_plans() -> None:
    monthly = _usage("monthly", 85.0, reset_at=_LONG_RESET)
    assert _hold(_account(plan="free", secondary=20), monthly_entry=monthly) == Reservation(until=_LONG_RESET)
    # A row left over from a former plan does not describe the current quota.
    assert _hold(_account(plan="plus", secondary=20), monthly_entry=monthly) is None
    # Such plans have no five-hour quota that could be reserved.
    primary = _usage("primary", 85.0, reset_at=_FIVE_HOUR_RESET)
    assert _hold(_account(plan="free", primary=20), primary_entry=primary) is None


def test_selection_releases_the_account_even_when_its_inputs_are_cached() -> None:
    account = _account(primary=20)
    primary = {account.id: _usage("primary", 90.0, reset_at=_FIVE_HOUR_RESET)}
    holds = quota_reservations([account], latest_primary=primary, latest_secondary={}, latest_monthly={}, now=_NOW)

    def selectable(now: float) -> bool:
        states, account_map = _build_states(
            accounts=[account],
            latest_primary=primary,
            latest_secondary={},
            latest_monthly={},
            quota_reservations=holds,
            runtime={},
            now=now,
        )
        assert [state.account_id for state in states] == list(account_map)
        return bool(states)

    assert not selectable(_NOW)
    assert not selectable(_FIVE_HOUR_RESET - 1)
    assert selectable(_FIVE_HOUR_RESET)
