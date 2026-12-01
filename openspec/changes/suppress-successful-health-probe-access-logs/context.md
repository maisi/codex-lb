# Context

Measured on the OCI instance (`docker logs --since 24h codex-lb`, 2026-12-01):

| Pattern | Lines/24h | Share |
|---|---|---|
| `GET /health/ready` 200 from LB `10.0.0.131` | 90,480 | 94.8% |
| everything else | ~5,000 | 5.2% |

Decision: filter in the app's logging config rather than in Alloy, so every
deployment (Docker, Helm, kind) benefits and the sink config stays generic.
Only 2xx probes are dropped; a `503` readiness answer is exactly what an operator
needs to see when the LB marks the backend unhealthy.
