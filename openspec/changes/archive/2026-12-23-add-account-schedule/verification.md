## Verification

Verified on 2026-12-23 before archive, against the merged change (#87).

### Completeness and correctness

All tasks are complete, and the main specs and stable context are synced. Every scenario has a test:

- **Evaluation** (day, night, buffer, midnight, clock change): `tests/unit/test_account_schedule.py`.
- **Selection, all accounts reserved, peer replicas, bulk and planned warm-ups, Force Probe, API**:
  `tests/integration/test_account_schedule.py`.
- **Quota-reset warm-up**: `tests/unit/test_limit_warmup.py`.
- **Open WebSocket, streaming response**: the two `reserved_account` tests in
  `tests/integration/test_proxy_websocket_responses.py`.
- **Owner retirement**: `tests/unit/test_durable_bridge_owner_retirement.py`, plus the `reserved` cases in
  `test_http_responses_bridge.py` and `test_proxy_sticky_sessions.py`.
- **Dashboard**: `account-schedule.test.tsx` and `account-list-item.test.tsx`.

"Schedule removed concurrently" had no test when #87 merged. The archive adds
`test_retirement_requires_the_schedule_that_was_evaluated`, which covers both retirement writes.

Removing each enforcement point on its own made at least one of these tests fail.

### Checks

- `CI Required` passed on the head of #87, including the PostgreSQL and Oracle Free jobs.
- The dashboard card was driven in a browser against a local server with test accounts.

### Limits

No live upstream account was used. The buffer assumes that the upstream starts a 5-hour window at the
first request; this was not verified here.
