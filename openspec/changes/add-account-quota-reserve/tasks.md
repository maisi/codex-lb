# Tasks

## 1. Reserve model
- [x] 1.1 Pure evaluation module with unit tests for boundaries, resets and plan-specific windows.
- [x] 1.2 Nullable reserve columns in the primary and Oracle migration lineages.
- [x] 1.3 Repository, service, schemas and `PUT /api/accounts/{account_id}/quota-reserve`.

## 2. Enforcement
- [x] 2.1 Load-balancer selection and opportunistic admission, including models with their own quota.
- [x] 2.2 `usage_limit_reached` with the first reset when reserves empty the pool.
- [x] 2.3 Routing availability cache: bridge session reuse and open Codex WebSockets.
- [x] 2.4 Re-evaluation after live and polled usage, propagated to other replicas.
- [x] 2.5 Request-path retirement for durable bridge and legacy session-header owners.
- [x] 2.6 Quota-reset, quota-planner and bulk warm-ups.

## 3. Live usage
- [x] 3.1 Ingest `codex.rate_limits` events from native WebSocket turns.

## 4. Dashboard
- [x] 4.1 Quota reserve card, list marker and translations.

## 5. Verification
- [x] 5.1 Route-level tests for selection, errors, bridge reuse, WebSocket turns, warm-ups and the API.
- [x] 5.2 Lint, type check, backend and frontend suites, strict OpenSpec validation.
- [x] 5.3 User documentation in `docs/routing.md`.
