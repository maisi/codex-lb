## ADDED Requirements

### Requirement: Accounts can keep a quota reserve

Each account SHALL carry two optional persisted reserves, each a whole percentage from 1 to 99: one
for the five-hour window and one for the long window. The long window is the weekly window, or the
monthly window on plans whose long quota is monthly. An account without a reserve MUST route exactly
as it did before this capability existed.

An account is *at its reserve* while, for any window with a reserve, 100 minus the used percentage
last reported for that window is less than or equal to the reserve. A report MUST count until its
window resets, regardless of its age, and MUST NOT count afterwards. A window without a report MUST
NOT put the account at its reserve. The standard quota windows decide; purchased credits and
model-specific additional quotas MUST NOT change the result.

The state MUST be derived from the stored reserves and usage. It MUST NOT be written to the account
status, and it MUST NOT resume an account an operator paused.

#### Scenario: Remaining quota reaches the reserve

- **GIVEN** account A has a five-hour reserve of 20%
- **WHEN** upstream reports 79% used and later 80% used in that window
- **THEN** account A is eligible after the first report
- **AND** account A is at its reserve after the second report

#### Scenario: Either window is enough

- **GIVEN** account A has reserves of 20% on both windows
- **WHEN** 10% of the five-hour window and 85% of the weekly window are used
- **THEN** account A is at its reserve until the weekly window resets

#### Scenario: Window resets

- **GIVEN** account A is at its five-hour reserve
- **WHEN** the reported reset time of that window passes
- **THEN** account A is eligible again without a new usage report

### Requirement: The quota reserve is a hard limit on every pooled path

While an account is at its reserve, the proxy MUST NOT send it a new pooled request, whatever its
routing policy, the routing strategy, the sticky thresholds or the state of the other accounts. This
MUST include requests for models that draw on an additional quota. Holding an account MUST NOT narrow
the ownership pool used to decide whether a conversation owner is ambiguous.

A live HTTP bridge session on such an account MUST NOT be reused, and this check MUST NOT add a
per-request database read. An open Codex WebSocket on such an account MUST NOT carry another turn:
the proxy MUST retire that upstream connection and run normal selection for the turn. A response that
is already streaming MUST be allowed to finish.

When committed usage starts, moves or ends a hold, the replica that committed it MUST apply the change
before its next selection, and every other replica MUST apply it within the cache-invalidation bus
bound. The same applies when an operator changes a reserve.

#### Scenario: The account is not a last resort

- **GIVEN** account A is at its reserve and account B has 1% of its quota left and no reserve
- **WHEN** a thread that was using account A sends another request
- **THEN** the request is served by account B

#### Scenario: Open WebSocket moves after the turn that reached the reserve

- **GIVEN** a Codex WebSocket is open on account A with a five-hour reserve of 20%
- **AND** the last turn on it reported 80% used
- **WHEN** the client sends an unanchored turn
- **THEN** the proxy closes the upstream connection to account A
- **AND** the turn is served by another eligible account

#### Scenario: Warm bridge session is not reused

- **GIVEN** an HTTP bridge session is open on account A
- **WHEN** a usage report puts account A at its reserve
- **THEN** the next bridge request does not reuse that session

### Requirement: A pool emptied by quota reserves reports a usage limit

When a request that is not bound to one account finds no candidate, and every remaining account is
held back by its quota reserve, held back by its schedule, or used up, and at least one of them by its
quota reserve, the proxy MUST answer with the structured `usage_limit_reached` error and status 429.
The error SHALL carry the earliest known time at which one of these accounts becomes available, and
its message SHALL state that the remaining quota is reserved.

#### Scenario: All accounts are at their reserve

- **GIVEN** every eligible account is at its reserve and their windows reset at different times
- **WHEN** a request is routed
- **THEN** the request fails with status 429 and code `usage_limit_reached`
- **AND** `resets_at` is the earliest of these resets

#### Scenario: Remaining accounts are used up

- **GIVEN** account A is at its five-hour reserve and account B has used up its weekly quota
- **WHEN** a request is routed
- **THEN** `resets_at` is account A's five-hour reset

### Requirement: Automatic warm-ups respect the quota reserve

Quota-reset warm-ups, quota-planner warm-ups, and the bulk warm-up endpoint MUST skip accounts that
are at their reserve. Requests in which an operator names the account directly, namely the account
probe, the single-account warm-up and automation jobs, MUST keep working.

#### Scenario: Weekly reserve blocks a five-hour warm-up

- **GIVEN** account A has warm-up enabled and is at its weekly reserve
- **WHEN** its five-hour window resets
- **THEN** no warm-up request is sent for account A

#### Scenario: Operator probes an account at its reserve

- **GIVEN** account A is at its reserve
- **WHEN** an operator runs Force Probe on account A
- **THEN** the probe is sent

### Requirement: Quota reserves are managed through the dashboard API

`PUT /api/accounts/{account_id}/quota-reserve` SHALL replace both reserves of an account; a null value
removes the reserve of that window. It MUST require account write permission. It MUST reject a missing
window and a value that is not a whole number from 1 to 99 with a validation error and leave the
stored reserves unchanged. An unknown account, or one pending deletion, MUST return not found.

Account summaries SHALL include the reserves, whether the account is at its reserve now, and when it
becomes available again. The latter MUST be null when the reset time is unknown.

#### Scenario: Reserve round trip

- **WHEN** an operator stores reserves and then lists accounts
- **THEN** the summary contains the stored values and the current state

#### Scenario: A window is missing

- **GIVEN** account A has reserves on both windows
- **WHEN** an operator submits only the five-hour reserve
- **THEN** the request fails validation and both stored reserves are unchanged
