# Account quota reserve: context

## Example

An operator wants 20% of both quotas left for themselves.

```json
{ "primaryPercent": 20, "secondaryPercent": 20 }
```

| 5-hour used | Weekly used | Pool may use the account | Why |
|---|---|---|---|
| 79% | 50% | yes | 21% and 50% are left |
| 80% | 50% | no, until the 5-hour reset | 20% left is the reserve |
| 10% | 85% | no, until the weekly reset | the weekly reserve is reached |
| 85% | 85% | no, until the later of both resets | both must be clear again |

## Decisions

**A hold, not a threshold.** The existing thresholds and the health tiers rank candidates. Ranking
cannot give a guarantee, because the worst candidate is still used when it is the only one. The
reserve removes the account from the candidates instead, on the same path as reserved hours.

**Derived, never persisted as a status.** The hold follows from the stored percentages and the latest
usage rows. It ends by itself when the window resets, and it can neither resume nor pause an account
behind the operator's back.

**Standard quota decides, for every model.** Some models draw on an additional quota. The operator
asked for the account to be left alone, so a hold also stops those requests.

**The last report counts until its window resets.** Usage only grows inside a window, so an old
report cannot overstate it. A window that was never reported cannot be measured and holds nothing.
Otherwise a freshly imported account could never serve its first request.

**Purchased credits do not lift a reserve.** The operator reserved a share of the subscription quota.

**The reuse checks read memory, not the database.** The routing availability cache keeps the hold of
every account that has a reserve. Whoever commits usage re-evaluates that one account. If the hold
started, moved or ended, the change is propagated to the other replicas like a pause. Accounts
without a reserve cost no additional read.

**Both percentages are always sent together.** The endpoint rejects a body with a missing window, so
a client cannot remove a reserve by leaving a field out.

## Failure modes

- **The balance can end slightly below the reserve.** Upstream reports usage with each turn and on
  the background poll (60 seconds). Responses that are already running finish, and their cost is only
  known afterwards. Large parallel turns can therefore overshoot. An operator who needs a strict
  minimum should add a margin.
- **The operator uses the account outside the proxy.** That usage counts against the same windows. It
  becomes visible with the next poll or pooled turn.
- **Every account is at its reserve or used up.** The request fails with a `usage_limit_reached` 429
  that names the earliest reset.
- **A turn cannot leave its account** (an uploaded file, a client-supplied `previous_response_id`).
  It fails closed, as it does for a paused owner.
- **The reset time is unknown.** The hold lasts until a newer report clears it.
