## ADDED Requirements

### Requirement: Accounts page manages the quota reserve

The account detail panel SHALL show a quota reserve card that lets an operator with write access set
or clear the percentage kept free in the five-hour window and in the weekly window. On an account that
only has a monthly quota the card SHALL offer one monthly value instead. An empty field means no
reserve. The card MUST NOT save a value that is not a whole number from 1 to 99. While the account is
at its reserve, the card SHALL say when the proxy uses it again. Read-only users SHALL see the values
but not change them.

The account list SHALL mark an account that is at its reserve, in place of its routing policy badge.
An account that is currently reserved by its schedule keeps that marker instead. An account without a
reserve MUST NOT show additional list content.

#### Scenario: Operator saves a reserve

- **WHEN** an operator enters 20 for both windows and saves
- **THEN** the dashboard stores both reserves

#### Scenario: Account at its reserve is marked in the list

- **GIVEN** an account is active and at its reserve
- **WHEN** the account list renders
- **THEN** the entry shows a quota reserve marker next to its status
