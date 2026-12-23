# Routing Strategy Guide

The dashboard setting **Routing strategy** controls how eligible accounts are selected for each request. No strategy can guarantee account-safety outcomes; conservative use still depends on staying within OpenAI terms, using normal request volumes, and avoiding traffic patterns that would be unusual for your accounts.

For low-volume, policy-compliant personal use, start with **Capacity weighted** or **Relative availability** and keep sticky threads enabled. Those strategies preserve session locality while avoiding sudden all-traffic shifts to a single account.

| Routing strategy | Behavior | Trade-offs and recommended use |
|---|---|---|
| Capacity weighted | Prefers accounts with more usable quota headroom. | Good default for mixed pools and normal compliant usage. |
| Relative availability | Draws from the strongest available accounts with configurable weighting. | Smooths distribution while still preferring healthier accounts. |
| Usage weighted | Reacts to observed recent usage. | Useful when usage history should influence selection, but less direct than capacity-based routing. |
| Round robin | Cycles evenly through eligible accounts. | Simple and predictable, but ignores quota shape and reset timing. |
| Fill first | Uses one account heavily before moving on. | Best for controlled drain tests; less conservative for everyday traffic. |
| Sequential drain | Drains accounts in a fixed order. | Useful for maintenance or explicit account rotation, not a normal safety-first default. |
| Reset drain | Prioritizes capacity near reset windows. | Helps consume expiring quota, but can create timing-shaped bursts. |
| Single account | Pins all traffic to one selected active account. | Useful for isolation and debugging; no load balancing. |

Change the strategy live in the dashboard under **Settings → Routing** — no restart required.

## Inspect affinity decisions

Request logs record `sticky_key_source`, `sticky_kind`, and `sticky_key_hash` for Responses and compact traffic without enabling trace logs. Callers with `conversations:read` permission can read them as `stickyKeySource`, `stickyKind`, and `stickyKeyHash` through `GET /api/request-logs`. Responses without that permission hide these fields.

The hash is the first 16 lowercase hexadecimal characters of SHA-256 over the UTF-8-encoded resolved selection key. Compare hashes to identify repeated keys; raw session headers can differ from selection keys. Historical rows and paths without an observation return null. Source `none` means resolution explicitly found no affinity.

Each row keeps its existing meaning: direct streams can emit attempt rows; compact, native WebSocket, and bridge rows describe their final request state. A final row does not enumerate every retry. Existing recovery can clear a key, leaving a null hash with the original source classification. These fields do not by themselves explain account-owner precedence or why an account was skipped.

The columns follow existing request-log retention and never store raw keys or prompts. See the [affinity observation contract](https://github.com/Soju06/codex-lb/blob/main/openspec/specs/proxy-runtime-observability/spec.md) and [query example and privacy notes](https://github.com/Soju06/codex-lb/blob/main/openspec/specs/proxy-runtime-observability/context.md#affinity-decisions-in-request-logs).

## Why a request got its account

Open a request in **Dashboard → Recent requests → View details** to see its **Routing decision**: whether the conversation kept its account, moved off it, or picked a new one, which API key priority rank served it, and which selector pass decided (burn-first, below the budget threshold, everything over the threshold or `preserve`, recovery probe). A table lists every account that was considered with its key rank, routing policy, 5h and 7d usage, and why it could not serve (rate-limited, cooling down, at its concurrency limit, not the conversation's account, …). Accounts the key ranks but that were not offered at all (paused, model not supported, outside the key's scope) are listed separately.

![Routing decision in the request details](screenshots/request-routing-decision.png)

The panel needs `accounts:write`, the same permission that shows account identity in the request list; the data comes from `GET /api/request-logs/{request_id}/routing`, keyed by the proxy request id (the request list's `archiveRequestId`; streamed requests log the upstream `resp_…` id as `requestId`). Decisions are kept in memory on the replica that served the request, for the most recent 2,000 requests; they are gone after a restart and are never written to the database. Each decision is also logged once as `Proxy account selection trace request_id=… trace={…}` (account ids redacted when the privacy policy asks for it), so older decisions can be read from the logs. See the [routing trace contract](https://github.com/Soju06/codex-lb/blob/main/openspec/specs/proxy-runtime-observability/spec.md).

## Routing, quotas, and eligibility explainer

### Account eligibility vs displayed status

An account's badge (`Active`, `Paused`, `Limited`, …) is its **displayed status**, derived from the durable account state plus current usage. Eligibility is decided **per request**: the selector can skip an `Active` account because of a cooldown, error backoff, a quota threshold or exhaustion, model/plan incompatibility, or because a thread's continuation state is owned by a different account. `Active` therefore does not mean "will serve the next request".

### Soft sticky routing vs hard Codex continuation affinity

These are two different mechanisms:

- **Soft sticky routing** (the `Sticky threads` toggle and session/thread locality) is a *preference*: keep requests for the same session on the same account when possible, mostly to preserve warm upstream prompt caches. When the preferred account is unavailable or over the sticky thresholds, traffic can move. A conversation also leaves a `preserve` account as soon as a non-`preserve` account can serve it, and on an API key with account priority it returns to the key's best available rank after 10 minutes without a request, when its prompt cache is cold anyway. The prompt-cache affinity TTL (Settings → Routing) is measured from the conversation's last request, so an active conversation never reaches it.
- **Hard Codex continuation affinity** binds a request to the account that owns its continuation state — an explicit Codex turn state, a stored `previous_response_id`/conversation, or uploaded file ids. This binding is **not controlled by `Sticky threads`**: turning the toggle off does not make owner-bound requests portable. codex-lb releases the binding only when it can prove the request is a safe, account-neutral replay (or the continuation is migrated).

If a thread's owner account becomes unavailable, requests that still require that owner can fail with `No available accounts` even though the rest of the pool is healthy. Starting a fresh thread (no continuation state) routes normally.

### Primary vs secondary quota, used vs remaining

- **Primary quota** is the short **5-hour** usage window.
- **Secondary quota** is the longer window: **weekly** on most plans, or **monthly** on plans that report only a monthly window (the monthly window is normalized into the secondary slot for routing).

Account pages display each window as **percent remaining**; routing details and the sticky reallocation thresholds in Settings are **percent used**. A `Sticky secondary threshold` of `70` means "move sticky sessions off an account once more than 70% of its secondary (weekly or monthly) window has been used", once less than 30% remains. Thresholds and request routing traces use normalized observed quota, without adding concurrent requests or reserved tokens. A request trace records the observation at selection time; account cards may show a newer observation.

Local load separately discounts weighted account selection. At the default weights, one stream reserving 160,000 tokens divides the account's existing draw weight by `1.185`; observed quota stays unchanged. Token pressure is normalized per million reserved tokens, independently of subscription credits. The in-flight penalty per request, leased-token weight, account lease TTL, overload isolation window, and error-rate weighting switch are dashboard settings under **Settings → Advanced → Routing weights and overload isolation**; a field left empty inherits the environment value or the default. See the [quota and load contract](https://github.com/Soju06/codex-lb/blob/main/openspec/specs/account-routing/spec.md#requirement-local-load-does-not-alter-quota-observations) and [weighting rationale](https://github.com/Soju06/codex-lb/blob/main/openspec/specs/account-routing/context.md#quota-observations-and-local-load).

### Prefer earlier reset

When enabled and several accounts are otherwise eligible, selection is restricted to the accounts whose selected quota window (5h or weekly) resets soonest. Weekly resets are compared in whole-day buckets; when the selected window has no known reset time, the other window is used as a fallback. The preference applies to the `Capacity weighted`, `Usage weighted`, and `Fill first` strategies; the fixed-order and draw-based strategies (`Round robin`, `Relative availability`, `Sequential drain`, `Reset drain`, `Single account`) ignore it.

### Relative latency weighting

The `Capacity weighted` and `Relative availability` strategies also discount accounts that are slower than their siblings, down to half of their normal weight, using two replica-local signals measured from the last hour of successful, unqueued, single-attempt turns:

- **First-token latency** per account (measured from the upstream send, so the proxy's own pre-send work is not the account's), on small, low-effort turns: an account more than 15% above the fleet median is discounted.
- **Output throughput** (tokens per second from the first token to the upstream's terminal event as it was parsed -- downstream delivery and local settlement time are not generation time) per account **and per model**, on turns with at least 200 output tokens: an account more than 15% below the fleet median *for the model being requested* is discounted for that model only, so an account that streams slowly on one model keeps its full weight on the others.

Each signal needs at least eight samples on at least three accounts (per model, for throughput) before it acts and is neutral when the whole fleet is equally slow. When both apply, the smaller multiplier is used, never their product. The weight never excludes an account and never moves an established sticky session; there is nothing to configure.

### Limit warm-up

Limit warm-up sends **one small real request** (using the configured warm-up model and prompt) to an opted-in account when one of its quota windows is confirmed to have newly reset, verifying that the account responds. It consumes a small amount of quota. The optional staggered idle mode additionally pre-starts the 5h window of idle opted-in accounts before traffic arrives; the configured cooldown applies to these staggered idle probes, while ordinary reset-confirmed probes fire once per confirmed reset. Accounts opt in individually (`Enable warm-up` in account actions); the last attempt's result, model, and time are shown on the account list entry.

---

### Reserved hours

Reserved hours keep an account for yourself at set times and give it to the pool the rest of the day. Set them per account under **Accounts → select an account → Reserved hours**: start and end time, weekdays, and timezone. Accounts without reserved hours behave as before.

While its hours are running, the account is treated like a paused one: it gets no pooled requests and no automatic warm-ups, and threads that were using it move to another account. A response that is already streaming still finishes. The account's status stays **Active**; the list shows a **Reserved** marker next to it.

**Keep a full 5-hour quota** (on for new schedules) also stops the pool five hours before your hours begin. Any 5-hour window the pool opened has then expired when you start.

| Your hours 08:00–20:00 | Pool uses the account |
|---|---|
| with the 5-hour buffer | 20:00–03:00 |
| without it | 20:00–08:00; your day can start inside a window the pool has already used |

Good to know:

- An end time at or before the start time runs into the next day. The selected weekday is the day the range starts.
- The weekly quota is shared. What the pool uses at night still counts against it.
- A request tied to the reserved account, for example through an uploaded file or a `previous_response_id`, fails until the hours end, as it does for a paused account.
- If every account is reserved, requests fail and the error names the schedule.
- Actions you start yourself, such as **Force probe**, still reach the account.

See the [reserved-hours contract](https://github.com/Soju06/codex-lb/blob/main/openspec/specs/account-routing/spec.md#requirement-accounts-can-reserve-daily-hours-for-their-operator) and [rationale](https://github.com/Soju06/codex-lb/blob/main/openspec/specs/account-routing/context.md#reserved-hours).

### Quota reserve

A quota reserve keeps part of an account's quota for yourself. Set it per account under **Accounts → select an account → Quota reserve**: one percentage for the 5-hour window and one for the weekly window. An empty field means no reserve. Accounts without a reserve behave as before.

Once only that share is left, the account gets no new pooled requests until the window resets. With a reserve of `20`, that is the moment 80% is used.

Unlike the sticky thresholds and the `preserve` policy, the reserve is a hard limit. The proxy does not fall back to the account when every other account is worse or gone, and open Codex sessions move to another account with their next turn. A response that is already streaming still finishes. The account's status stays **Active**; the list shows a **Quota reserve** marker next to it.

| Reserve 5h / weekly | Used 5h / weekly | Pool uses the account |
|---|---|---|
| 20 / 20 | 79% / 50% | yes |
| 20 / 20 | 80% / 50% | again after the 5-hour reset |
| 20 / 20 | 10% / 85% | again after the weekly reset |

Good to know:

- The proxy knows what upstream last reported, with each turn and at least about once a minute. Responses that are running when the reserve is reached still use quota, so the account can end slightly below it. Add a few percent if you need a strict minimum.
- What you use yourself counts against the same windows.
- On plans with only a monthly quota, the card offers one monthly value.
- The reserve blocks the account for every model, including models with their own quota. Purchased credits do not lift it.
- A request tied to the account, for example through an uploaded file or a `previous_response_id`, fails until the reset, as it does for a paused account.
- If reserves leave no account, requests fail with `usage_limit_reached` (HTTP 429) and the time the first account returns.
- Automatic warm-ups skip the account. Actions you start yourself, such as **Force probe**, still reach it.

See the [quota-reserve contract](https://github.com/Soju06/codex-lb/blob/main/openspec/specs/account-routing/spec.md) and [rationale](https://github.com/Soju06/codex-lb/blob/main/openspec/specs/account-routing/context.md).

*Specs: [account-routing](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/account-routing) · [frontend-architecture](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/frontend-architecture) · [usage-refresh-policy](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/usage-refresh-policy)*

## HTTP to WebSocket promotion

Owning spec: [Responses API compatibility](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/responses-api-compat).

With automatic upstream transport and the default `smart` HTTP policy, Responses
and subscription-backed Chat Completions can reuse upstream WebSocket connections
when requests carry response/cache/session identifiers, a `conversation`, tool
results, or an assistant response followed by new user input. A first request
containing only a user message remains HTTP. Native Codex HTTP callers follow
this policy too; their User-Agent alone does not indicate a WebSocket failure.

Real recent upstream WS failures temporarily keep requests on HTTP (the existing
60-second cooldown). Explicit HTTP policy, image-capable requests and oversized
payloads also bypass the bridge. Bypassing the bridge does not force upstream
HTTP: an `input_image` request keeps upstream HTTP only when its payload exceeds
the WebSocket frame budget or still carries an external image URL, and otherwise
follows the ordinary transport precedence. Source-routed Chat requests keep
their source.

Clients resending full history need not retain response headers to reuse a
connection. Inferred locality uses complete initial user input and instructions,
scoped to the API key. It remains a connection preference: the full history is
preserved, and an inferred key never authorizes response-anchor injection.

The dashboard's HTTP badge describes client-to-LB transport; the upstream field
shows the LB-to-provider transport. `codex_lb_http_bridge_routing_total` separates
`admission` from `bypass` with bounded reasons such as `smart_history`,
`smart_tool_result`, `smart_single_turn`, `recent_ws_failure`, `payload_size` and
`image`. Structured `http_bridge_routing` logs include the request ID.
`codex_lb_http_bridge_connections_total{event="reuse"}` measures actual connection
reuse; admission counts are not successful-connection counts. Existing TTFT and
queue latency metrics should be compared alongside reuse when measuring benefits.
