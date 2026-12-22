# Account schedule: context

## Example

An operator works from 08:00 to 20:00 in Vienna and wants an untouched 5-hour quota at 08:00.

```json
{
  "timezone": "Europe/Vienna",
  "days": ["mon", "tue", "wed", "thu", "fri"],
  "reservedFrom": "08:00",
  "reservedUntil": "20:00",
  "fiveHourBuffer": true
}
```

| Local time | Proxy may use the account | Why |
|---|---|---|
| Mon 20:00 - Tue 03:00 | yes | A window opened at 02:59 ends at 07:59 |
| Tue 03:00 - 08:00 | no | Buffer: a new window would reach into the morning |
| Tue 08:00 - 20:00 | no | Reserved hours |
| Fri 20:00 - Mon 03:00 | yes | Saturday and Sunday are not reserved |

## Decisions

**Derived, never persisted as a status.** A scheduler that writes `paused` and `active` would race a
manual pause, would leave the account in the wrong state after downtime, and would need leader
election. Evaluating the schedule against the clock has none of these problems, and every replica
reaches the same answer from the same row.

**The buffer is clock-based, not usage-based.** The alternative is to keep using the account in the
last five hours while the running window still ends in time. That needs a fresh usage sample at every
enforcement point, including the bridge reuse check, which must stay a pure in-memory lookup. The
clock rule wastes at most the tail of one window and cannot be wrong because of a stale sample. An
operator with a short night can switch the buffer off and choose the range directly.

**The weekday names the day a range starts.** With `reservedFrom: 22:00`, `reservedUntil: 06:00` and
`days: ["fri"]` the account is reserved from Friday 22:00 to Saturday 06:00. Equal times mean the
full 24 hours from that start.

**An unreadable schedule keeps the account reserved.** The API only stores valid schedules, so this
can only come from a manual edit or an image without timezone data. Using an account the operator
wanted protected is the worse mistake. The state is logged and visible in the dashboard.

## Failure modes

- **Every account is reserved.** Requests fail like they do when every account is paused. The error
  names the schedule as the reason.
- **A turn is streaming when the reserved hours begin.** It finishes. Only the next turn moves. If the
  buffer has just begun and the upstream opens a new window for that turn, the window can reach into
  the operator's hours by as long as the turn overran.
- **A turn cannot leave its account** (an uploaded file, a client-supplied `previous_response_id`).
  It fails closed, as it does for a paused owner, until the reserved hours end.
- **Daylight saving time.** Ranges follow local wall-clock time. The buffer is always five real
  hours.
- **The schedule changes while sessions are open.** It applies at once on the replica that served
  the change and within the cache-invalidation bound everywhere else.
