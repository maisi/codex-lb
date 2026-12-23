## ADDED Requirements

### Requirement: A reserved owner can be retired on the request path

Request-path retirement of a continuity owner, both for durable bridge rows and for raw legacy
session-header rows, MUST treat an owner that is reserved by its account schedule as unavailable even
though its persisted status is routable. The write MUST be conditional on the owner's stored schedule
being the one that was evaluated, so a concurrent schedule change cannot authorize a retirement. All
other conditions for retirement remain in force, including the rule that an owner expected back
before the request's own deadline is not retired.

The scheduled stale-owner sweeps MUST NOT retire an owner merely because it is reserved: it returns
on its own when the reserved hours end.

#### Scenario: Overnight thread continues in the morning

- **GIVEN** a durable bridge thread is owned by account A
- **AND** account A's reserved hours have begun and end after the request's deadline
- **WHEN** the next turn of that thread fails because its owner is unavailable
- **THEN** the owner is retired and the turn is retried on another account under the existing
  request-path rules

#### Scenario: Reserved hours end before the deadline

- **GIVEN** account A's reserved hours end before the waiting request's deadline
- **WHEN** retirement is requested
- **THEN** the owner is not retired

#### Scenario: Schedule removed concurrently

- **GIVEN** account A's schedule was evaluated as reserved
- **AND** an operator removes the schedule before the retirement is written
- **WHEN** the retirement statement runs
- **THEN** the owner is not retired
