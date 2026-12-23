"""Reserved hours: when an operator keeps one of their accounts out of the pool.

Everything here is a pure function of the stored schedule and a clock reading.
The reserved state is never persisted, so there is no job that has to flip an
account back, and a manual pause is never confused with a schedule.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from datetime import datetime, time, timedelta
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

logger = logging.getLogger(__name__)

SCHEDULE_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
FIVE_HOUR_BUFFER_SECONDS = 5 * 60 * 60

_HHMM = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")
_WEEK_SECONDS = 7 * 24 * 60 * 60


@dataclass(frozen=True, slots=True)
class AccountSchedule:
    """A daily range, in local wall-clock time, that belongs to the operator."""

    timezone: str
    # Weekdays the range *starts* on; an overnight range runs into the next day.
    days: tuple[str, ...]
    reserved_from: str
    reserved_until: str
    # Also keep the account free for the five hours before the range, so every
    # 5-hour window opened by pooled traffic has expired when it begins.
    five_hour_buffer: bool

    def __post_init__(self) -> None:
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
            raise ValueError(f"Unknown timezone: {self.timezone}") from exc
        if not self.days or len(set(self.days)) != len(self.days) or not set(self.days) <= set(SCHEDULE_DAYS):
            raise ValueError(f"Schedule days must be a non-empty selection of {', '.join(SCHEDULE_DAYS)}")
        for value in (self.reserved_from, self.reserved_until):
            if _HHMM.fullmatch(value) is None:
                raise ValueError("Schedule times must use the HH:MM format")

    def reservation_at(self, now: float) -> Reservation | None:
        """Return the reservation covering ``now``, or ``None`` when the pool may use the account."""
        until: float | None = None
        for start, end in self._reserved_ranges(now):
            if until is None:
                if start <= now < end:
                    until = end
            elif start <= until:
                until = max(until, end)
            else:
                break
        if until is None:
            return None
        # Ranges repeat weekly: covering a whole week means they never leave a gap.
        return Reservation(until=until if until - now < _WEEK_SECONDS else None)

    def _reserved_ranges(self, now: float) -> Iterator[tuple[float, float]]:
        zone = ZoneInfo(self.timezone)
        reserved_from = time.fromisoformat(self.reserved_from)
        reserved_until = time.fromisoformat(self.reserved_until)
        ends_next_day = timedelta(days=1 if reserved_until <= reserved_from else 0)
        buffer_seconds = FIVE_HOUR_BUFFER_SECONDS if self.five_hour_buffer else 0
        today = datetime.fromtimestamp(now, zone).date()
        # From yesterday (an overnight range may still be running) to one day
        # past the coming week, which is enough to recognize a gapless schedule.
        for offset in range(-1, 9):
            day = today + timedelta(days=offset)
            if SCHEDULE_DAYS[day.weekday()] not in self.days:
                continue
            start = datetime.combine(day, reserved_from, zone).timestamp()
            end = datetime.combine(day + ends_next_day, reserved_until, zone).timestamp()
            yield start - buffer_seconds, end


@dataclass(frozen=True, slots=True)
class Reservation:
    # Epoch seconds at which the pool may use the account again; ``None`` when
    # that never happens.
    until: float | None


def serialize_account_schedule(schedule: AccountSchedule) -> str:
    return json.dumps(asdict(schedule), separators=(",", ":"))


@lru_cache(maxsize=1024)
def load_account_schedule(raw: str) -> AccountSchedule | None:
    """Parse a stored schedule; ``None`` means the stored value is unreadable."""
    try:
        fields: dict[str, Any] = json.loads(raw)
        fields["days"] = tuple(fields["days"])
        return AccountSchedule(**fields)
    except (ValueError, TypeError, KeyError):
        logger.error("Stored account schedule is unreadable; keeping the account reserved", exc_info=True)
        return None


def account_reservation(raw: str | None, now: float) -> Reservation | None:
    """Evaluate a stored ``accounts.usage_schedule`` value at ``now`` (epoch seconds)."""
    if raw is None:
        return None
    schedule = load_account_schedule(raw)
    if schedule is None:
        # Only a manual edit or missing timezone data gets here. Using an
        # account the operator wanted protected would be the worse mistake.
        return Reservation(until=None)
    return schedule.reservation_at(now)
