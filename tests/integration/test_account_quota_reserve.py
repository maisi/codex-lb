"""A quota reserve is a hard limit: at the reserve, the account gets no pooled request."""

from __future__ import annotations

import base64
import json
import time
from collections.abc import AsyncIterator
from datetime import datetime
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy import select, update

import app.modules.proxy.service as proxy_module
from app.core.auth import generate_unique_account_id
from app.core.cache.invalidation import (
    NAMESPACE_ACCOUNT_ROUTING,
    CacheInvalidationPoller,
    get_cache_invalidation_poller,
)
from app.core.openai.models import CompactResponsePayload
from app.core.usage.live_snapshots import LiveRateLimitSnapshot, LiveUsageWindow
from app.core.usage.models import RateLimitPayload, UsagePayload, UsageWindow
from app.core.utils.time import utcnow
from app.db.models import Account, AccountStatus, AdditionalUsageHistory, UsageHistory
from app.db.session import SessionLocal
from app.modules.accounts.service import AccountsService
from app.modules.proxy._service.http_bridge.helpers import _http_bridge_session_account_active
from app.modules.proxy.account_cache import RoutingAvailabilityCache, is_account_reserved
from app.modules.quota_planner.logic import PlannerSettings
from app.modules.quota_planner.repository import QuotaPlannerRepository
from app.modules.quota_planner.warmup import QuotaWarmupService
from app.modules.usage import updater as usage_updater_module
from app.modules.usage.live_ingest import LiveUsageIngestor, _QueuedSnapshot
from app.modules.usage.repository import AdditionalUsageRepository, UsageRepository
from app.modules.usage.updater import AccountRefreshResult, UsageUpdater

pytestmark = pytest.mark.integration

_HOUR = 3600
_WEEK_MINUTES = 7 * 24 * 60
_REQUEST = {"model": "gpt-5.1", "instructions": "hi", "input": [], "stream": True}


async def _import_account(async_client, name: str) -> str:
    email = f"{name}@example.com"
    claims = {
        "email": email,
        "chatgpt_account_id": name,
        "https://api.openai.com/auth": {"chatgpt_plan_type": "plus"},
    }
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    auth_json = {
        "tokens": {
            "idToken": f"header.{body}.sig",
            "accessToken": "access-token",
            "refreshToken": "refresh-token",
            "accountId": name,
        },
    }
    files = {"auth_json": ("auth.json", json.dumps(auth_json), "application/json")}
    response = await async_client.post("/api/accounts/import", files=files)
    assert response.status_code == 200
    return generate_unique_account_id(name, email)


async def _set_reserve(async_client, account_id: str, *, primary: int | None = None, secondary: int | None = None):
    reserve = {"primaryPercent": primary, "secondaryPercent": secondary}
    response = await async_client.put(f"/api/accounts/{account_id}/quota-reserve", json=reserve)
    assert response.status_code == 200, response.text
    assert response.json() == {"accountId": account_id, "quotaReserve": reserve}


async def _summary(async_client, account_id: str) -> dict[str, Any]:
    response = await async_client.get("/api/accounts")
    assert response.status_code == 200
    [summary] = [account for account in response.json()["accounts"] if account["accountId"] == account_id]
    return summary


def _record_streams(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []

    async def fake_stream(payload, headers, access_token, account_id, base_url=None, raise_for_status=False, **kwargs):
        del payload, headers, access_token, base_url, raise_for_status, kwargs
        seen.append(account_id)
        yield 'data: {"type":"response.completed","response":{"id":"resp_reserve"}}\n\n'

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    return seen


@pytest_asyncio.fixture
async def report_usage() -> AsyncIterator[Any]:
    """Commit what upstream reported during a turn, exactly as the live ingestor does."""
    ingestor = LiveUsageIngestor(queue_size=1, write_min_interval_seconds=0.0)

    async def report(
        account_id: str,
        *,
        primary: float = 0.0,
        secondary: float = 0.0,
        primary_reset: int | None = None,
        secondary_reset: int | None = None,
    ) -> None:
        now = int(time.time())
        await ingestor._ingest(
            _QueuedSnapshot(
                account_id=account_id,
                chatgpt_account_id=None,
                snapshot=LiveRateLimitSnapshot(
                    primary=LiveUsageWindow(primary, 300, primary_reset or now + 2 * _HOUR),
                    secondary=LiveUsageWindow(secondary, _WEEK_MINUTES, secondary_reset or now + 72 * _HOUR),
                    credits_has=None,
                    credits_unlimited=None,
                    credits_balance=None,
                ),
            )
        )

    yield report
    await ingestor.stop()


@pytest.mark.asyncio
async def test_reserve_round_trip_reports_the_current_state(async_client, report_usage):
    account_id = await _import_account(async_client, "acc_reserve_api")
    before = await _summary(async_client, account_id)
    assert (before["quotaReserve"], before["quotaReserveReached"], before["quotaReservedUntil"]) == (None, False, None)

    reset = int(time.time()) + 72 * _HOUR
    await _set_reserve(async_client, account_id, primary=20, secondary=20)
    await report_usage(account_id, primary=79.0, secondary=79.0, secondary_reset=reset)
    above = await _summary(async_client, account_id)
    assert above["quotaReserve"] == {"primaryPercent": 20, "secondaryPercent": 20}
    assert (above["quotaReserveReached"], above["quotaReservedUntil"]) == (False, None)

    await report_usage(account_id, primary=79.0, secondary=80.0, secondary_reset=reset)
    reached = await _summary(async_client, account_id)
    assert reached["quotaReserveReached"] is True
    assert datetime.fromisoformat(reached["quotaReservedUntil"]).timestamp() == reset
    # Neither a pause nor reserved hours: both keep their own state.
    assert (reached["status"], reached["reserved"]) == ("active", False)

    await _set_reserve(async_client, account_id)
    removed = await _summary(async_client, account_id)
    assert (removed["quotaReserve"], removed["quotaReserveReached"]) == (None, False)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "invalid",
    [
        {"primaryPercent": 0, "secondaryPercent": None},
        {"primaryPercent": 100, "secondaryPercent": None},
        {"primaryPercent": None, "secondaryPercent": -5},
        {"primaryPercent": 12.5, "secondaryPercent": None},
        # Leaving a window out must not silently remove its reserve.
        {"primaryPercent": 30},
        {},
    ],
)
async def test_invalid_reserve_leaves_the_stored_one_unchanged(async_client, invalid):
    account_id = await _import_account(async_client, "acc_reserve_invalid")
    await _set_reserve(async_client, account_id, primary=20, secondary=10)

    response = await async_client.put(f"/api/accounts/{account_id}/quota-reserve", json=invalid)

    assert response.status_code == 422
    summary = await _summary(async_client, account_id)
    assert summary["quotaReserve"] == {"primaryPercent": 20, "secondaryPercent": 10}


@pytest.mark.asyncio
async def test_reserve_for_an_unknown_account_is_not_found(async_client):
    response = await async_client.put(
        "/api/accounts/missing/quota-reserve", json={"primaryPercent": 20, "secondaryPercent": 20}
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "account_not_found"


@pytest.mark.asyncio
@pytest.mark.parametrize("window", ["primary", "secondary"])
async def test_no_pooled_request_or_running_thread_uses_an_account_at_its_reserve(
    async_client, monkeypatch, report_usage, window
):
    seen = _record_streams(monkeypatch)
    owner_id = await _import_account(async_client, "acc_reserve_owner")
    thread = {**_REQUEST, "prompt_cache_key": "reserve-thread"}
    await _set_reserve(async_client, owner_id, primary=20, secondary=20)
    await report_usage(owner_id, **{window: 79.9})
    assert (await async_client.post("/backend-api/codex/responses", json=thread)).status_code == 200
    assert seen == ["acc_reserve_owner"]

    # The only alternative is almost used up. A preference would go back to the
    # owner; a hard limit does not.
    other_id = await _import_account(async_client, "acc_reserve_other")
    await report_usage(other_id, primary=99.0, secondary=99.0)
    await report_usage(owner_id, **{window: 80.0})
    for body in (thread, thread, _REQUEST, _REQUEST):
        assert (await async_client.post("/backend-api/codex/responses", json=body)).status_code == 200

    assert seen[1:] == ["acc_reserve_other"] * 4
    async with SessionLocal() as session:
        assert set(await session.scalars(select(Account.status))) == {AccountStatus.ACTIVE}


@pytest.mark.asyncio
async def test_pool_at_its_reserve_answers_with_a_usage_limit_and_the_first_reset(
    async_client, monkeypatch, report_usage
):
    seen = _record_streams(monkeypatch)
    now = int(time.time())
    for name, reset in (("acc_reserve_all_late", now + 60 * _HOUR), ("acc_reserve_all_early", now + 30 * _HOUR)):
        account_id = await _import_account(async_client, name)
        await _set_reserve(async_client, account_id, primary=10, secondary=25)
        await report_usage(account_id, primary=95.0, secondary=75.0, secondary_reset=reset)

    for path in ("/v1/responses", "/backend-api/codex/responses"):
        response = await async_client.post(path, json={**_REQUEST, "stream": path.startswith("/backend-api")})
        assert response.status_code == 429, response.text
        error = response.json()["error"]
        assert (error["type"], error["code"]) == ("usage_limit_reached", "usage_limit_reached")
        assert error["resets_at"] == now + 30 * _HOUR
        assert "reserved" in error["message"]
    assert seen == []


@pytest.mark.asyncio
async def test_reset_of_a_reserved_account_counts_when_the_others_are_used_up(async_client, monkeypatch, report_usage):
    seen = _record_streams(monkeypatch)
    now = int(time.time())
    held_id = await _import_account(async_client, "acc_reserve_mixed_held")
    await _set_reserve(async_client, held_id, primary=20)
    await report_usage(held_id, primary=85.0, primary_reset=now + _HOUR)
    exhausted_id = await _import_account(async_client, "acc_reserve_mixed_exhausted")
    await report_usage(exhausted_id, secondary=100.0, secondary_reset=now + 72 * _HOUR)
    async with SessionLocal() as session:
        await session.execute(
            update(Account)
            .where(Account.id == exhausted_id)
            .values(status=AccountStatus.QUOTA_EXCEEDED, reset_at=now + 72 * _HOUR, blocked_at=now)
        )
        await session.commit()

    response = await async_client.post("/v1/responses", json={**_REQUEST, "stream": False})

    assert response.status_code == 429, response.text
    error = response.json()["error"]
    assert (error["code"], error["resets_at"]) == ("usage_limit_reached", now + _HOUR)
    assert seen == []


@pytest.mark.asyncio
async def test_account_returns_when_the_window_resets(async_client, monkeypatch, report_usage):
    seen = _record_streams(monkeypatch)
    account_id = await _import_account(async_client, "acc_reserve_reset")
    await _set_reserve(async_client, account_id, primary=20)
    await report_usage(account_id, primary=90.0)
    assert (await async_client.post("/v1/responses", json=_REQUEST)).status_code == 429
    assert is_account_reserved(account_id) is True

    # No new usage report is needed: the stored window has simply ended.
    async with SessionLocal() as session:
        await session.execute(update(UsageHistory).values(reset_at=int(time.time()) - 1))
        await session.commit()

    assert (await async_client.post("/v1/responses", json=_REQUEST)).status_code == 200
    assert seen == ["acc_reserve_reset"]


@pytest.mark.asyncio
async def test_open_sessions_and_peer_replicas_stop_at_the_reserve(async_client, report_usage):
    account_id = await _import_account(async_client, "acc_reserve_peer")
    await _set_reserve(async_client, account_id, primary=20)
    await report_usage(account_id, primary=50.0)
    peer_cache = RoutingAvailabilityCache(SessionLocal)
    peer_poller = CacheInvalidationPoller(SessionLocal)
    peer_poller.on_invalidation(NAMESPACE_ACCOUNT_ROUTING, peer_cache.refresh_from_db)
    await peer_cache.refresh_from_db()
    await peer_poller._poll_once()
    live_session = cast(
        Any,
        SimpleNamespace(
            account=SimpleNamespace(id=account_id, status=AccountStatus.ACTIVE), access_token_expires_at=None
        ),
    )
    assert _http_bridge_session_account_active(live_session) is True

    await report_usage(account_id, primary=80.0)
    assert _http_bridge_session_account_active(live_session) is False
    assert peer_cache.is_unavailable(account_id) is False
    local_poller = get_cache_invalidation_poller()
    assert local_poller is not None
    await local_poller._poll_once()
    await peer_poller._poll_once()
    assert peer_cache.is_unavailable(account_id) is True


@pytest.mark.asyncio
async def test_background_usage_refresh_enforces_the_reserve(async_client, monkeypatch):
    account_id = await _import_account(async_client, "acc_reserve_poll")
    await _set_reserve(async_client, account_id, secondary=15)
    assert is_account_reserved(account_id) is False
    now = int(time.time())

    async def fake_fetch_usage(**_: Any) -> UsagePayload:
        return UsagePayload(
            plan_type="plus",
            rate_limit=RateLimitPayload(
                primary_window=UsageWindow(used_percent=5, reset_at=now + _HOUR, limit_window_seconds=5 * _HOUR),
                secondary_window=UsageWindow(
                    used_percent=85, reset_at=now + 48 * _HOUR, limit_window_seconds=7 * 24 * _HOUR
                ),
            ),
        )

    monkeypatch.setattr(usage_updater_module, "fetch_usage", fake_fetch_usage)
    async with SessionLocal() as session:
        account = await session.get(Account, account_id)
        assert account is not None
        updater = UsageUpdater(UsageRepository(session))
        assert await updater.force_refresh(account) is True

    assert is_account_reserved(account_id) is True


@pytest.mark.asyncio
async def test_reserve_also_covers_models_with_their_own_quota(async_client, monkeypatch, report_usage):
    seen = _record_streams(monkeypatch)
    account_id = await _import_account(async_client, "acc_reserve_additional")
    await _set_reserve(async_client, account_id, secondary=20)
    now = int(time.time())
    async with SessionLocal() as session:
        await AdditionalUsageRepository(session).add_entry(
            account_id=account_id,
            limit_name="codex_other",
            metered_feature="codex_bengalfox",
            window="primary",
            used_percent=1.0,
            reset_at=now + _HOUR,
            window_minutes=300,
        )
        assert (await session.scalars(select(AdditionalUsageHistory))).all()
    request = {**_REQUEST, "model": "gpt-5.3-codex-spark"}
    await report_usage(account_id, secondary=10.0)
    assert (await async_client.post("/v1/responses", json=request)).status_code == 200
    assert seen == ["acc_reserve_additional"]

    await report_usage(account_id, secondary=80.0)

    assert (await async_client.post("/v1/responses", json=request)).status_code == 429
    assert len(seen) == 1


@pytest.mark.asyncio
async def test_bulk_warmup_skips_accounts_at_their_reserve(async_client, monkeypatch, report_usage):
    warmed: list[str] = []

    async def fake_ensure_fresh(self, account, *, force=False, timeout_seconds=None):
        del self, force, timeout_seconds
        return account

    async def fake_compact(payload, headers, access_token, account_id, session=None):
        del payload, headers, access_token, session
        warmed.append(account_id)
        return CompactResponsePayload.model_validate(
            {"object": "response.compact", "id": "resp_warmup", "status": "completed"}
        )

    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", fake_ensure_fresh)
    monkeypatch.setattr(proxy_module, "core_compact_responses", fake_compact)
    held_id = await _import_account(async_client, "acc_reserve_warm_held")
    await _import_account(async_client, "acc_reserve_warm_free")
    await _set_reserve(async_client, held_id, secondary=20)
    await report_usage(held_id, secondary=90.0)
    created = await async_client.post("/api/api-keys/", json={"name": "reserve-warmup"})
    settings = await async_client.put("/api/settings", json={"apiKeyAuthEnabled": True})
    assert (created.status_code, settings.status_code) == (200, 200)

    response = await async_client.post(
        "/v1/warmup", headers={"Authorization": f"Bearer {created.json()['key']}"}, json={"mode": "force"}
    )

    assert response.status_code == 200, response.text
    assert warmed == ["acc_reserve_warm_free"]


@pytest.mark.asyncio
async def test_operator_can_probe_an_account_at_its_reserve(async_client, monkeypatch, report_usage):
    probe = AsyncMock(return_value=200)
    monkeypatch.setattr(AccountsService, "_send_probe_request", probe)
    monkeypatch.setattr(
        UsageUpdater,
        "force_refresh_result",
        AsyncMock(return_value=AccountRefreshResult(usage_written=False, fetch_succeeded=True)),
    )
    account_id = await _import_account(async_client, "acc_reserve_probe")
    await _set_reserve(async_client, account_id, primary=20)
    await report_usage(account_id, primary=90.0)

    response = await async_client.post(f"/api/accounts/{account_id}/probe", json={})

    assert response.status_code == 200, response.text
    probe.assert_awaited_once()


@pytest.mark.asyncio
async def test_planned_warmup_is_skipped_but_warm_now_is_honored(async_client, monkeypatch, report_usage):
    account_id = await _import_account(async_client, "acc_reserve_planner")
    await _set_reserve(async_client, account_id, secondary=20)
    await report_usage(account_id, secondary=90.0, primary_reset=int(time.time()) - 1)
    async with SessionLocal() as session:
        planner = QuotaPlannerRepository(session)
        await planner.upsert_settings(
            PlannerSettings(mode="auto", allow_synthetic_traffic=True, dry_run=False, max_warmup_credits_per_day=1.0)
        )
        decision = await planner.log_decision(
            mode="auto",
            action="warmup",
            idempotency_key="reserve-planned-warmup",
            account_id=account_id,
            scheduled_at=utcnow(),
            score=1.0,
            reason="planned",
            status="planned",
        )
        warmups = QuotaWarmupService(session)
        send = AsyncMock(side_effect=RuntimeError("reached upstream"))
        monkeypatch.setattr(QuotaWarmupService, "_send_warmup_probe", send)

        planned = await warmups.warm_now(account_id=account_id, decision_id=decision.id, force_probe=True)
        assert (planned.status, planned.reason) == ("skipped", "account_at_quota_reserve")
        send.assert_not_awaited()

        await warmups.warm_now(account_id=account_id, force_probe=True)
        send.assert_awaited_once()
