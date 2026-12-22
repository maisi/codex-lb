"""Reserved hours keep an account out of the pool on every product path."""

from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select, update

import app.modules.proxy.service as proxy_module
from app.core.auth import generate_unique_account_id
from app.core.cache.invalidation import NAMESPACE_ACCOUNT_ROUTING, CacheInvalidationPoller
from app.core.openai.models import CompactResponsePayload
from app.core.utils.time import utcnow
from app.db.models import Account, AccountStatus
from app.db.session import SessionLocal
from app.modules.accounts.service import AccountsService
from app.modules.proxy._service.http_bridge.helpers import _http_bridge_session_account_active
from app.modules.proxy.account_cache import RoutingAvailabilityCache
from app.modules.quota_planner.logic import PlannerSettings
from app.modules.quota_planner.repository import QuotaPlannerRepository
from app.modules.quota_planner.warmup import QuotaWarmupService
from app.modules.usage.updater import AccountRefreshResult, UsageUpdater

pytestmark = pytest.mark.integration

_ALL_DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_ALWAYS = {
    "timezone": "UTC",
    "days": _ALL_DAYS,
    "reservedFrom": "00:00",
    "reservedUntil": "00:00",
    "fiveHourBuffer": False,
}


def _hhmm(offset: timedelta) -> str:
    return (datetime.now(timezone.utc) + offset).strftime("%H:%M")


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


async def _set_schedule(async_client, account_id: str, schedule: dict[str, Any] | None) -> None:
    response = await async_client.put(f"/api/accounts/{account_id}/schedule", json={"schedule": schedule})
    assert response.status_code == 200, response.text
    assert response.json() == {"accountId": account_id, "schedule": schedule}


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
        yield 'data: {"type":"response.completed","response":{"id":"resp_schedule"}}\n\n'

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    return seen


_REQUEST = {"model": "gpt-5.1", "instructions": "hi", "input": [], "stream": True}


@pytest.mark.asyncio
async def test_schedule_round_trip_reports_the_current_state(async_client):
    account_id = await _import_account(async_client, "acc_schedule_api")
    before = await _summary(async_client, account_id)
    assert (before["schedule"], before["reserved"], before["reservedUntil"]) == (None, False, None)

    until = datetime.now(timezone.utc).replace(second=0, microsecond=0) + timedelta(hours=2)
    schedule = {**_ALWAYS, "reservedFrom": _hhmm(-timedelta(hours=1)), "reservedUntil": until.strftime("%H:%M")}
    await _set_schedule(async_client, account_id, schedule)
    reserved = await _summary(async_client, account_id)
    assert reserved["schedule"] == schedule
    assert reserved["reserved"] is True
    assert datetime.fromisoformat(reserved["reservedUntil"]) == until
    # The schedule is not a pause: it neither writes nor clears a status.
    assert reserved["status"] == "active"

    await _set_schedule(async_client, account_id, _ALWAYS)
    permanent = await _summary(async_client, account_id)
    assert (permanent["reserved"], permanent["reservedUntil"]) == (True, None)

    await _set_schedule(async_client, account_id, None)
    removed = await _summary(async_client, account_id)
    assert (removed["schedule"], removed["reserved"], removed["reservedUntil"]) == (None, False, None)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "invalid",
    [
        {"timezone": "Mars/Olympus"},
        {"days": []},
        {"days": ["someday"]},
        {"reservedFrom": "8 am"},
        {"reservedUntil": "24:00"},
    ],
)
async def test_invalid_schedule_leaves_the_stored_one_unchanged(async_client, invalid):
    account_id = await _import_account(async_client, "acc_schedule_invalid")
    await _set_schedule(async_client, account_id, _ALWAYS)

    response = await async_client.put(f"/api/accounts/{account_id}/schedule", json={"schedule": {**_ALWAYS, **invalid}})
    assert response.status_code == 422
    assert (await async_client.put(f"/api/accounts/{account_id}/schedule", json={})).status_code == 422

    assert (await _summary(async_client, account_id))["schedule"] == _ALWAYS


@pytest.mark.asyncio
async def test_schedule_for_an_unknown_account_is_not_found(async_client):
    response = await async_client.put("/api/accounts/missing/schedule", json={"schedule": _ALWAYS})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "account_not_found"


@pytest.mark.asyncio
async def test_unreadable_schedule_keeps_the_account_reserved(async_client, monkeypatch):
    seen = _record_streams(monkeypatch)
    account_id = await _import_account(async_client, "acc_schedule_corrupt")
    await _import_account(async_client, "acc_schedule_intact")
    async with SessionLocal() as session:
        await session.execute(update(Account).where(Account.id == account_id).values(usage_schedule="{broken"))
        await session.commit()

    summary = await _summary(async_client, account_id)
    assert (summary["schedule"], summary["reserved"], summary["reservedUntil"]) == (None, True, None)
    for _ in range(3):
        assert (await async_client.post("/backend-api/codex/responses", json=_REQUEST)).status_code == 200
    assert set(seen) == {"acc_schedule_intact"}


@pytest.mark.asyncio
async def test_pooled_requests_and_running_threads_leave_a_reserved_account(async_client, monkeypatch):
    seen = _record_streams(monkeypatch)
    owner_id = await _import_account(async_client, "acc_schedule_owner")
    other_id = await _import_account(async_client, "acc_schedule_other")
    await _set_schedule(async_client, other_id, _ALWAYS)
    thread = {**_REQUEST, "prompt_cache_key": "schedule-thread"}

    assert (await async_client.post("/backend-api/codex/responses", json=thread)).status_code == 200
    assert seen == ["acc_schedule_owner"]

    # The reserved hours swap: the thread's sticky owner is now off limits.
    await _set_schedule(async_client, owner_id, _ALWAYS)
    await _set_schedule(async_client, other_id, None)
    for body in (thread, thread, _REQUEST):
        assert (await async_client.post("/backend-api/codex/responses", json=body)).status_code == 200
    assert seen[1:] == ["acc_schedule_other"] * 3

    async with SessionLocal() as session:
        assert set(await session.scalars(select(Account.status))) == {AccountStatus.ACTIVE}


@pytest.mark.asyncio
async def test_fully_reserved_pool_fails_like_a_paused_pool_and_names_the_schedule(async_client, monkeypatch):
    seen = _record_streams(monkeypatch)
    account_ids = [await _import_account(async_client, f"acc_schedule_all_{index}") for index in range(2)]

    for account_id in account_ids:
        assert (await async_client.post(f"/api/accounts/{account_id}/pause")).status_code == 200
    paused = await async_client.post("/v1/responses", json={**_REQUEST, "stream": False})
    for account_id in account_ids:
        assert (await async_client.post(f"/api/accounts/{account_id}/reactivate")).status_code == 200
        await _set_schedule(async_client, account_id, _ALWAYS)
    reserved = await async_client.post("/v1/responses", json={**_REQUEST, "stream": False})

    assert seen == []
    assert reserved.status_code == paused.status_code
    assert reserved.json()["error"]["code"] == paused.json()["error"]["code"]
    assert "reserved by their schedule" in reserved.json()["error"]["message"]
    assert "schedule" not in paused.json()["error"]["message"]


@pytest.mark.asyncio
async def test_peer_replica_stops_reusing_bridge_sessions_after_a_schedule_change(async_client):
    account_id = await _import_account(async_client, "acc_schedule_peer")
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

    await _set_schedule(async_client, account_id, _ALWAYS)
    assert _http_bridge_session_account_active(live_session) is False
    assert peer_cache.is_unavailable(account_id) is False
    await peer_poller._poll_once()
    assert peer_cache.is_unavailable(account_id) is True

    await _set_schedule(async_client, account_id, None)
    assert _http_bridge_session_account_active(live_session) is True
    await peer_poller._poll_once()
    assert peer_cache.is_unavailable(account_id) is False


@pytest.mark.asyncio
async def test_bulk_warmup_skips_reserved_accounts(async_client, monkeypatch):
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
    reserved_id = await _import_account(async_client, "acc_schedule_warm_reserved")
    await _import_account(async_client, "acc_schedule_warm_free")
    await _set_schedule(async_client, reserved_id, _ALWAYS)
    created = await async_client.post("/api/api-keys/", json={"name": "schedule-warmup"})
    settings = await async_client.put("/api/settings", json={"apiKeyAuthEnabled": True})
    assert (created.status_code, settings.status_code) == (200, 200)

    response = await async_client.post(
        "/v1/warmup", headers={"Authorization": f"Bearer {created.json()['key']}"}, json={"mode": "force"}
    )

    assert response.status_code == 200, response.text
    assert warmed == ["acc_schedule_warm_free"]


@pytest.mark.asyncio
async def test_operator_can_probe_a_reserved_account(async_client, monkeypatch):
    probe = AsyncMock(return_value=200)
    monkeypatch.setattr(AccountsService, "_send_probe_request", probe)
    monkeypatch.setattr(
        UsageUpdater,
        "force_refresh_result",
        AsyncMock(return_value=AccountRefreshResult(usage_written=False, fetch_succeeded=True)),
    )
    account_id = await _import_account(async_client, "acc_schedule_probe")
    await _set_schedule(async_client, account_id, _ALWAYS)

    response = await async_client.post(f"/api/accounts/{account_id}/probe", json={})

    assert response.status_code == 200, response.text
    probe.assert_awaited_once()


@pytest.mark.asyncio
async def test_planned_warmup_is_skipped_but_warm_now_is_honored(monkeypatch, async_client):
    account_id = await _import_account(async_client, "acc_schedule_planner")
    await _set_schedule(async_client, account_id, _ALWAYS)
    async with SessionLocal() as session:
        planner = QuotaPlannerRepository(session)
        await planner.upsert_settings(
            PlannerSettings(mode="auto", allow_synthetic_traffic=True, dry_run=False, max_warmup_credits_per_day=1.0)
        )
        decision = await planner.log_decision(
            mode="auto",
            action="warmup",
            idempotency_key="schedule-planned-warmup",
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
        assert (planned.status, planned.reason) == ("skipped", "account_reserved_by_schedule")
        send.assert_not_awaited()

        manual = await warmups.warm_now(account_id=account_id, force_probe=True)
        assert manual.reason != "account_reserved_by_schedule"
        send.assert_awaited_once()
