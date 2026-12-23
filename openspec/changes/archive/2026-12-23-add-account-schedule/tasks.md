# Tasks

## 1. Schedule model
- [x] 1.1 Pure evaluation module with timezone, overnight, buffer and clock-change unit tests.
- [x] 1.2 Nullable `accounts.usage_schedule` column in the primary and Oracle migration lineages.
- [x] 1.3 Repository, service, schemas and `PUT /api/accounts/{account_id}/schedule`.

## 2. Enforcement
- [x] 2.1 Load-balancer selection and opportunistic admission, evaluated after the snapshot cache.
- [x] 2.2 Routing availability cache, so live HTTP bridge sessions are not reused.
- [x] 2.3 Open Codex WebSocket: retire the upstream before the next turn.
- [x] 2.4 Request-path retirement for durable bridge and legacy session-header owners.
- [x] 2.5 Quota-reset, quota-planner and bulk warm-ups.

## 3. Dashboard
- [x] 3.1 Schedule card, list marker and translations.

## 4. Verification
- [x] 4.1 Route-level tests for selection, bridge reuse, WebSocket turns and the API.
- [x] 4.2 Lint, type check, backend and frontend suites, strict OpenSpec validation.
- [x] 4.3 User documentation in `docs/routing.md`.
