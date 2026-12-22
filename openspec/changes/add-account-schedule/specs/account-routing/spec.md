## ADDED Requirements

### Requirement: Accounts can reserve daily hours for their operator

Each account SHALL carry an optional persisted schedule with an IANA timezone, a non-empty set of
weekdays, a local start time, a local end time, and a five-hour buffer flag. An account without a
schedule MUST route exactly as it did before this capability existed.

An account is *reserved* from the local start time on each selected weekday until the next
occurrence of the local end time. An end time at or before the start time MUST be read as falling on
the following day, so equal times reserve 24 hours. When the buffer flag is set, the account MUST
also be reserved for the five real hours before each start.

The reserved state MUST be computed from the stored schedule and the current time. It MUST NOT be
written to the account status, and it MUST NOT resume an account an operator paused. A stored
schedule that cannot be evaluated MUST leave the account reserved.

#### Scenario: Reserved hours block pooled traffic during the day

- **GIVEN** account A is reserved from 08:00 to 20:00 in `Europe/Vienna` on every weekday
- **WHEN** a request is routed at 12:00 Vienna time
- **THEN** account A is not selected, even when every other account is unavailable
- **AND** account A's persisted status is unchanged

#### Scenario: The account serves pooled traffic at night

- **GIVEN** the same schedule and a five-hour buffer
- **WHEN** a request is routed at 22:00 Vienna time
- **THEN** account A is eligible under the normal selection rules

#### Scenario: Buffer keeps the operator's five-hour window clean

- **GIVEN** the same schedule and a five-hour buffer
- **WHEN** a request is routed at 03:00 Vienna time
- **THEN** account A is not selected
- **AND** a five-hour window opened by the proxy before 03:00 has expired by 08:00

#### Scenario: Range crosses midnight

- **GIVEN** account A is reserved from 22:00 to 06:00 on Friday only, without a buffer
- **WHEN** the local time is Saturday 05:00
- **THEN** account A is reserved
- **AND** it is not reserved on Sunday 05:00

#### Scenario: Reserved hours follow local time across a clock change

- **GIVEN** account A is reserved from 08:00 to 20:00 in `Europe/Vienna`
- **WHEN** daylight saving time begins or ends
- **THEN** the reserved hours still begin at 08:00 local time

### Requirement: Reserved accounts are unavailable on every pooled path

While an account is reserved, the proxy MUST treat it as it treats a paused account for request
routing. The check MUST be evaluated against the current time for each decision, so a cached
selection snapshot MUST NOT extend or delay a boundary. Reserving an account MUST NOT narrow the
ownership pool used to decide whether a conversation owner is ambiguous.

A live HTTP bridge session on a reserved account MUST NOT be reused, and this check MUST NOT add a
per-request database read. An open Codex WebSocket on a reserved account MUST NOT carry another
turn: the proxy MUST retire that upstream connection and run normal selection for the turn. A
response that is already streaming MUST be allowed to finish.

When an account schedule changes, every replica MUST apply the new schedule within the
cache-invalidation bus bound.

#### Scenario: Warm bridge session is not reused after the boundary

- **GIVEN** an HTTP bridge session was opened on account A before its reserved hours
- **WHEN** a bridge request arrives after the reserved hours began
- **THEN** the session on account A is not reused

#### Scenario: Open WebSocket moves at the next turn

- **GIVEN** a Codex WebSocket is open on account A and no response is streaming
- **AND** account A's reserved hours have begun
- **WHEN** the client sends an unanchored turn
- **THEN** the proxy closes the upstream connection to account A
- **AND** the turn is served by another eligible account

#### Scenario: All accounts are reserved

- **GIVEN** every eligible account is reserved
- **WHEN** a request is routed
- **THEN** the request fails with the same status and error code as an all-paused pool
- **AND** the message states that the accounts are reserved by their schedule

### Requirement: Automatic warm-ups respect reserved hours

Quota-reset warm-ups, quota-planner warm-ups, and the bulk warm-up endpoint MUST skip accounts that
are reserved. Requests in which an operator names the account directly, namely the account probe, the
single-account warm-up and automation jobs, MUST keep working during reserved hours.

#### Scenario: Quota-reset warm-up is skipped

- **GIVEN** account A has warm-up enabled and is reserved
- **WHEN** its five-hour window resets
- **THEN** no warm-up request is sent for account A

#### Scenario: Operator probes a reserved account

- **GIVEN** account A is reserved
- **WHEN** an operator runs Force Probe on account A
- **THEN** the probe is sent

### Requirement: Account schedules are managed through the dashboard API

`PUT /api/accounts/{account_id}/schedule` SHALL store, replace, or (with a null schedule) remove an
account schedule. It MUST require account write permission. It MUST reject an unknown timezone, an
empty or unknown weekday, and a time that is not `HH:MM` with a validation error and leave the stored
schedule unchanged. An unknown account, or one pending deletion, MUST return not found.

Account summaries SHALL include the schedule, whether the account is reserved now, and when it
becomes available again. The latter MUST be null when no such time exists in the coming week.

#### Scenario: Schedule round trip

- **WHEN** an operator stores a schedule and then lists accounts
- **THEN** the summary contains the stored values and the current reserved state

#### Scenario: Invalid timezone is rejected

- **WHEN** an operator submits the timezone `Mars/Olympus`
- **THEN** the request fails validation and the stored schedule is unchanged
