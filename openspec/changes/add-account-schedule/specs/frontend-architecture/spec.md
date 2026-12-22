## ADDED Requirements

### Requirement: Accounts page manages reserved hours

The account detail panel SHALL show a schedule card that lets an operator with write access turn
reserved hours on or off and edit the start time, end time, weekdays, timezone and five-hour buffer.
A new schedule MUST start with the browser's timezone and the buffer enabled. The card SHALL state in
plain words when the proxy uses the account, and MUST warn when the buffer leaves no usable time
between two consecutive reserved days. Read-only users SHALL see the values but not change them.

The account list SHALL mark an account that is currently reserved, in place of its routing policy
badge. An account without a schedule MUST NOT show additional list content.

#### Scenario: Operator saves reserved hours

- **WHEN** an operator enables reserved hours, sets 08:00 to 20:00 and saves
- **THEN** the dashboard stores the schedule and shows that the account is used from 20:00 to 03:00

#### Scenario: Reserved account is marked in the list

- **GIVEN** an account is active and currently reserved
- **WHEN** the account list renders
- **THEN** the entry shows a reserved marker next to its status
