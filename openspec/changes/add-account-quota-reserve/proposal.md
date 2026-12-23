## Why

An operator who shares an account with the pool wants a guaranteed rest of its quota for themselves,
for example 20% of the 5-hour window and 20% of the weekly window. Nothing in the proxy guarantees
that today:

- **Sticky primary/secondary threshold** is global, and only a preference. Once every other account
  is over the threshold or unavailable, selection falls back to the full pool.
- **`preserve`** deprioritizes an account but still uses it when nothing else is left.
- **Open sessions skip selection.** The next turn on an open Codex WebSocket, or on a warm HTTP
  bridge session, stays on its account whatever its quota says.
- **WebSocket turns do not report their usage.** `codex.rate_limits` events were ingested from HTTP
  and bridge traffic, but not from native WebSocket turns. That usage became visible only with the
  next background poll.

## What Changes

- **Per-account quota reserve.** An account can carry two optional percentages, one for the 5-hour
  window and one for the weekly window (monthly on monthly-only plans). Once the remaining quota is
  at or below the reserve, the proxy sends the account no new pooled request until that window
  resets.
- **A hard limit.** An account at its reserve is absent from the candidate list, like a paused one.
  It is not used as a last resort, for any model.
- **Enforced on open sessions too.** HTTP bridge session reuse and the next turn on an open Codex
  WebSocket check the reserve, and threads move on under the rules that exist for reserved hours.
- **Usage is seen sooner.** Native WebSocket turns feed live usage. A reserve reached by a usage
  report takes effect at once on that replica instead of after the 5-second cache throttle.
- **Clear error.** A pool that is empty because of reserves answers with the same structured
  `usage_limit_reached` 429 as a used-up pool, including when the first account returns.
- **Dashboard.** The account detail page gets a quota reserve card, and the account list marks
  accounts at their reserve.

Accounts without a reserve behave exactly as before. There is no new `CODEX_LB_*` setting.

## Capabilities

### Modified Capabilities

- `account-routing`: the reserve, its evaluation, and where it is enforced.
- `sticky-session-operations`: an owner at its reserve counts as unavailable for request-path
  retirement.
- `live-usage-ingestion`: native WebSocket turns feed usage snapshots.
- `frontend-architecture`: quota reserve card and list marker on the Accounts page.

## Impact

- Schema: nullable `accounts.quota_reserve_primary_percent` and
  `accounts.quota_reserve_secondary_percent` in both migration lineages. No backfill.
- API: `PUT /api/accounts/{account_id}/quota-reserve`, and `quotaReserve`, `quotaReserveReached` and
  `quotaReservedUntil` on account summaries.
- Code: `app/modules/proxy/quota_reserve.py` (evaluation), the load balancer, the routing
  availability cache, live usage ingestion, the WebSocket relay, and the three warm-up paths.

## Not in this change

- **Reserves for additional quotas.** Models with their own quota are blocked along with the account.
  They do not get a reserve of their own.
- **Stopping a running response.** The reserve decides about new requests.
- **Explicit operator actions.** Force Probe, "warm now" and automation jobs name the account
  themselves and keep working.
