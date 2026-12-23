## Why

An operator often shares one of their own accounts with the pool. During the day they need that
account's 5-hour quota for themselves, so the proxy must not touch it. At night the same quota
expires unused.

Today the only control is `pause`, which has to be flipped by hand twice a day. `preserve` does not
help either: it deprioritizes the account but still uses it once the others run out.

There is a second trap. Upstream anchors the 5-hour window at the first request. A pool request at
07:00 opens a window that runs until 12:00, so a plain "not between 08:00 and 20:00" rule still
hands the operator a partly used quota in the morning.

## What Changes

- **Per-account reserved hours.** An account can carry one schedule: a daily time range, the
  weekdays it applies to, and an IANA timezone. While the range is active the proxy treats the
  account exactly like a paused one. Its persisted status does not change, so no background job has
  to flip it back, and a manual pause stays a manual pause.
- **5-hour buffer, on by default for a new schedule.** The proxy stops using the account five hours
  before the reserved hours begin. Every 5-hour window it opened has then expired when the operator
  takes over.
- **Enforced wherever pooled traffic can reach the account.** Fresh selection, HTTP bridge session
  reuse, the next turn on an already open Codex WebSocket, and automatic or bulk warm-ups.
- **Threads move on instead of dying.** Request-path owner retirement treats a reserved owner like a
  paused one, so a conversation that ran on the account overnight can continue elsewhere in the
  morning under the rules that already exist for pauses.
- **Dashboard.** The account detail page gets a schedule card, and the account list marks accounts
  that are currently reserved.

Accounts without a schedule behave exactly as before. There is no new `CODEX_LB_*` setting.

## Capabilities

### Modified Capabilities

- `account-routing`: reserved hours, their evaluation, and where they are enforced.
- `sticky-session-operations`: a reserved owner counts as unavailable for request-path retirement.
- `frontend-architecture`: schedule card and reserved marker on the Accounts page.

## Impact

- Schema: one nullable `accounts.usage_schedule` column in both migration lineages. No backfill.
- API: `PUT /api/accounts/{account_id}/schedule`, and a nullable `schedule` on account summaries.
- Code: `app/modules/accounts/schedule.py` (pure evaluation), the load balancer, the routing
  availability cache, the WebSocket turn loop, and the three warm-up paths.

## Not in this change

- **Weekly quota.** Traffic at night still counts against the weekly window. The schedule decides
  *when* the account is used, not how much.
- **Several ranges per day.** One range plus weekdays covers the reported need.
- **Explicit operator actions.** Force Probe, "warm now" and automation jobs name the account
  themselves and keep working during reserved hours.
