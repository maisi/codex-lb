## Why

The OCI load balancer probes `/health/ready` every second. In the last 24h the
codex-lb container emitted ~95k log lines (9.4 MB), of which 90.5k (94.8%) were
`GET /health/ready ... 200 OK` access lines shipped to Grafana/Loki. They carry
no diagnostic value and drown out real events.

## What Changes

- Drop uvicorn access-log lines for successful (2xx) requests to `/health`,
  `/health/live`, `/health/ready` and `/health/startup` (query string ignored).
- Keep non-2xx health probe lines and all other access lines unchanged.
- No new setting: suppressing healthy probes is a safe default.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `proxy-runtime-observability`: Access log omits successful health probes.

## Impact

`app/core/runtime_logging.py` logging config and unit tests. No configuration,
dependency or schema change.
