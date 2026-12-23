## MODIFIED Requirements

### Requirement: Proxied responses feed passive usage snapshots

The proxy SHALL parse upstream rate-limit signals from proxied traffic — `x-codex-{primary,secondary}-used-percent`, `-window-minutes`, `-reset-at`, and `x-codex-credits-*` response headers, and `codex.rate_limits` stream events, whether the turn uses HTTP, the HTTP bridge or a native WebSocket — into per-account usage snapshots attributed to the account that served the request. Snapshots SHALL be persisted through the same usage-history storage contract the background poller uses (per-window rows with used percent, reset timestamp, window duration, and credits fields).

#### Scenario: Stream event updates usage rows

- **WHEN** a proxied response stream carries a `codex.rate_limits` event for an account
- **THEN** the account's primary and secondary usage rows reflect the event's used percentages, reset timestamps, and window durations without waiting for the next poll

#### Scenario: Response headers update usage rows

- **WHEN** an upstream response carries `x-codex-*` rate-limit headers
- **THEN** an equivalent snapshot is ingested for the serving account

#### Scenario: Snapshots without any window are ignored

- **WHEN** a response carries no rate-limit headers and no rate-limit stream event
- **THEN** nothing is ingested

#### Scenario: Native WebSocket turn updates usage rows

- **WHEN** the upstream of a native Codex WebSocket sends a `codex.rate_limits` event during a turn
- **THEN** an equivalent snapshot is ingested for the account that serves the turn
- **AND** the event is still forwarded to the client
