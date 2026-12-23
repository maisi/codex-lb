"""Quota reserve: the share of its quota that pooled traffic must leave on an account.

Like the reserved hours in ``app.modules.accounts.schedule``, the held state is
derived on demand and never stored: it ends by itself when the window resets.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from typing import TypeGuard

from sqlalchemy import ColumnElement, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import usage as usage_core
from app.db.models import Account, UsageHistory
from app.modules.accounts.schedule import Reservation
from app.modules.proxy.account_state import (
    _health_tier_primary_used,
    _normalize_usage_inputs,
    _select_long_window_entry,
)
from app.modules.usage.repository import UsageRepository


def has_quota_reserve(account: Account) -> bool:
    return account.quota_reserve_primary_percent is not None or account.quota_reserve_secondary_percent is not None


def quota_reserve_unchanged(account: Account) -> ColumnElement[bool]:
    """SQL condition: the stored reserve is still the one read into ``account``."""
    return and_(
        Account.quota_reserve_primary_percent.is_not_distinct_from(account.quota_reserve_primary_percent),
        Account.quota_reserve_secondary_percent.is_not_distinct_from(account.quota_reserve_secondary_percent),
    )


def quota_reservation(
    account: Account,
    *,
    primary_entry: UsageHistory | None,
    secondary_entry: UsageHistory | None,
    monthly_entry: UsageHistory | None,
    now: float,
) -> Reservation | None:
    """Return the hold on ``account``, or ``None`` while the pool may still use it.

    A window that upstream never reported cannot be measured and holds nothing.
    The last observation of a window counts until that window resets, however old
    it is: usage only grows inside a window.
    """
    if not has_quota_reserve(account):
        return None
    usage = _normalize_usage_inputs(
        account=account,
        primary_entry=primary_entry,
        secondary_entry=_select_long_window_entry(
            account=account,
            monthly_entry=monthly_entry,
            secondary_entry=secondary_entry,
        ),
        now_epoch=int(now),
    )
    primary_used = _health_tier_primary_used(plan_type=account.plan_type, primary_used=usage.primary_used)
    if primary_entry is not None and usage_core.is_weekly_window_minutes(primary_entry.window_minutes):
        # A superseded weekly snapshot in the primary slot says nothing about five hours.
        primary_used = None
    resets = [
        reset_at
        for used, reserve, reset_at in (
            (primary_used, account.quota_reserve_primary_percent, usage.primary_reset),
            (usage.secondary_used, account.quota_reserve_secondary_percent, usage.secondary_reset),
        )
        if used is not None and reserve is not None and 100.0 - used <= reserve
    ]
    if not resets:
        return None
    known_resets = [float(reset_at) for reset_at in resets if reset_at is not None]
    return Reservation(until=max(known_resets) if len(known_resets) == len(resets) else None)


def quota_reservations(
    accounts: Iterable[Account],
    *,
    latest_primary: Mapping[str, UsageHistory],
    latest_secondary: Mapping[str, UsageHistory],
    latest_monthly: Mapping[str, UsageHistory],
    now: float,
) -> dict[str, Reservation]:
    """Return the holds in effect, keyed by account id. Expects the *standard* usage rows."""
    reservations: dict[str, Reservation] = {}
    for account in accounts:
        reservation = quota_reservation(
            account,
            primary_entry=latest_primary.get(account.id),
            secondary_entry=latest_secondary.get(account.id),
            monthly_entry=latest_monthly.get(account.id),
            now=now,
        )
        if reservation is not None:
            reservations[account.id] = reservation
    return reservations


async def load_quota_reservations(
    session: AsyncSession,
    accounts: Collection[Account],
    *,
    now: float,
) -> dict[str, Reservation]:
    """Like ``quota_reservations``, reading the usage rows of the accounts that have a reserve."""
    candidates = [account for account in accounts if has_quota_reserve(account)]
    if not candidates:
        return {}
    usage = UsageRepository(session)
    account_ids = [account.id for account in candidates]
    return quota_reservations(
        candidates,
        latest_primary=await usage.latest_by_account(account_ids=account_ids),
        latest_secondary=await usage.latest_by_account(window="secondary", account_ids=account_ids),
        latest_monthly=await usage.latest_by_account(window="monthly", account_ids=account_ids),
        now=now,
    )


def is_held(reservation: Reservation | None, now: float) -> TypeGuard[Reservation]:
    """Whether a hold evaluated earlier is still in effect at ``now``."""
    return reservation is not None and (reservation.until is None or now < reservation.until)
