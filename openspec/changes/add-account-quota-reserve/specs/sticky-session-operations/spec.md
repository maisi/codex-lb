## ADDED Requirements

### Requirement: An owner at its quota reserve can be retired on the request path

Request-path retirement of a continuity owner, both for durable bridge rows and for raw legacy
session-header rows, MUST treat an owner that is at its quota reserve as unavailable even though its
persisted status is routable. The write MUST be conditional on the owner's stored reserves being the
ones that were evaluated. All other conditions for retirement remain in force, including the rule that
an owner expected back before the request's own deadline is not retired.

The scheduled stale-owner sweeps MUST NOT retire an owner merely because it is at its reserve: it
returns on its own when the window resets.

#### Scenario: Thread continues on another account

- **GIVEN** a durable bridge thread is owned by account A
- **AND** account A is at its weekly reserve and the window resets after the request's deadline
- **WHEN** the next turn of that thread fails because its owner is unavailable
- **THEN** the owner is retired and the turn is retried on another account under the existing
  request-path rules

#### Scenario: Window resets before the deadline

- **GIVEN** account A is at its reserve and the window resets before the waiting request's deadline
- **WHEN** retirement is requested
- **THEN** the owner is not retired
