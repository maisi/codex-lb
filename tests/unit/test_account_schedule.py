from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from app.db.models import Account, AccountStatus
from app.modules.accounts.schedule import (
    SCHEDULE_DAYS,
    AccountSchedule,
    Reservation,
    account_reservation,
    load_account_schedule,
    serialize_account_schedule,
)
from app.modules.proxy.load_balancer import _build_states

pytestmark = pytest.mark.unit

_VIENNA = ZoneInfo("Europe/Vienna")


def _schedule(**overrides: Any) -> AccountSchedule:
    fields: dict[str, Any] = {
        "timezone": "Europe/Vienna",
        "days": SCHEDULE_DAYS,
        "reserved_from": "08:00",
        "reserved_until": "20:00",
        "five_hour_buffer": True,
    }
    return AccountSchedule(**{**fields, **overrides})


def _at(local: str, zone: ZoneInfo = _VIENNA) -> float:
    return datetime.fromisoformat(local).replace(tzinfo=zone).timestamp()


# 2026-12-21 is a Monday.
@pytest.mark.parametrize(
    ("local", "until"),
    [
        ("2026-12-22T02:59:59", None),
        ("2026-12-22T03:00:00", "2026-12-22T20:00"),
        ("2026-12-22T08:00:00", "2026-12-22T20:00"),
        ("2026-12-22T12:00:00", "2026-12-22T20:00"),
        ("2026-12-22T19:59:59", "2026-12-22T20:00"),
        ("2026-12-22T20:00:00", None),
        ("2026-12-22T23:30:00", None),
    ],
)
def test_day_range_with_buffer(local: str, until: str | None) -> None:
    reservation = _schedule().reservation_at(_at(local))
    assert reservation == (None if until is None else Reservation(until=_at(until)))


def test_without_buffer_the_account_is_usable_up_to_the_start() -> None:
    schedule = _schedule(five_hour_buffer=False)
    assert schedule.reservation_at(_at("2026-12-22T07:59:59")) is None
    assert schedule.reservation_at(_at("2026-12-22T08:00:00")) is not None


def test_timezone_decides_the_boundary() -> None:
    noon_in_vienna = _at("2026-12-22T12:00")
    assert _schedule().reservation_at(noon_in_vienna) is not None
    # 20:00 in Tokyo, so the same reserved hours have just ended there.
    assert _schedule(timezone="Asia/Tokyo").reservation_at(noon_in_vienna) is None


def test_overnight_range_belongs_to_the_day_it_starts() -> None:
    friday_night = _schedule(days=("fri",), reserved_from="22:00", reserved_until="06:00", five_hour_buffer=False)
    assert friday_night.reservation_at(_at("2026-12-25T05:00")) is None
    assert friday_night.reservation_at(_at("2026-12-25T23:00")) == Reservation(until=_at("2026-12-26T06:00"))
    assert friday_night.reservation_at(_at("2026-12-26T05:00")) == Reservation(until=_at("2026-12-26T06:00"))
    assert friday_night.reservation_at(_at("2026-12-26T06:00")) is None
    assert friday_night.reservation_at(_at("2026-12-27T05:00")) is None


def test_buffer_reaches_into_the_previous_day() -> None:
    schedule = _schedule(days=("tue",), reserved_from="02:00", reserved_until="10:00")
    assert schedule.reservation_at(_at("2026-12-21T20:59")) is None
    assert schedule.reservation_at(_at("2026-12-21T21:00")) == Reservation(until=_at("2026-12-22T10:00"))


def test_adjacent_ranges_are_reported_as_one_reservation() -> None:
    # 24 hours on Friday and Saturday; the pool gets the account back on Sunday.
    schedule = _schedule(days=("fri", "sat"), reserved_from="00:00", reserved_until="00:00", five_hour_buffer=False)
    assert schedule.reservation_at(_at("2026-12-25T12:00")) == Reservation(until=_at("2026-12-27T00:00"))


@pytest.mark.parametrize(
    ("reserved_from", "reserved_until", "five_hour_buffer"),
    [("00:00", "00:00", False), ("08:00", "04:00", True)],
)
def test_schedule_without_a_gap_has_no_end(reserved_from: str, reserved_until: str, five_hour_buffer: bool) -> None:
    schedule = _schedule(reserved_from=reserved_from, reserved_until=reserved_until, five_hour_buffer=five_hour_buffer)
    assert schedule.reservation_at(_at("2026-12-22T12:00")) == Reservation(until=None)


def test_one_free_day_a_week_still_has_an_end() -> None:
    schedule = _schedule(
        days=("mon", "tue", "wed", "thu", "fri", "sat"),
        reserved_from="00:00",
        reserved_until="00:00",
        five_hour_buffer=False,
    )
    assert schedule.reservation_at(_at("2026-12-21T00:00")) == Reservation(until=_at("2026-12-27T00:00"))


@pytest.mark.parametrize("day", ["2026-03-29", "2026-10-25"])
def test_clock_change_keeps_local_start_and_five_real_hours(day: str) -> None:
    start = _at(f"{day}T05:00")
    schedule = _schedule(reserved_from="05:00")
    assert _schedule(reserved_from="05:00", five_hour_buffer=False).reservation_at(start - 1) is None
    assert schedule.reservation_at(start - 5 * 3600 - 1) is None
    assert schedule.reservation_at(start - 5 * 3600) == Reservation(until=_at(f"{day}T20:00"))


def test_storage_round_trip() -> None:
    schedule = _schedule(days=("mon", "fri"))
    raw = serialize_account_schedule(schedule)
    assert load_account_schedule(raw) == schedule
    longest = _schedule(timezone="America/Argentina/Buenos_Aires")
    assert len(serialize_account_schedule(longest)) <= 512


@pytest.mark.parametrize(
    "overrides",
    [
        {"timezone": "Mars/Olympus"},
        {"timezone": ""},
        {"timezone": "../etc/passwd"},
        {"days": ()},
        {"days": ("mon", "mon")},
        {"days": ("monday",)},
        {"reserved_from": "8:00"},
        {"reserved_until": "24:00"},
        {"reserved_until": "20:00\n"},
    ],
)
def test_invalid_schedules_are_rejected(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        _schedule(**overrides)


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "not json",
        "[]",
        "{}",
        '{"days":null}',
        '{"days":["mon"],"unknown":1}',
        '{"timezone":1,"days":["mon"],"reserved_from":"08:00","reserved_until":"20:00","five_hour_buffer":true}',
        '{"timezone":"UTC","days":["mon"],"reserved_from":8,"reserved_until":"20:00","five_hour_buffer":true}',
    ],
)
def test_unreadable_schedule_keeps_the_account_reserved(raw: str) -> None:
    assert account_reservation(raw, _at("2026-12-22T22:00")) == Reservation(until=None)


def test_account_without_a_schedule_is_never_reserved() -> None:
    assert account_reservation(None, _at("2026-12-22T12:00")) is None


def test_selection_follows_the_clock_even_when_the_account_snapshot_is_cached() -> None:
    account = Account(
        id="acc-scheduled",
        email="scheduled@example.com",
        plan_type="plus",
        status=AccountStatus.ACTIVE,
        usage_schedule=serialize_account_schedule(_schedule()),
    )

    def selectable(local: str) -> bool:
        states, account_map = _build_states(
            accounts=[account],
            latest_primary={},
            latest_secondary={},
            latest_monthly={},
            runtime={},
            now=_at(local),
        )
        assert [state.account_id for state in states] == list(account_map)
        return bool(states)

    assert selectable("2026-12-22T02:59:59")
    assert not selectable("2026-12-22T03:00:00")
    assert not selectable("2026-12-22T19:59:59")
    assert selectable("2026-12-22T20:00:00")
